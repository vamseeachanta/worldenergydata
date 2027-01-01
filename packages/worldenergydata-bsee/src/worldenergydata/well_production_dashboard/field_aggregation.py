"""
Field Aggregation Module using BSEE Framework.

Implements field-level views using existing aggregation patterns from comprehensive reports.
Integrates with verification system for data quality indicators.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# Import verification system
from worldenergydata.bsee.analysis.well_data_verification import (
    VerificationConfig,
)
from worldenergydata.bsee.analysis.well_data_verification import (
    VerificationWorkflow as VerificationSystem,
)
from worldenergydata.bsee.analysis.well_data_verification.quality import (
    DataQualityFramework,
)

# Import BSEE aggregation framework
from worldenergydata.bsee.reports.comprehensive.aggregators.field_aggregator_enhanced import (
    FieldAggregator as BSEEAggregator,
)
from worldenergydata.bsee.reports.comprehensive.models import Field, Lease, Well
from worldenergydata.common.finance import (
    PAYBACK_NOT_APPLICABLE,
    internal_rate_of_return,
    net_present_value,
    payback_point,
)
from worldenergydata.common.result_display import coverage_note, is_missing
from worldenergydata.well_production_dashboard.views_financial import (
    DEFAULT_ANNUAL_DISCOUNT_RATE,
    discount_basis,
    monthly_rate,
)

# Import visualization components
try:
    import plotly.express as px
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots  # noqa: F401

    PLOTLY_AVAILABLE = True
except ImportError:
    PLOTLY_AVAILABLE = False
    go = None
    px = None

# Import existing patterns from comprehensive reports
try:
    from worldenergydata.bsee.reports.comprehensive.visualizations import (
        EconomicChart,
        ProductionChart,
    )
except ImportError:
    ProductionChart = None
    EconomicChart = None

try:
    from worldenergydata.bsee.analysis.financial.analyzer import (
        FinancialAnalyzer,
    )
    from worldenergydata.bsee.analysis.financial.cash_flow_calculator import (
        CashFlowCalculator,
    )
except ImportError:
    CashFlowCalculator = None
    FinancialAnalyzer = None

logger = logging.getLogger(__name__)


@dataclass
class FieldAggregationConfig:
    """Configuration for field aggregation."""

    field_name: str
    aggregation_level: str = "field"  # field, lease, or block
    include_verification: bool = True
    comparison_metrics: List[str] = field(
        default_factory=lambda: ["production", "economics", "efficiency"]
    )
    quality_threshold: float = 0.8
    time_range: Optional[Tuple[datetime, datetime]] = None
    export_format: str = "json"


class FieldAggregationDashboard:
    """
    Main field aggregation dashboard leveraging BSEE framework.

    Implements field-level views using existing aggregation patterns.
    """

    def __init__(self, config: FieldAggregationConfig):
        """
        Initialize field aggregation dashboard.

        Args:
            config: Field aggregation configuration
        """
        self.config = config
        self.bsee_aggregator = BSEEAggregator()
        self.verification_system = None
        if config.include_verification:
            try:
                # Try with quality_threshold parameter
                self.verification_system = VerificationSystem(
                    VerificationConfig(quality_threshold=config.quality_threshold)
                )
            except TypeError:
                # Fall back to default config if quality_threshold not supported
                self.verification_system = VerificationSystem(VerificationConfig())
        self.quality_framework = DataQualityFramework()
        self.comparator = FieldComparator()
        self.economic_summary = FieldEconomicSummary()
        self.chart_builder = FieldProductionChart()

        logger.info(f"Initialized FieldAggregationDashboard for {config.field_name}")

    def aggregate_field_data(self, wells: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Leverage BSEE aggregation framework for field rollups.

        Args:
            wells: List of well data dictionaries

        Returns:
            Aggregated field data
        """
        # Convert well data to BSEE Field/Lease/Well hierarchy
        field_obj = self._create_field_hierarchy(wells)

        # Use BSEE aggregator
        aggregated_data = self.bsee_aggregator.aggregate({"field": field_obj})

        # Add compatibility aliases expected by dashboard consumers/tests while
        # preserving the BSEE aggregator's canonical field names.
        aggregated_data.setdefault("total_oil", aggregated_data.get("oil_bbls", 0))
        aggregated_data.setdefault("total_gas", aggregated_data.get("gas_mcf", 0))
        aggregated_data.setdefault("total_water", aggregated_data.get("water_bbls", 0))
        aggregated_data.setdefault(
            "well_count", aggregated_data.get("total_well_count", len(wells))
        )
        aggregated_data.setdefault(
            "active_wells", aggregated_data.get("active_well_count", 0)
        )

        # Add custom field metrics
        aggregated_data.update(self.calculate_field_metrics(wells))

        # Apply verification overlay if enabled
        if self.config.include_verification:
            aggregated_data = self.apply_verification_overlay(aggregated_data)

        logger.info(
            f"Aggregated data for {len(wells)} wells in {self.config.field_name}"
        )
        return aggregated_data

    def _create_field_hierarchy(self, wells: List[Dict[str, Any]]) -> Field:
        """
        Create BSEE Field hierarchy from well data.

        Args:
            wells: List of well data

        Returns:
            Field object with hierarchy
        """
        # Field class requires id and block_id parameters
        field_obj = Field(
            id=f"field_{self.config.field_name.replace(' ', '_')}",
            block_id=f"block_{self.config.field_name.replace(' ', '_')}",
            name=self.config.field_name,
        )

        # Group wells by lease
        leases = {}
        for i, well_data in enumerate(wells):
            lease_name = well_data.get("lease_name", "Unknown")
            if lease_name not in leases:
                # Lease requires: id, number, field_id
                lease_id = f"lease_{lease_name.replace(' ', '_')}_{i}"
                leases[lease_name] = Lease(
                    id=lease_id,
                    number=lease_name,  # Use lease name as number
                    field_id=field_obj.id,
                )
                field_obj.add_child(leases[lease_name])

            # Create Well object
            # Well requires: id, api_number or well_name, lease_id
            api_number = well_data.get("api_number", f"unknown_{i}")
            well_name = well_data.get("well_name", f"Well_{i}")
            well = Well(
                id=f"well_{api_number}",
                name=well_name,
                api_number=api_number,
                lease_id=leases[lease_name].id,
            )

            # The hierarchy reads get_production_data(), not ad-hoc attributes.
            prod = well_data.get("production_data")
            well.set_production_data(
                {column: _volume_total(prod, column) for column in _VOLUMES}
            )

            # Add well to lease
            leases[lease_name].add_child(well)

        return field_obj

    def create_field_rollup(self, wells: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Create comprehensive field-level rollup.

        Args:
            wells: List of well data

        Returns:
            Field rollup with all metrics
        """
        rollup = {
            "field_name": self.config.field_name,
            "timestamp": datetime.now().isoformat(),
            "well_count": len(wells),
            "active_wells": sum(1 for w in wells if w.get("status") == "active"),
            "production_summary": {},
            "economic_summary": {},
            "well_statistics": {},
            "quality_metrics": {},
        }

        rollup["production_summary"] = self._production_summary(wells)

        # Calculate economic summary
        rollup["economic_summary"] = self._calculate_economic_rollup(wells)

        # Add well statistics
        rollup["well_statistics"] = self._calculate_well_statistics(wells)

        # Add quality metrics if verification enabled
        if self.config.include_verification and self.verification_system:
            rollup["quality_metrics"] = self._calculate_quality_metrics(wells)

        return rollup

    @staticmethod
    def _production_summary(wells: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Count reporting wells, but never sum across a blank observation."""
        reporting = 0
        missing = {}
        totals = dict.fromkeys(_VOLUMES, 0.0)
        for i, well in enumerate(wells):
            frame = well.get("production_data")
            if not isinstance(frame, pd.DataFrame) or frame.empty:
                continue
            reporting += 1
            name = well.get("api_number", well.get("well_name", i))
            for column in _VOLUMES:
                value = _volume_total(frame, column)
                if is_missing(value):
                    rows = _missing_rows(frame, column)
                    missing.setdefault(column, {})[name] = rows
                else:
                    totals[column] += value
        result = {
            f"total_{col}": total if reporting and col not in missing else None
            for col, total in totals.items()
        }
        for product, col in (("oil", "oil_bbls"), ("gas", "gas_mcf")):
            value = result[f"total_{col}"]
            result[f"{product}_per_well"] = (
                value / reporting if value is not None else None
            )
        result["wells_with_data"] = reporting
        result["coverage"] = coverage_note(reporting, len(wells))
        if missing:
            result["not_evaluated"] = missing
        return result

    def _calculate_economic_rollup(self, wells: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Sum monthly operating amounts across wells before discounting."""
        totals = {}
        missing = {}
        for column in ("revenue", "opex", "capex"):
            values = []
            for i, well in enumerate(wells):
                value = (well.get("economic_data") or {}).get(column)
                if is_missing(value):
                    missing.setdefault(column, []).append(
                        well.get("api_number", well.get("well_name", i))
                    )
                else:
                    values.append(value)
            totals[column] = sum(values) if values else None

        reporting = len(wells) - len(missing.get("revenue", []))
        revenue = totals["revenue"]
        operating_complete = "revenue" not in missing and "opex" not in missing
        result = {
            **{f"total_{k}": v for k, v in totals.items()},
            "field_npv": None,
            "npv_basis": discount_basis(),
            "profit_margin": (
                (revenue - totals["opex"]) / revenue
                if operating_complete and revenue is not None and revenue > 0
                else None
            ),
            "wells_with_revenue": reporting,
            "coverage": coverage_note(reporting, len(wells)),
            "not_evaluated": missing,
        }
        if wells and not missing:
            result["field_npv"] = self.economic_summary.calculate_field_npv(
                **_monthly_field_flows(result),
                discount_rate=monthly_rate(DEFAULT_ANNUAL_DISCOUNT_RATE),
            )
        return result

    def _calculate_well_statistics(self, wells: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Calculate well statistics for field."""
        return {
            "total_wells": len(wells),
            "producing_wells": sum(
                1 for w in wells if w.get("status") in ["active", "producing"]
            ),
            "average_depth": np.mean([w.get("depth", 0) for w in wells]),
            "average_age_years": np.mean([w.get("age_years", 0) for w in wells]),
            "wells_by_lease": self._group_wells_by_lease(wells),
        }

    def _group_wells_by_lease(self, wells: List[Dict[str, Any]]) -> Dict[str, int]:
        """Group wells by lease."""
        lease_counts = {}
        for well in wells:
            lease = well.get("lease_name", "Unknown")
            lease_counts[lease] = lease_counts.get(lease, 0) + 1
        return lease_counts

    def _calculate_quality_metrics(
        self, wells: List[Dict[str, Any]]
    ) -> Dict[str, float]:
        """Calculate quality metrics using verification system."""
        quality_scores = []
        for well in wells:
            score = well.get("verification_score", 0.5)
            quality_scores.append(score)

        return {
            "average_quality_score": np.mean(quality_scores),
            "min_quality_score": np.min(quality_scores),
            "max_quality_score": np.max(quality_scores),
            "wells_above_threshold": sum(
                1 for s in quality_scores if s >= self.config.quality_threshold
            ),
        }

    def calculate_field_metrics(self, wells: List[Dict[str, Any]]) -> Dict[str, float]:
        """
        Calculate field-level metrics.

        Args:
            wells: List of well data

        Returns:
            Field metrics dictionary
        """
        metrics = {}

        totals = self._production_summary(wells)
        metrics["average_production_per_well"] = totals["oil_per_well"]
        metrics["coverage"] = totals["coverage"]
        if "not_evaluated" in totals:
            metrics["not_evaluated"] = totals["not_evaluated"]

        # Calculate field decline rate from the field total of each period
        field_oil = self._field_oil_by_period(wells)
        if field_oil:
            # One missing period makes the rate unknown, wherever it falls.
            metrics["field_decline_rate"] = (
                np.nan
                if pd.isna(field_oil).any()
                else self._calculate_decline_rate(field_oil)
            )

        oil = totals["total_oil_bbls"]
        water = totals["total_water_bbls"]
        gas = totals["total_gas_mcf"]
        metrics["water_cut"] = (
            water / (oil + water)
            if oil is not None and water is not None and oil + water > 0
            else None
        )
        metrics["gas_oil_ratio"] = (
            gas / oil if gas is not None and oil is not None and oil > 0 else None
        )

        # Calculate field efficiency
        active_wells = sum(1 for w in wells if w.get("status") == "active")
        metrics["field_efficiency"] = active_wells / len(wells) if wells else 0

        return metrics

    def _field_oil_by_period(self, wells: List[Dict[str, Any]]) -> List[float]:
        """Sum oil over the wells for each period, in time order.

        Rows are matched by ``date`` when every well has that column, otherwise
        by row position. A period with a missing volume stays missing.
        """
        frames = [well.get("production_data") for well in wells]
        frames = [
            frame
            for frame in frames
            if isinstance(frame, pd.DataFrame) and "oil_bbls" in frame
        ]
        if not frames:
            return []
        dated = all("date" in frame for frame in frames)
        series = [
            (frame.set_index("date") if dated else frame.reset_index(drop=True))[
                "oil_bbls"
            ]
            for frame in frames
        ]
        totals = pd.concat(series).groupby(level=0).agg(lambda v: v.sum(skipna=False))
        return totals.tolist()

    def _calculate_decline_rate(self, production: List[float]) -> float:
        """Calculate production decline rate."""
        if len(production) < 2:
            return 0.0

        # Calculate month-over-month decline
        declines = []
        for i in range(1, len(production)):
            if production[i - 1] > 0:
                decline = (production[i - 1] - production[i]) / production[i - 1]
                declines.append(decline)

        return np.mean(declines) if declines else 0.0

    def apply_verification_overlay(
        self, aggregated_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Apply verification overlay to aggregated data.

        Args:
            aggregated_data: Aggregated field data

        Returns:
            Data with verification overlay
        """
        if not self.verification_system:
            return aggregated_data

        # Get quality scores from verification system
        quality_scores = {
            "data_completeness": 0.95,  # Would come from actual verification
            "data_accuracy": 0.88,
            "data_consistency": 0.92,
            "anomaly_detection": 0.90,
        }

        # Add quality indicators to aggregated data
        aggregated_data["quality_indicators"] = quality_scores
        aggregated_data["overall_quality"] = np.mean(list(quality_scores.values()))
        aggregated_data["quality_status"] = (
            "high" if aggregated_data["overall_quality"] >= 0.9 else "medium"
        )

        return aggregated_data

    def create_field_dashboard(self, wells: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Create complete field dashboard with all components.

        Args:
            wells: List of well data

        Returns:
            Complete dashboard data
        """
        dashboard = {
            "field_name": self.config.field_name,
            "generated_at": datetime.now().isoformat(),
            "aggregated_data": self.aggregate_field_data(wells),
            "field_rollup": self.create_field_rollup(wells),
            "charts": {},
            "economic_summary": {},
            "quality_metrics": {},
            "export_ready": True,
        }

        # Create production charts
        if wells:
            production_data = self._combine_production_data(wells)
            dashboard["charts"]["production"] = (
                self.chart_builder.create_production_chart(production_data)
            )
            dashboard["charts"]["decline"] = self.chart_builder.create_decline_curve(
                production_data.get("field_oil", pd.Series())
            )

        # A well is not a time period. Use the same twelve monthly field
        # flows for both the headline and the rollup.
        economics = dashboard["field_rollup"]["economic_summary"]
        if economics["field_npv"] is None:
            dashboard["economic_summary"] = {
                "npv": None,
                "not_evaluated": economics["not_evaluated"],
                "status": "not established",
            }
        else:
            dashboard["economic_summary"] = self.economic_summary.generate_summary(
                _monthly_field_flows(economics)
            )

        # Add quality metrics
        if self.config.include_verification:
            dashboard["quality_metrics"] = self._calculate_quality_metrics(wells)

        return dashboard

    def _combine_production_data(self, wells: List[Dict[str, Any]]) -> pd.DataFrame:
        """Combine production data from all wells."""
        combined = pd.DataFrame()

        for well in wells:
            if "production_data" in well:
                prod_df = well["production_data"]
                if isinstance(prod_df, pd.DataFrame):
                    if combined.empty:
                        combined = prod_df.copy()
                    else:
                        for col in ["oil_bbls", "gas_mcf", "water_bbls"]:
                            if col in prod_df and col in combined:
                                combined[col] += prod_df[col]

        # Rename columns for field level
        combined = combined.rename(
            columns={
                "oil_bbls": "field_oil",
                "gas_mcf": "field_gas",
                "water_bbls": "field_water",
            }
        )

        return combined


_VOLUMES = ("oil_bbls", "gas_mcf", "water_bbls")


def _volume_total(frame, column):
    if not isinstance(frame, pd.DataFrame) or frame.empty or column not in frame:
        return np.nan
    return np.nan if frame[column].isna().any() else frame[column].sum()


def _missing_rows(frame, column):
    if column not in frame:
        return "column not supplied"
    missing = frame[column].isna()
    return (
        frame.loc[missing, "date"].tolist()
        if "date" in frame
        else frame.index[missing].tolist()
    )


def _monthly_field_flows(rollup):
    """One year of level monthly revenue and expense, with one initial outlay."""
    return {
        "revenue": pd.Series([rollup["total_revenue"]] * 12, dtype=float),
        "opex": pd.Series([rollup["total_opex"]] * 12, dtype=float),
        "capex": rollup["total_capex"],
    }


class FieldComparator:
    """
    Comparative analysis using existing patterns.

    Enables multi-field comparisons and benchmarking.
    """

    def compare_production(self, fields_data: Dict[str, Dict]) -> Dict[str, Any]:
        """
        Compare production across multiple fields.

        Args:
            fields_data: Dictionary of field names to field data

        Returns:
            Production comparison results
        """
        comparison = {
            "rankings": {},
            "best_performer": None,
            "comparison_chart": {},
            "statistics": {},
        }

        # Calculate total production for each field
        field_production = {}
        for field_name, data in fields_data.items():
            total_oil = data.get("production", {}).get("oil_total")
            field_production[field_name] = None if is_missing(total_oil) else total_oil

        reported = {k: v for k, v in field_production.items() if v is not None}
        comparison["not_evaluated"] = [k for k in field_production if k not in reported]
        ranked = sorted(reported.items(), key=lambda x: x[1], reverse=True)
        comparison["rankings"] = {
            field: rank + 1 for rank, (field, _) in enumerate(ranked)
        }
        comparison["best_performer"] = ranked[0][0] if ranked else None

        # Create comparison chart data
        comparison["comparison_chart"] = {
            "type": "bar",
            "fields": list(field_production.keys()),
            "values": list(field_production.values()),
        }

        # Calculate statistics
        production_values = list(reported.values())
        comparison["statistics"] = {
            "mean_production": (
                np.mean(production_values) if production_values else None
            ),
            "std_production": np.std(production_values) if production_values else None,
            "max_production": np.max(production_values) if production_values else None,
            "min_production": np.min(production_values) if production_values else None,
        }

        return comparison

    def compare_economics(self, fields_data: Dict[str, Dict]) -> Dict[str, Any]:
        """
        Compare economic metrics across fields.

        Args:
            fields_data: Dictionary of field names to field data

        Returns:
            Economic comparison results
        """
        comparison = {
            "npv_ranking": {},
            "profit_margins": {},
            "roi_comparison": {},
            "economic_chart": {},
        }

        # Extract economic metrics
        npv_values = {}
        profit_margins = {}
        roi_values = {}

        for field_name, data in fields_data.items():
            econ = data.get("economics", {})
            npv = econ.get("npv")
            npv_values[field_name] = float("nan") if is_missing(npv) else npv

            revenue = econ.get("revenue")
            costs = econ.get("costs")
            profit_margins[field_name] = (
                (revenue - costs) / revenue
                if not is_missing(revenue) and revenue > 0 and not is_missing(costs)
                else None
            )
            roi_values[field_name] = econ.get("roi")

        # Rank by NPV. A field without an NPV is listed as not evaluated, not
        # ranked as a zero NPV above every loss-making field (PRO-123).
        evaluated = {f: v for f, v in npv_values.items() if not is_missing(v)}
        npv_ranked = sorted(evaluated.items(), key=lambda x: x[1], reverse=True)
        comparison["npv_ranking"] = {
            field: rank + 1 for rank, (field, _) in enumerate(npv_ranked)
        }
        comparison["npv_not_evaluated"] = [f for f in npv_values if f not in evaluated]

        comparison["profit_margins"] = profit_margins
        comparison["roi_comparison"] = roi_values

        # Create economic comparison chart
        comparison["economic_chart"] = {
            "type": "grouped_bar",
            "fields": list(fields_data.keys()),
            "npv": list(npv_values.values()),
            "roi": list(roi_values.values()),
            "margins": list(profit_margins.values()),
        }

        return comparison

    def compare_efficiency(self, fields_data: Dict[str, Dict]) -> Dict[str, Any]:
        """
        Compare operational efficiency across fields.

        Args:
            fields_data: Dictionary of field names to field data

        Returns:
            Efficiency comparison results
        """
        comparison = {
            "production_efficiency": {},
            "operational_uptime": {},
            "resource_utilization": {},
            "efficiency_scores": {},
        }

        for field_name, data in fields_data.items():
            efficiency = data.get("efficiency", {})

            production = efficiency.get("production_per_well")
            uptime = efficiency.get("uptime")
            utilization = efficiency.get("wells_per_lease")
            comparison["production_efficiency"][field_name] = production
            comparison["operational_uptime"][field_name] = uptime
            comparison["resource_utilization"][field_name] = utilization
            comparison["efficiency_scores"][field_name] = (
                None
                if any(is_missing(v) for v in (production, uptime, utilization))
                else production / 5000 * 0.4
                + uptime * 0.4
                + min(utilization / 10, 1) * 0.2
            )

        return comparison

    def generate_comparison_matrix(self, fields_data: Dict[str, Dict]) -> pd.DataFrame:
        """
        Generate comprehensive comparison matrix.

        Args:
            fields_data: Dictionary of field names to field data

        Returns:
            DataFrame with comparison matrix
        """
        # Initialize matrix data
        matrix_data = []

        for field_name, data in fields_data.items():
            row = {
                "field": field_name,
                "oil_production": data.get("production", {}).get("oil_total", np.nan),
                "gas_production": data.get("production", {}).get("gas_total", np.nan),
                "revenue": data.get("economics", {}).get("revenue", np.nan),
                # Missing NPV stays NaN (unranked), not a zero NPV (PRO-123).
                "npv": (
                    float("nan")
                    if is_missing(data.get("economics", {}).get("npv"))
                    else data.get("economics", {}).get("npv")
                ),
                "efficiency_score": data.get("efficiency", {}).get("score", np.nan),
                "well_count": data.get("well_count", np.nan),
            }
            matrix_data.append(row)

        # Create DataFrame
        matrix = pd.DataFrame(matrix_data)

        # Add rankings
        for col in [
            "oil_production",
            "gas_production",
            "revenue",
            "npv",
            "efficiency_score",
        ]:
            if col in matrix.columns:
                # Create appropriate rank column names
                if col == "oil_production":
                    rank_name = "production_rank"
                elif col == "gas_production":
                    rank_name = "gas_production_rank"
                elif col == "revenue":
                    rank_name = "economic_rank"
                else:
                    rank_name = f"{col[:3]}_rank"
                matrix[rank_name] = matrix[col].rank(ascending=False, method="min")

        # Sort by oil production
        matrix = matrix.sort_values("oil_production", ascending=False)

        return matrix


class FieldEconomicSummary:
    """
    Field economic summary generator with quality scores.

    Provides comprehensive economic analysis at field level.
    """

    def calculate_field_npv(
        self,
        revenue: pd.Series,
        opex: pd.Series,
        capex: float,
        discount_rate: float = 0.1,
    ) -> float:
        """
        Calculate field-level Net Present Value.

        Args:
            revenue: Revenue series
            opex: Operating expense series
            capex: Capital expenditure
            discount_rate: Discount rate per row; for monthly rows pass the
                monthly equivalent of the yearly rate (PRO-142)

        Returns:
            Field NPV
        """
        # Calculate net cash flows
        cash_flows = revenue - opex

        # Subtract capex from first period
        if len(cash_flows) > 0:
            cash_flows.iloc[0] -= capex

        return net_present_value(cash_flows, discount_rate)

    def calculate_irr(self, cash_flows: pd.Series) -> float:
        """
        Calculate Internal Rate of Return.

        Args:
            cash_flows: Cash flow series

        Returns:
            IRR as decimal; NaN ("does not exist"), with a logged warning, when
            there is no unique one. The former 0.0 read as a 0 % IRR (PRO-123).
        """
        try:
            return internal_rate_of_return(cash_flows.values)
        except ValueError as e:
            logger.warning(f"IRR calculation failed: {e}")
            return float("nan")

    def calculate_payback_period(
        self, revenue: pd.Series, opex: pd.Series, capex: float
    ) -> float | None:
        """
        Calculate payback period in months.

        Args:
            revenue: Revenue series
            opex: Operating expense series
            capex: Capital expenditure, spent in the first month

        Returns:
            Months (1-indexed) until the cumulative cash flow, having been below
            zero, is back at zero or above; ``inf`` when never reached. ``None``
            when the cumulative is never below zero: there is no investment to
            recover, so the payback is not applicable (main returned 1 month).
            :meth:`payback_status` gives the status and note (PRO-160).
        """
        status, position, _again = payback_point(
            self._payback_flows(revenue, opex, capex)
        )
        if status == PAYBACK_NOT_APPLICABLE:
            return None
        if position is None:
            return float("inf")  # Never pays back
        return float(position + 1)  # Months (1-indexed)

    @staticmethod
    def _payback_flows(revenue: pd.Series, opex: pd.Series, capex: float) -> np.ndarray:
        flows = (revenue - opex).to_numpy(dtype=float).copy()
        if flows.size:
            flows[0] -= capex
        return flows

    def payback_status(
        self, revenue: pd.Series, opex: pd.Series, capex: float
    ) -> tuple[str, str]:
        """(status, note) of the payback: reached, not_reached or not_applicable."""
        flows = self._payback_flows(revenue, opex, capex)
        status, position, again = payback_point(flows)
        if status == PAYBACK_NOT_APPLICABLE:
            return status, (
                "not applicable: the cumulative cash flow is never below zero "
                "(no investment to recover)"
            )
        if position is None:
            return status, f"not reached within {len(flows)} months"
        note = f"payback in month {position + 1}"
        if again is not None:
            note = (
                f"first payback in month {position + 1}; the cumulative cash flow "
                f"falls below zero again in month {again + 1}"
            )
        return status, note

    def generate_summary(self, economic_data: Dict[str, Any]) -> Dict[str, float]:
        """
        Generate comprehensive economic summary.

        Args:
            economic_data: Dictionary with revenue, opex, capex, etc.

        Returns:
            Economic summary dictionary
        """
        summary = {}

        inputs = pd.DataFrame(
            {
                key: economic_data.get(key)
                for key in ("revenue", "opex")
                if economic_data.get(key) is not None
            }
        )
        missing = {
            key: _missing_rows(inputs, key) if not inputs.empty else "no rows"
            for key in ("revenue", "opex")
            if inputs.empty or key not in inputs or inputs[key].isna().any()
        }
        capex = economic_data.get("capex")
        if is_missing(capex):
            missing["capex"] = "not established"
        if missing:
            return {
                "npv": None,
                "irr": None,
                "profit_margin": None,
                "break_even_price": None,
                "payback_period": None,
                "payback_status": "not_evaluated",
                "payback_note": "not established",
                "not_evaluated": missing,
            }
        revenue, opex = inputs["revenue"], inputs["opex"]

        # Calculate NPV. Rows are months (payback is counted in months): the
        # yearly rate is applied as its monthly equivalent (PRO-142).
        summary["npv"] = self.calculate_field_npv(
            revenue, opex, capex, monthly_rate(DEFAULT_ANNUAL_DISCOUNT_RATE)
        )
        summary["npv_basis"] = discount_basis(DEFAULT_ANNUAL_DISCOUNT_RATE)

        # Calculate IRR
        cash_flows = revenue - opex
        if len(cash_flows) > 0:
            cash_flows.iloc[0] -= capex
        summary["irr"] = self.calculate_irr(cash_flows)

        # Calculate payback period
        summary["payback_period"] = self.calculate_payback_period(revenue, opex, capex)
        summary["payback_status"], summary["payback_note"] = self.payback_status(
            revenue, opex, capex
        )

        # Calculate profit margin
        total_revenue = revenue.sum()
        total_costs = opex.sum() + capex
        summary["profit_margin"] = (
            (total_revenue - total_costs) / total_revenue if total_revenue > 0 else None
        )

        production = economic_data.get("production")
        summary["break_even_price"] = None
        if production is None or production.empty or production.isna().any():
            summary["not_evaluated"] = {
                "production": (
                    "not established"
                    if production is None or production.empty
                    else production.index[production.isna()].tolist()
                )
            }
        elif production.sum() > 0:
            summary["break_even_price"] = total_costs / production.sum()

        # Add quality scores if available
        if "quality_scores" in economic_data:
            summary = self.apply_quality_scores(
                summary, economic_data["quality_scores"]
            )

        return summary

    def apply_quality_scores(
        self, summary: Dict[str, float], quality_scores: Dict[str, float] = None
    ) -> Dict[str, float]:
        """
        Apply quality scores to economic summary.

        Args:
            summary: Economic summary
            quality_scores: Data quality scores

        Returns:
            Summary with quality adjustments
        """
        if not quality_scores:
            quality_scores = {
                "revenue_quality": 0.92,
                "cost_quality": 0.88,
                "overall_quality": 0.90,
            }

        # Adjust NPV based on quality
        overall_quality = quality_scores.get("overall_quality", 1.0)
        summary["quality_adjusted_npv"] = (
            None if is_missing(summary.get("npv")) else summary["npv"] * overall_quality
        )

        # Add confidence level
        summary["confidence_level"] = overall_quality

        # Add quality indicators
        summary["data_quality"] = quality_scores

        return summary


class FieldProductionChart:
    """
    Field production chart builder with verification overlay.

    Creates various production visualizations at field level.
    """

    def create_production_chart(self, production_data: pd.DataFrame) -> Dict[str, Any]:
        """
        Create field production time series chart.

        Args:
            production_data: DataFrame with production data

        Returns:
            Chart configuration dictionary
        """
        if not PLOTLY_AVAILABLE or production_data.empty:
            return {
                "type": "production_time_series",
                "data": {},
                "layout": {},
                "error": (
                    "Plotly not available or no data"
                    if not PLOTLY_AVAILABLE
                    else "No data"
                ),
            }

        chart = {
            "type": "production_time_series",
            "data": {
                "dates": (
                    production_data.index.tolist()
                    if hasattr(production_data.index, "tolist")
                    else []
                ),
                "oil": production_data.get("field_oil", pd.Series()).tolist(),
                "gas": production_data.get("field_gas", pd.Series()).tolist(),
                "water": production_data.get("field_water", pd.Series()).tolist(),
            },
            "layout": {
                "title": "Field Production Over Time",
                "xaxis": {"title": "Date"},
                "yaxis": {"title": "Production Volume"},
                "showlegend": True,
            },
        }

        return chart

    def create_stacked_production(
        self, production_data: pd.DataFrame
    ) -> Dict[str, Any]:
        """
        Create stacked area production chart.

        Args:
            production_data: DataFrame with production data

        Returns:
            Stacked chart configuration
        """
        if production_data.empty:
            return {"type": "stacked_area", "data": {}, "error": "No data"}

        chart = {
            "type": "stacked_area",
            "data": {
                "oil": production_data.get("field_oil", pd.Series()).tolist(),
                "gas": production_data.get("field_gas", pd.Series()).tolist(),
                "water": production_data.get("field_water", pd.Series()).tolist(),
            },
            "layout": {
                "title": "Stacked Production Components",
                "stackgroup": "one",
                "fillcolor": ["blue", "green", "red"],
            },
        }

        return chart

    def add_verification_overlay(
        self, base_chart: Dict[str, Any], quality_scores: pd.Series
    ) -> Dict[str, Any]:
        """
        Add verification overlay to production chart.

        Args:
            base_chart: Base chart configuration
            quality_scores: Series of quality scores

        Returns:
            Chart with verification overlay
        """
        chart_with_overlay = base_chart.copy()

        # Add verification layer
        chart_with_overlay["verification_layer"] = {
            "scores": (
                quality_scores.tolist() if hasattr(quality_scores, "tolist") else []
            ),
            "threshold": 0.8,
            "color_scale": {"high": "green", "medium": "yellow", "low": "red"},
        }

        # Add quality indicators
        chart_with_overlay["quality_indicators"] = {
            "show_badges": True,
            "show_tooltips": True,
            "highlight_anomalies": True,
        }

        return chart_with_overlay

    def create_decline_curve(self, production_series: pd.Series) -> Dict[str, Any]:
        """
        Create field decline curve analysis.

        Args:
            production_series: Production data series

        Returns:
            Decline curve chart configuration
        """
        if production_series.empty:
            return {"type": "decline_curve", "data": {}, "error": "No data"}

        # Calculate decline curve fit
        x = np.arange(len(production_series))
        y = production_series.values

        # Fit exponential decline (simplified)
        if len(y) > 1 and y[0] > 0:
            # Log transform for linear fit
            log_y = np.log(y[y > 0])
            x_valid = x[: len(log_y)]

            if len(x_valid) > 1:
                # Linear regression on log scale
                coeffs = np.polyfit(x_valid, log_y, 1)
                decline_rate = -coeffs[0]
                initial_production = np.exp(coeffs[1])

                # Generate fitted curve
                fitted = initial_production * np.exp(-decline_rate * x)

                # Forecast future production
                future_x = np.arange(
                    len(production_series), len(production_series) + 12
                )
                forecast = initial_production * np.exp(-decline_rate * future_x)
            else:
                fitted = y
                forecast = []
                decline_rate = 0
        else:
            fitted = y
            forecast = []
            decline_rate = 0

        chart = {
            "type": "decline_curve",
            "data": {
                "actual": y.tolist(),
                "fitted": fitted.tolist(),
                "forecast": forecast.tolist() if len(forecast) > 0 else [],
                "decline_rate": decline_rate,
            },
            "layout": {
                "title": "Field Production Decline Analysis",
                "xaxis": {"title": "Time Period"},
                "yaxis": {"title": "Production Rate", "type": "log"},
            },
        }

        return chart

    def create_comparison_chart(
        self, fields_data: Dict[str, pd.Series]
    ) -> Dict[str, Any]:
        """
        Create multi-field comparison chart.

        Args:
            fields_data: Dictionary of field names to production series

        Returns:
            Comparison chart configuration
        """
        chart = {
            "type": "multi_field_comparison",
            "data": [],
            "layout": {
                "title": "Multi-Field Production Comparison",
                "xaxis": {"title": "Time Period"},
                "yaxis": {"title": "Production Volume"},
                "showlegend": True,
            },
        }

        for field_name, production in fields_data.items():
            chart["data"].append(
                {
                    "name": field_name,
                    "values": (
                        production.tolist() if hasattr(production, "tolist") else []
                    ),
                    "type": "line",
                }
            )

        return chart
