"""
Main orchestrator for SME financial analysis pipeline

This module coordinates all components of the financial analysis:
- Data loading (production, drilling, completion)
- Lease grouping and development assignment
- Cash flow calculations
- Report generation
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from worldenergydata.common import get_logger

# Import comprehensive report components as needed
from ...reports.comprehensive.hierarchical_aggregator import CostStructure, PriceDeck
from .cash_flow_calculator import (
    CashFlowCalculator,
    DevelopmentType,
    FinancialParameters,
)
from .data_loader import SMEDataLoader, pick_column, well_column
from .drilling_completion import DrillingCompletionProcessor
from .lease_grouper import LeaseGrouper
from .report_generator import ReportGenerator
from .validators import (
    OIL_VOLUME_COLUMNS,
    DataValidator,
    is_finite_number,
    oil_volume_column,
)

WELL_ID_COLUMNS = ["API_WELL_NUMBER", "API", "API12", "WELL_NAME", "WELL"]
NO_DRILLING_WARNING = (
    "No drilling and completion data: drilling and completion CAPEX not included"
)

logger = get_logger(__name__)


@dataclass
class AnalysisConfig:
    """Configuration for financial analysis"""

    input_path: str
    output_path: str
    start_date: str = "2020-01-01"
    end_date: str = "2024-12-31"
    developments: List[str] = field(default_factory=list)
    oil_price_scenario: str = "mid"  # low, mid, high
    discount_rate: float = 0.10
    tax_rate: float = 0.35
    working_interest: float = 1.0
    net_revenue_interest: float = 0.875
    version: str = "V20"
    # Optional drilling and completion workbook (monthly DRILL_DAYS and
    # COMP_DAYS by well); without it no D&C CAPEX is included.
    drilling_path: Optional[str] = None

    # Processing options
    use_cache: bool = True
    parallel_processing: bool = True
    max_workers: int = 4
    chunk_size: int = 10000

    # Development type mappings
    development_types: Dict[str, str] = field(
        default_factory=lambda: {
            "Stones": "subsea",
            "Anchor": "dry_tree",
            "Stampede": "subsea",
            "Julia": "subsea",
        }
    )

    def __post_init__(self):
        """Validate configuration after initialization"""
        self.start_date = pd.to_datetime(self.start_date)
        self.end_date = pd.to_datetime(self.end_date)

        if self.start_date > self.end_date:
            raise ValueError("Start date must be before end date")

        if not 0 <= self.discount_rate <= 1:
            raise ValueError("Discount rate must be between 0 and 1")

        if not 0 <= self.tax_rate <= 1:
            raise ValueError("Tax rate must be between 0 and 1")


@dataclass
class AnalysisResult:
    """Result of financial analysis"""

    success: bool
    output_file: Optional[str] = None
    development_results: Optional[Dict] = None
    metrics_summary: Optional[Dict] = None
    error_message: Optional[str] = None
    execution_time: Optional[float] = None
    warnings: List[str] = field(default_factory=list)


class FinancialAnalyzer:
    """Main orchestrator for SME financial analysis"""

    def __init__(self, config: AnalysisConfig):
        """
        Initialize the analyzer with configuration

        Args:
            config: Analysis configuration
        """
        self.config = config

        # Initialize components
        self.data_loader = SMEDataLoader(data_path=Path(config.input_path))

        self.lease_grouper = LeaseGrouper()
        self.drilling_loader = DrillingCompletionProcessor()
        self.cash_flow_calculator = CashFlowCalculator()
        self.report_generator = ReportGenerator()

        # Initialize validator
        self.validator = DataValidator()

        # Initialize price deck and cost structure from comprehensive reports
        self._init_economics()

        logger.info(f"Initialized FinancialAnalyzer with config: {config}")

    def _init_economics(self):
        """Initialize economic parameters from comprehensive reports"""
        # Create price deck based on scenario
        self.price_deck = PriceDeck()
        if self.config.oil_price_scenario == "low":
            self.price_deck.oil_price = 60.00
        elif self.config.oil_price_scenario == "high":
            self.price_deck.oil_price = 90.00
        else:  # mid
            self.price_deck.oil_price = 75.00

        # Create cost structure
        self.cost_structure = CostStructure()

        # Set financial parameters
        self.financial_params = FinancialParameters(
            discount_rate_annual=self.config.discount_rate,
            corporate_tax_rate=self.config.tax_rate,
            royalty_rate=1.0
            - self.config.net_revenue_interest,  # Convert NRI to royalty
            wti_base_price=self.price_deck.oil_price,
        )
        # The calculator prices, discounts and taxes with these parameters.
        self.cash_flow_calculator.params = self.financial_params

    def run_analysis(self, output_path: Optional[str] = None) -> AnalysisResult:
        """
        Run complete financial analysis pipeline

        Args:
            output_path: Path for output Excel file

        Returns:
            AnalysisResult with status and output information
        """
        import time

        start_time = time.time()

        try:
            logger.info("Starting financial analysis pipeline")

            # Load data
            production_data, drilling_data = self.load_data()

            # Validate input data
            # Each validator returns (is_valid, errors); the tuple itself is
            # always truthy, so test the flag (issue #1873).
            valid, errors = self.validator.validate_production_data(production_data)
            if not valid:
                raise ValueError(
                    "Production data validation failed: " + "; ".join(errors)
                )

            if drilling_data is not None:
                valid, errors = self.validator.validate_drilling_data(drilling_data)
                if not valid:
                    raise ValueError(
                        "Drilling data validation failed: " + "; ".join(errors)
                    )

            warnings = [] if drilling_data is not None else [NO_DRILLING_WARNING]

            # Process developments
            development_results = self.process_developments(
                production_data, drilling_data
            )

            # A run in which no development was calculated is a failure, not
            # a success with an empty report (issue #1873).
            if not development_results:
                raise ValueError("No development to evaluate")
            failed = {
                name: res["error"]
                for name, res in development_results.items()
                if "error" in res
            }
            if len(failed) == len(development_results):
                raise ValueError(
                    "No development was evaluated: "
                    + "; ".join(f"{name}: {error}" for name, error in failed.items())
                )

            # Generate report
            if output_path is None:
                output_path = (
                    Path(self.config.output_path)
                    / f"financial_analysis_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
                )

            report_path = self.generate_report(development_results, str(output_path))

            # Calculate summary metrics
            metrics_summary = self._calculate_summary_metrics(development_results)

            # Validate output: failed developments and NPVs that are not
            # finite numbers are reported as warnings on the result.
            warnings.extend(self.validator.result_warnings(development_results))
            for warning in warnings:
                logger.warning(warning)

            execution_time = time.time() - start_time
            logger.info(
                f"Analysis completed successfully in {execution_time:.2f} seconds"
            )

            return AnalysisResult(
                success=True,
                output_file=report_path,
                development_results=development_results,
                metrics_summary=metrics_summary,
                execution_time=execution_time,
                warnings=warnings,
            )

        except Exception as e:
            logger.error(f"Analysis failed: {str(e)}")
            return AnalysisResult(
                success=False,
                error_message=str(e),
                execution_time=time.time() - start_time,
            )

    def load_data(self) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """
        Load production and drilling data

        Returns:
            Tuple of (production_data, drilling_data)
        """
        logger.info("Loading data from repository")

        # The loader takes no dates; the analysis period is applied here.
        production_data = self._within_period(self.data_loader.load_production_data())

        # Drilling and completion days come only from a configured workbook;
        # None means no D&C CAPEX (warned on the result).
        drilling_data = None
        if self.config.drilling_path:
            monthly, _totals = self.data_loader.load_drilling_completion_data(
                self.config.drilling_path
            )
            # A configured workbook that yields no monthly days would drop its
            # CAPEX without a warning; refuse it (issue #1873).
            if monthly is None or monthly.empty:
                raise ValueError(
                    f"drilling workbook {self.config.drilling_path} has no sheet "
                    "with a well, a month, DRILL_DAYS and COMP_DAYS"
                )
            drilling_data = self._within_period(monthly)

        logger.info(
            f"Loaded {len(production_data)} production records and "
            f"{0 if drilling_data is None else len(drilling_data)} drilling records"
        )

        return production_data, drilling_data

    def _within_period(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Rows whose YearMonth lies in the configured analysis period."""
        if frame is None or frame.empty or "YearMonth" not in frame.columns:
            return frame
        months = pd.to_datetime(frame["YearMonth"], errors="coerce")
        # Unparseable months are kept so that validation reports them.
        keep = months.isna() | (
            (months >= self.config.start_date) & (months <= self.config.end_date)
        )
        return frame[keep]

    def process_developments(
        self,
        production_data: pd.DataFrame,
        drilling_data: Optional[pd.DataFrame] = None,
    ) -> Dict:
        """
        Process each development and calculate financials

        Args:
            production_data: Production data
            drilling_data: Drilling and completion data

        Returns:
            Dictionary with results for each development
        """
        logger.info("Processing developments")

        # Group leases by development
        if self.config.developments:
            # Only the requested developments, matched by DEV_NAME (the list
            # used to reach the grouper as its lease-format flag and every
            # development was evaluated, issue #1873).
            if "DEV_NAME" not in production_data.columns:
                raise ValueError(
                    "developments were requested but production has no DEV_NAME"
                )
            groups = self.lease_grouper.group_by_development(production_data)
            by_key = {name.strip().upper(): name for name in groups}
            missing = [
                dev
                for dev in self.config.developments
                if dev.strip().upper() not in by_key
            ]
            if missing:
                raise ValueError(
                    f"no production for requested developments: {', '.join(missing)}"
                )
            development_groups = {
                dev: groups[by_key[dev.strip().upper()]]
                for dev in self.config.developments
            }
        else:
            # Auto-detect developments - group all as single development for now
            development_groups = {"All_Leases": production_data}

        results = {}

        for dev_name, dev_data in development_groups.items():
            logger.info(f"Processing development: {dev_name}")

            try:
                # Get development type
                dev_type = self.config.development_types.get(dev_name, "subsea")

                # Process single development
                dev_results = self._process_single_development(
                    dev_name, dev_data, drilling_data, dev_type
                )

                results[dev_name] = dev_results

            except Exception as e:
                logger.error(f"Error processing {dev_name}: {str(e)}")
                results[dev_name] = {
                    "error": str(e),
                    "cash_flow": pd.DataFrame(),
                    "metrics": {},
                }

        return results

    def _process_single_development(
        self,
        name: str,
        production_data: pd.DataFrame,
        drilling_data: Optional[pd.DataFrame],
        development_type: str,
    ) -> Dict:
        """
        Process a single development

        Args:
            name: Development name
            production_data: Production data for this development
            drilling_data: Drilling data (optional)
            development_type: Type of development (subsea, dry_tree)

        Returns:
            Dictionary with cash flow and metrics
        """
        # The calculator takes one oil column per month (or per well and
        # month), the D&C days as {well: {"drill_days": {month: days}, ...}}
        # and a DevelopmentType (issue #1873: the call used other names).
        monthly_oil = _monthly_oil(production_data)
        oil = monthly_oil.drop(columns="YearMonth").sum(axis=1)
        producing = monthly_oil.loc[oil > 0, "YearMonth"]
        first_oil_date = producing.min() if not producing.empty else None
        producer_count = _producer_count(production_data)

        cash_flow_df = self.cash_flow_calculator.calculate_monthly_cash_flow(
            production_df=monthly_oil,
            drilling_data=_drilling_day_maps(drilling_data, name),
            development_type=DevelopmentType(development_type),
            first_oil_date=first_oil_date,
            producer_count=producer_count,
        )

        # Calculate financial metrics
        metrics = self.calculate_financial_metrics(cash_flow_df)

        return {
            "cash_flow": cash_flow_df,
            "metrics": metrics,
            "first_oil": first_oil_date,
            "development_type": development_type,
            "producer_count": producer_count,
            "total_wells": producer_count,
        }

    def calculate_financial_metrics(self, cash_flow_df: pd.DataFrame) -> Dict:
        """
        Calculate financial metrics for a cash flow stream

        Args:
            cash_flow_df: DataFrame with cash flow data

        Returns:
            Dictionary with financial metrics
        """
        if cash_flow_df.empty:
            return {}

        # NPV, MIRR and totals come from the calculator, with its monthly
        # discounting (the analyzer called NPV and MIRR methods that do not
        # exist, issue #1873). total_revenue is gross; net_revenue is after
        # royalty and severance.
        metrics = self.cash_flow_calculator.calculate_financial_metrics(cash_flow_df)

        # Payback: the month (a date, not a duration) in which the cumulative
        # cash flow first turns positive; None when it never does.
        cum_cash_flow = cash_flow_df["Net_Cash_Flow"].cumsum()
        metrics["payback_months"] = (
            (cum_cash_flow > 0).idxmax() if (cum_cash_flow > 0).any() else None
        )
        total_capex = metrics["total_capex"]
        metrics["roi"] = (
            (metrics["net_revenue"] - metrics["total_opex"] - total_capex) / total_capex
            if total_capex > 0
            else 0
        )
        return metrics

    def generate_report(self, development_results: Dict, output_path: str) -> str:
        """
        Generate Excel report

        Args:
            development_results: Results for all developments
            output_path: Path for output file

        Returns:
            Path to generated report
        """
        logger.info(f"Generating report: {output_path}")

        # Generate report using report generator
        report_path = self.report_generator.generate_report(
            development_data=development_results,
            output_path=output_path,
            version=self.config.version,
            discount_rate=self.config.discount_rate,
        )

        logger.info(f"Report generated: {report_path}")

        return report_path

    def _calculate_summary_metrics(self, development_results: Dict) -> Dict:
        """
        Calculate summary metrics across all developments

        Args:
            development_results: Results for all developments

        Returns:
            Dictionary with summary metrics
        """
        # A development without a figure (failed, or the key absent or NaN) is
        # not a zero: the total is not evaluated and the developments are named
        # under ``not_evaluated`` (PRO-142; main summed them as 0).
        totals: dict[str, float | None] = {}
        not_evaluated: dict[str, list[str]] = {}
        for key in ("npv", "total_oil_bbls", "total_revenue", "total_capex"):
            values, missing = [], []
            for name, res in development_results.items():
                # The results check's finite-real test: None, pd.NA, NaN, inf
                # and text are not figures (pd.NA and "1.0" raised here).
                value = (res.get("metrics") or {}).get(key)
                if not is_finite_number(value):
                    missing.append(name)
                else:
                    values.append(float(value))
            label = "total_npv" if key == "npv" else key
            totals[label] = None if missing else float(sum(values))
            if missing:
                not_evaluated[label] = missing

        development_count = len(development_results)
        successful_count = sum(
            1 for res in development_results.values() if "error" not in res
        )

        total_npv = totals["total_npv"]
        return {
            "total_npv": total_npv,
            "total_oil_bbls": totals["total_oil_bbls"],
            "total_revenue": totals["total_revenue"],
            "total_capex": totals["total_capex"],
            "development_count": development_count,
            "successful_count": successful_count,
            "average_npv": (
                total_npv / development_count
                if total_npv is not None and development_count
                else None
            ),
            "not_evaluated": not_evaluated,
        }


