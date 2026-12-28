"""
Main well detail view component.

Orchestrates all view components to render complete well detail pages
with production charts, economic metrics, and verification status.
"""

from datetime import date, datetime
from io import BytesIO
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

from worldenergydata.common.result_display import (
    NOT_EVALUATED,
    format_amount,
    format_irr,
    format_payback,
    is_missing,
)
from worldenergydata.common.validation.rules import CommonRules, PatternRule
from worldenergydata.common.validation.validators import validate_date_format

from .views_decline import DeclineCurveAnalyzer
from .views_financial import (
    DEFAULT_ANNUAL_DISCOUNT_RATE,
    ROWS_PER_YEAR,
    EconomicMetricsCalculator,
    discount_basis,
    period_rate,
    row_period,
)
from .views_production import ProductionChartBuilder
from .views_utils import WellDetailConfig, logger
from .views_verification import AuditTrailLink, VerificationStatusBadge

_VERIFICATION_DATE = PatternRule(
    "date",
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"(?:[T ]\d{2}(?::?\d{2}(?::?\d{2}(?:[.,]\d{1,9})?)?)?"
    r"(?:Z|[+-]\d{2}(?::?\d{2})?)?)?$",
)
_STATUS_RANK = {"failed": 0, "indeterminate": 1, "pending": 2, "verified": 3}