def _numbers(series: pd.Series) -> pd.Series:
    """Validated volumes or days as floats (text is stripped first)."""
    text = series.map(lambda v: v.strip() if isinstance(v, str) else v)
    return pd.to_numeric(text.mask(text.eq("")), errors="coerce").astype("float64")


def _months(series: pd.Series, what: str) -> pd.Series:
    """Calendar month start of each date; a missing month is an error."""
    months = pd.to_datetime(series).dt.to_period("M").dt.to_timestamp()
    if months.isna().any():
        raise ValueError(
            f"missing {what} month at rows {series.index[months.isna()].tolist()}"
        )
    return months


def _monthly_oil(production_data: pd.DataFrame) -> pd.DataFrame:
    """Oil volume (bbl) by month, in the calculator's YearMonth layout.

    One row per well and month; the oil column (OIL_BBL or MON_O_PROD_VOL)
    is summed over wells. There is no wide (one column per well) layout.
    """
    if production_data is None or production_data.empty:
        raise ValueError("no production rows for this development")
    months = _months(production_data["YearMonth"], "production")
    oil_column = oil_volume_column(production_data)
    if oil_column is None:
        raise ValueError(
            f"no oil volume column ({' or '.join(OIL_VOLUME_COLUMNS)}): "
            "gas or water volumes are not oil"
        )
    volumes = pd.DataFrame({oil_column: _numbers(production_data[oil_column])})
    # min_count=1: a month whose volumes are all missing stays missing.
    monthly = volumes.groupby(months.to_numpy()).sum(min_count=1)
    return monthly.rename_axis("YearMonth").reset_index()


def _producer_count(production_data: pd.DataFrame):
    """Wells with oil, or None when the table does not identify wells."""
    well = pick_column(production_data, WELL_ID_COLUMNS)
    if well is None:
        return None
    producing = _numbers(production_data[oil_volume_column(production_data)]) > 0
    return int(production_data.loc[producing, well].nunique())


def _drilling_day_maps(drilling_data: Optional[pd.DataFrame], development: str):
    """D&C days as {well: {"drill_days": {month: days}, "comp_days": {...}}}.

    The rows of one development are used: all rows for the single
    "All_Leases" development, otherwise rows whose DEV_NAME matches. A blank
    day leaves the total of its well and month unknown (not the sum of the
    known days), so the CAPEX it would set is not established.
    """
    if drilling_data is None or drilling_data.empty:
        return {}
    frame = drilling_data
    if development != "All_Leases":
        dev = pick_column(frame, ["DEV_NAME"])
        if dev is None:
            raise ValueError(
                f"drilling data has no DEV_NAME: cannot assign it to {development}"
            )
        names = frame[dev].astype(str).str.strip().str.upper()
        frame = frame[names == development.strip().upper()]
        if frame.empty:
            return {}
    month = pick_column(frame, ["YearMonth"])
    well = well_column(frame)  # refuses blank well identifiers
    if month is None or well is None:
        raise ValueError("drilling data needs YearMonth and a well column")
    months = _months(frame[month], "drilling")
    maps: Dict[str, Dict[str, Dict[pd.Timestamp, float]]] = {}
    for key, column in (("drill_days", "DRILL_DAYS"), ("comp_days", "COMP_DAYS")):
        if column not in frame.columns:
            continue
        days = _numbers(frame[column])
        keys = [frame[well].to_numpy(), months.to_numpy()]
        by_month = days.groupby(keys).agg(lambda d: d.sum(skipna=False))
        for (well_id, month_start), value in by_month.items():
            maps.setdefault(well_id, {}).setdefault(key, {})[month_start] = value
    return maps