def _verification_times(dates: pd.Series | pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Instants in UTC of verification dates; NaT where a date is missing.

    Supply a date column or DatetimeIndex. Accept date and datetime
    objects with day or finer precision and YYYY-MM-DD text (1900–2100)
    with optional ISO time and offset. Naive dates use UTC. None, NaN,
    NA and NaT denote unknown dates and never establish a latest record.
    Reject partial dates, durations, other numbers and malformed text.
    """
    if not isinstance(dates, (pd.Series, pd.DatetimeIndex)):
        raise ValueError("Expected a verification date column or datetime index")
    if pd.api.types.is_datetime64_any_dtype(dates.dtype):
        return pd.DatetimeIndex(pd.to_datetime(dates, utc=True))
    times = []
    for value in dates:
        if isinstance(value, (np.timedelta64, complex, np.complexfloating)):
            raise ValueError(f"Invalid verification date: {value!r}")
        if is_missing(value):
            times.append(pd.NaT)
        elif isinstance(value, (date, np.datetime64)):
            if isinstance(value, np.datetime64):
                unit, _ = np.datetime_data(value.dtype)
                if unit in ("Y", "M", "W"):
                    raise ValueError(f"Verification date needs a day: {value!r}")
            times.append(pd.Timestamp(value))
        elif isinstance(value, str):
            text = value.strip()
            calendar_ok, _ = validate_date_format(text[:10], "%Y-%m-%d")
            if not calendar_ok or not _VERIFICATION_DATE.validate(text).is_valid:
                raise ValueError(f"Invalid verification date: {value!r}")
            times.append(pd.to_datetime(text, format="ISO8601", utc=True))
        else:
            raise ValueError(
                f"Verification date must be a date or date text, got {value!r}"
            )
    return pd.DatetimeIndex(pd.to_datetime(pd.Series(times, dtype=object), utc=True))


def _worst_record(latest: pd.DataFrame) -> tuple[str, Optional[float]]:
    """Status and score of records sharing the latest instant, read conservatively.

    The least favourable status wins (failed, indeterminate, pending, then
    verified) and the score is the lowest recorded score among records
    with that status. The caller normalizes unknown statuses to pending.
    """
    statuses = latest.get("status", pd.Series("pending", index=latest.index))
    worst = min(statuses, key=_STATUS_RANK.__getitem__)
    scores = latest.get("quality_score")
    score = None
    if scores is not None:
        worst_scores = scores[(statuses == worst).to_numpy()].dropna()
        score = worst_scores.min() if len(worst_scores) else None
    return worst, score


def _period_irr_text(irr: float, period: str = "month") -> str:
    """IRR of rows of ``period`` is a rate a row; state it with its yearly equivalent."""
    text = format_irr(irr, reason="no unique rate gives NPV = 0")
    if not text.endswith("%") or period == "year":
        return text + (" a year" if text.endswith("%") else "")
    yearly = (1.0 + irr) ** ROWS_PER_YEAR[period] - 1.0
    return f"{text} a {period} ({format_irr(yearly)} a year)"


class WellDetailView:
    """Main well detail view component."""

    def __init__(self, config: Optional[WellDetailConfig] = None):
        """Initialize well detail view."""
        self.config = config or WellDetailConfig()
        self.chart_builder = ProductionChartBuilder()
        self.metrics_calculator = EconomicMetricsCalculator()
        self.decline_analyzer = DeclineCurveAnalyzer()
        self.status_badge = VerificationStatusBadge()
        self.audit_link = AuditTrailLink()

    def render(self, well_data: Dict[str, Any]) -> Dict[str, Any]:
        """Render complete well detail page."""
        page = {
            "well_id": well_data.get("well_id"),
            "well_name": well_data.get("well_name"),
            "field": well_data.get("field"),
            "header": self._create_header(well_data),
            "charts": {},
            "metrics": {},
            "verification_status": {},
        }

        # Create production section
        if "production" in well_data:
            production_section = self.create_production_section(
                well_data["production"], well_data.get("verification", pd.DataFrame())
            )
            page["charts"].update(production_section)

        # Create economic section
        if "economics" in well_data:
            economic_section = self.create_economic_section(
                well_data.get("economics"), well_data.get("production")
            )
            page["metrics"].update(economic_section)

        # Create verification section
        if "verification" in well_data:
            verification_section = self.create_verification_section(
                well_data["verification"]
            )
            page["verification_status"] = verification_section

        return page

    def _create_header(self, well_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create page header with key information."""
        return {
            "title": f"Well Detail: {well_data.get('well_name', 'Unknown')}",
            "subtitle": f"Field: {well_data.get('field', 'Unknown')}",
            "well_id": well_data.get("well_id"),
            "last_updated": datetime.now().isoformat(),
        }

    def create_production_section(
        self, production_data: pd.DataFrame, verification_data: pd.DataFrame
    ) -> Dict[str, Any]:
        """Build charts from production and optional verification DataFrames.

        Decline uses one finite oil rate per ordered reporting date or
        elapsed month, supplied in the date column or the frame index.
        """
        if not isinstance(production_data, pd.DataFrame) or not isinstance(
            verification_data, pd.DataFrame
        ):
            raise ValueError("production_data and verification_data must be DataFrames")
        section = {}
        well_name = "Well"

        # Time series chart
        if "production_time_series" in self.config.chart_types:
            chart = self.chart_builder.create_time_series_chart(
                production_data, well_name
            )

            # Add quality indicators if available
            if not verification_data.empty and self.config.show_quality_indicators:
                if "quality_score" in verification_data.columns:
                    chart = self.chart_builder.add_quality_indicators(
                        chart,
                        verification_data["quality_score"],
                        verification_data.get("status", pd.Series()),
                    )

            section["time_series_chart"] = chart

        # Decline curve
        if "decline_curve" in self.config.chart_types:
            oil_col = "oil" if "oil" in production_data.columns else "oil_production"
            if oil_col in production_data.columns:
                dates = (
                    production_data["date"]
                    if "date" in production_data.columns
                    else production_data.index
                )
                chart = self.decline_analyzer.create_decline_curve_chart(
                    production_data[oil_col].to_numpy(), dates, well_name
                )
                section["decline_curve"] = chart

        # Quality indicators summary
        if not verification_data.empty and self.config.show_quality_indicators:
            section["quality_indicators"] = self._create_quality_summary(
                verification_data
            )

        return section

    def create_economic_section(
        self,
        economic_data: Optional[pd.DataFrame],
        production_data: Optional[pd.DataFrame],
    ) -> Dict[str, Any]:
        """Create economic metrics section."""
        section = {}

        if economic_data is None or economic_data.empty:
            return section

        # The row period comes from the dates; a table of mixed periods is
        # refused. Without dates the rows are taken as months (PRO-160).
        if "date" in economic_data.columns:
            period = row_period(economic_data["date"])
            # Order by the parsed dates: raw strings such as 12/01/2023 sort
            # out of calendar order.
            order = pd.to_datetime(economic_data["date"], errors="coerce")
            economic_data = economic_data.iloc[order.argsort(kind="stable")]
            section["row_period"] = f"{period} (from the dates)"
        else:
            period = "month"
            section["row_period"] = "month (assumed: no dates)"

        # Calculate key metrics
        if "revenue" in economic_data.columns and "opex" in economic_data.columns:
            cash_flows = economic_data["revenue"] - economic_data["opex"]
            if "capex" in economic_data.columns:
                cash_flows -= economic_data["capex"]

            # A month without a revenue, opex or capex figure is not a zero
            # month: the metrics that need it are not evaluated (PRO-123).
            n_missing = int(cash_flows.isna().sum())
            missing = (
                f"{NOT_EVALUATED}: {n_missing} of {len(cash_flows)} periods "
                "without data"
            )

            # NPV (signed; a loss reads -$...). The yearly rate is applied as
            # its row-period equivalent, not 10 % a row (PRO-142).
            npv = self.metrics_calculator.calculate_npv(
                cash_flows.values, period_rate(DEFAULT_ANNUAL_DISCOUNT_RATE, period)
            )
            basis = discount_basis(DEFAULT_ANNUAL_DISCOUNT_RATE, period)
            section["npv"] = {
                "value": npv,
                "formatted": (
                    format_amount(npv, missing=missing)
                    if n_missing
                    else f"{format_amount(npv)} at {basis}"
                ),
                "discount_rate_annual": DEFAULT_ANNUAL_DISCOUNT_RATE,
                "row_period": period,
            }

            # IRR: NaN means no rate exists (or a period is missing)
            irr = self.metrics_calculator.calculate_irr(cash_flows.values)
            section["irr"] = {
                "value": irr,
                "formatted": (missing if n_missing else _period_irr_text(irr, period)),
                "period": period,
            }

            # Payback period: +inf means never reached within the series, None
            # that there is no investment to recover (PRO-160)
            payback = self.metrics_calculator.calculate_payback_period(
                cash_flows.values
            )
            status, note = self.metrics_calculator.payback_status(
                cash_flows.values, unit=f"{period}s"
            )
            section["payback_period"] = {
                "value": payback,
                "status": status,
                "note": note,
                "formatted": (
                    "not applicable (no investment to recover)"
                    if status == "not_applicable"
                    else format_payback(
                        payback,
                        unit=f"{period}s",
                        horizon=f"{len(cash_flows)} {period}s",
                        missing=missing,
                    )
                ),
            }

        # Waterfall chart
        if "economic_waterfall" in self.config.chart_types:
            total_revenue = (
                economic_data["revenue"].sum()
                if "revenue" in economic_data.columns
                else 0
            )
            total_opex = (
                economic_data["opex"].sum() if "opex" in economic_data.columns else 0
            )
            total_capex = (
                economic_data["capex"].sum() if "capex" in economic_data.columns else 0
            )
            taxes = total_revenue * 0.25  # Assumed tax rate

            chart = self.metrics_calculator.create_waterfall_chart(
                total_revenue, total_opex, total_capex, taxes, "Well"
            )
            section["waterfall_chart"] = chart

        return section

    def create_verification_section(
        self, verification_data: pd.DataFrame
    ) -> Dict[str, Any]:
        """Summarize a verification DataFrame with optional dates and scores.

        Dates follow _verification_times. Missing and unknown status labels
        count as pending. Recorded quality scores must be real fractions.
        """
        if (
            not isinstance(verification_data, pd.DataFrame)
            or not verification_data.columns.is_unique
        ):
            raise ValueError("Expected verification_data with unique columns")
        section = {}
        if verification_data.empty:
            return section

        if "status" in verification_data:
            # A categorical column may have no pending category. Normalize
            # once for both the badge and the summary without changing it.
            statuses = verification_data["status"].astype(object)
            verification_data = verification_data.assign(
                status=statuses.where(statuses.isin(_STATUS_RANK), "pending")
            )
        if "quality_score" in verification_data:
            scores = verification_data["quality_score"].dropna()
            fraction = CommonRules.percentage("quality_score")
            if len(scores) and (
                pd.api.types.infer_dtype(scores, skipna=False)
                not in ("integer", "floating", "mixed-integer-float")
                or not all(fraction.validate(value).is_valid for value in scores)
            ):
                raise ValueError("quality_score must be a real fraction from 0 to 1")

        dates = verification_data.get("date")
        if dates is None and isinstance(verification_data.index, pd.DatetimeIndex):
            dates = verification_data.index
        status, quality_score, timestamp = "pending", None, None
        if dates is not None:
            times = _verification_times(dates)
            if times.isna().all():
                pass  # No dated record: nothing is established yet.
            elif times.isna().any():
                # An undated record may be the latest one: say so, never pass.
                status = "indeterminate"
            else:
                latest = verification_data[np.asarray(times == times.max())]
                status, quality_score = _worst_record(latest)
                timestamp = times.max()

        section["current_status"] = self.status_badge.create(
            status, quality_score, timestamp
        )

        # Quality timeline
        if dates is not None and "quality_score" in verification_data.columns:
            section["quality_timeline"] = {
                "dates": dates.tolist(),
                "scores": verification_data["quality_score"].tolist(),
                "average": verification_data["quality_score"].mean(),
            }

        # Audit links
        if "verification_id" in verification_data.columns:
            verification_ids = (
                verification_data["verification_id"].dropna().unique().tolist()
            )
            section["audit_links"] = self.audit_link.create_batch(
                "WELL-001", verification_ids[:5]  # Limit to recent 5
            )

        # Summary statistics
        if "status" in verification_data.columns:
            status_counts = verification_data["status"].value_counts()
            section["summary"] = self.audit_link.format_summary(
                total_verifications=len(verification_data),
                passed=status_counts.get("verified", 0),
                failed=status_counts.get("failed", 0),
                pending=status_counts.get("pending", 0),
            )

        return section

    def _create_quality_summary(
        self, verification_data: pd.DataFrame
    ) -> Dict[str, Any]:
        """Create quality indicators summary."""
        summary = {}

        if "quality_score" in verification_data.columns:
            summary["average_quality"] = verification_data["quality_score"].mean()
            summary["min_quality"] = verification_data["quality_score"].min()
            summary["max_quality"] = verification_data["quality_score"].max()
            summary["below_threshold"] = (
                verification_data["quality_score"] < self.config.quality_threshold
            ).sum()

        if "status" in verification_data.columns:
            status_counts = verification_data["status"].value_counts().to_dict()
            summary["status_distribution"] = status_counts

        return summary

    def export_to_pdf(self, well_data: Dict[str, Any]) -> bytes:
        """Export well detail view to PDF."""
        # Simplified PDF export
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas

            buffer = BytesIO()
            p = canvas.Canvas(buffer, pagesize=letter)

            # Add basic content
            p.drawString(
                100, 750, f"Well Detail Report: {well_data.get('well_name', 'Unknown')}"
            )
            p.drawString(100, 730, f"Field: {well_data.get('field', 'Unknown')}")
            p.drawString(
                100, 710, f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
            )

            p.showPage()
            p.save()

            buffer.seek(0)
            return buffer.getvalue()
        except ImportError:
            logger.warning("ReportLab not available for PDF export")
            return b""

    def export_to_excel(self, well_data: Dict[str, Any]) -> bytes:
        """Export well detail view to Excel."""
        try:
            buffer = BytesIO()

            with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
                # Export production data
                if "production" in well_data:
                    well_data["production"].to_excel(
                        writer, sheet_name="Production", index=False
                    )

                # Export economic data
                if "economics" in well_data:
                    well_data["economics"].to_excel(
                        writer, sheet_name="Economics", index=False
                    )

                # Export verification data
                if "verification" in well_data:
                    well_data["verification"].to_excel(
                        writer, sheet_name="Verification", index=False
                    )

            buffer.seek(0)
            return buffer.getvalue()
        except ImportError:
            logger.warning("OpenPyXL not available for Excel export")
            return b""

    def update_real_time(
        self, current_page: Dict[str, Any], new_data: pd.DataFrame
    ) -> Dict[str, Any]:
        """Update page with real-time data."""
        # Update production charts with new data
        if "charts" in current_page and "time_series_chart" in current_page["charts"]:
            # Append new data and recreate chart
            # This is a simplified implementation
            current_page["last_updated"] = datetime.now().isoformat()
            current_page["real_time_update"] = True

        return current_page

    def get_verification_details(
        self, well_id: str, verification_id: str
    ) -> Dict[str, Any]:
        """Get detailed verification information."""
        return {
            "well_id": well_id,
            "verification_id": verification_id,
            "status": "unavailable",
            "audit_trail": [],
            "quality_checks": {},
            "validation_rules": [],
        }


# Export all public names
__all__ = ["WellDetailView"]
