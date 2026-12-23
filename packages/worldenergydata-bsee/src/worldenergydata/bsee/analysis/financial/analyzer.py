"""
Main orchestrator for SME financial analysis pipeline

This module coordinates all components of the financial analysis:
- Data loading (production, drilling, completion)
- Lease grouping and development assignment
- Cash flow calculations
- Report generation
"""

import os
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
from .data_loader import WELL_ID_COLUMNS as FILE_WELL_ID_COLUMNS
from .data_loader import (
    SMEDataLoader,
    parse_months,
    pick_column,
    production_files,
    well_column,
    well_ids,
)
from .drilling_completion import DrillingCompletionProcessor
from .lease_grouper import LeaseGrouper
from .report_generator import ReportGenerator
from .validators import (
    OIL_VOLUME_COLUMNS,
    DataValidator,
    is_finite_number,
    oil_volume_column,
    parse_numbers,
)

# The loader puts each production file's own identifier in WELL_ID (r7: a
# file with API12 after one with API counted the two wells as one).
WELL_ID_COLUMNS = ["WELL_ID"] + FILE_WELL_ID_COLUMNS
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
            # Anchor's wells are subsea, tied back to a semisubmersible
            # (Chevron, 12 Aug 2024; config/analysis/lower_tertiary/
            # lease_mapping_fdas.yml: subsea20). r7: it was dry_tree.
            "Anchor": "subsea",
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

        check_economics(self)


OIL_PRICES = {"low": 60.00, "mid": 75.00, "high": 90.00}  # USD/bbl, flat WTI


def check_economics(config: "AnalysisConfig") -> None:
    """Refuse rates and interests the calculation cannot use.

    Called at construction and again whenever the analyzer reads the
    economics, so a value changed on the config afterwards is checked too
    (r6: WI 0.5 set after construction was run with full costs).
    """
    # Only the three scenarios have a price; "custom" fell back to 75 USD/bbl
    # while the CLI accepted --custom-oil-price (r7).
    if config.oil_price_scenario not in OIL_PRICES:
        raise ValueError(
            f"oil price scenario {config.oil_price_scenario!r} is not supported: "
            "use " + ", ".join(OIL_PRICES)
        )

    if not 0 <= config.discount_rate <= 1:
        raise ValueError("Discount rate must be between 0 and 1")

    if not 0 <= config.tax_rate <= 1:
        raise ValueError("Tax rate must be between 0 and 1")

    # Revenue is taken at the net revenue interest, but OPEX and CAPEX
    # are charged in full: a smaller working interest would report an
    # NPV with the full costs against a share of the revenue (r5).
    if config.working_interest != 1:
        raise ValueError(
            "a working interest other than 1 is not supported: "
            "costs are charged at 100 %"
        )
    if not 0 <= config.net_revenue_interest <= 1:
        raise ValueError("Net revenue interest must be between 0 and 1")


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
        check_economics(self.config)
        # Create price deck based on scenario
        self.price_deck = PriceDeck()
        self.price_deck.oil_price = OIL_PRICES[self.config.oil_price_scenario]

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

    def run_analysis(
        self, output_path: Optional[str] = None, write_report: bool = True
    ) -> AnalysisResult:
        """
        Run complete financial analysis pipeline

        Args:
            output_path: Path for output Excel file
            write_report: False for a dry run: nothing is written (r6)

        Returns:
            AnalysisResult with status and output information
        """
        import time

        start_time = time.time()

        try:
            logger.info("Starting financial analysis pipeline")

            # Price, tax and discount rate are taken from the config once per
            # run; the workbook labels the NPV with the rate the calculator
            # used (r4: a rate changed after construction was used for the
            # label but not for the NPV).
            self._init_economics()
            # The input directory is read from the config at the start of the
            # run, so the guard below and the loader read the same files (r7:
            # the loader kept the directory given at construction).
            self.data_loader.data_path = Path(self.config.input_path)

            # The report may not replace an input file: openpyxl overwrites
            # the path it saves to (r6: the production workbook was lost).
            if output_path is None and write_report:
                output_path = (
                    Path(self.config.output_path)
                    / f"financial_analysis_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
                )
            if write_report:
                self._refuse_input_as_output(output_path)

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

            # The requested developments and their monthly coverage, as
            # --validate-only checks them (r4).
            errors = self.input_errors(production_data, drilling_data)
            if errors:
                raise ValueError("; ".join(errors))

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

            # Generate report (not in a dry run)
            report_path = None
            if write_report:
                report_path = self.generate_report(
                    development_results, str(output_path)
                )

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

    def _refuse_input_as_output(self, output_path) -> None:
        """Fail when the report would be saved over a file the run reads.

        The report is an .xlsx workbook; any other name is refused before
        anything is written (r7: a .csv target was overwritten, then failed).
        A target that exists is compared by file identity, so a hard link or
        another spelling of an input is refused too (r7).
        """
        try:
            inputs = list(production_files(Path(self.config.input_path)))
        except FileNotFoundError:  # loading reports it
            inputs = []
        if self.config.drilling_path:
            inputs.append(Path(self.config.drilling_path))
        target = Path(output_path)

        def same(path: Path) -> bool:
            if target.resolve() == Path(path).resolve():
                return True
            return (
                target.exists()
                and Path(path).exists()
                and os.path.samefile(target, path)
            )

        if any(same(path) for path in inputs):
            raise ValueError(
                f"output file {output_path} is an input of this analysis: "
                "choose another output file"
            )
        if target.suffix.lower() != ".xlsx":
            raise ValueError(f"output file {output_path} must end in .xlsx")

    def load_data(self) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """
        Load production and drilling data

        Returns:
            Tuple of (production_data, drilling_data)
        """
        logger.info("Loading data from repository")

        # The loader takes no dates; the analysis period is applied here. The
        # whole history is kept to find each development's first oil (r7).
        self._all_production = self.data_loader.load_production_data()
        production_data = self._within_period(self._all_production)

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
        months = parse_months(frame["YearMonth"])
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

        results = {}

        for dev_name, (dev_data, key, dev_type) in self._selection(
            production_data, drilling_data
        ).items():
            logger.info(f"Processing development: {dev_name}")

            try:
                dev_results = self._process_single_development(
                    dev_name, dev_data, _drilling_day_maps(drilling_data, key), dev_type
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

    def _selection(
        self,
        production_data: pd.DataFrame,
        drilling_data: Optional[pd.DataFrame] = None,
    ) -> Dict:
        """{name: (production, key, cost type)} of each development evaluated.

        DEV_NAME and the requests are compared trimmed and case-folded, so
        "A" and "a" are one development; a development requested twice under
        two spellings is refused (r4: its oil was counted twice). The key
        selects drilling rows too. Without a request all production is one
        development, "All_Leases", with key None (every drilling row); its
        cost type is the one type of the developments in it (r5: Anchor was
        priced subsea), and production of two types is refused. The
        aggregate charges every drilling row, so the developments named in
        drilling count as its members too (r7: a subsea development's rig day
        was charged at the dry-tree rate of the one producing development).
        """
        types = _development_types(self.config.development_types)
        requested = list(self.config.developments)
        if not requested:
            kinds = ["subsea"]
            names = set()
            if "DEV_NAME" in production_data.columns:
                names |= set(_dev_keys(production_data["DEV_NAME"]))
            if drilling_data is not None and not drilling_data.empty:
                dev = pick_column(drilling_data, ["DEV_NAME"])
                if dev is not None:
                    named = drilling_data[dev].notna() & drilling_data[dev].astype(
                        str
                    ).str.strip().ne("")
                    names |= set(_dev_keys(drilling_data.loc[named, dev]))
            if names:
                kinds = sorted({types.get(name, "subsea") for name in names})
            if len(kinds) > 1:
                raise ValueError(
                    f"All_Leases mixes development types ({', '.join(kinds)}): "
                    "request the developments separately"
                )
            # A dry-tree rig is charged at the MODU rate before first oil, and
            # each development has its own first oil; one aggregate has one
            # (r6: B's day before its first oil was charged the dry rate).
            if kinds == ["dry_tree"] and len(names) > 1:
                raise ValueError(
                    "All_Leases combines dry-tree developments "
                    f"({', '.join(sorted(names))}) that each have their own "
                    "first oil: request them separately"
                )
            return {"All_Leases": (production_data, None, kinds[0])}
        if "DEV_NAME" not in production_data.columns:
            raise ValueError(
                "developments were requested but production has no DEV_NAME"
            )
        keys = [_dev_key(name) for name in requested]
        repeated = [name for name, key in zip(requested, keys) if keys.count(key) > 1]
        if repeated:
            raise ValueError(
                f"developments requested more than once: {', '.join(repeated)}"
            )
        names = _dev_keys(production_data["DEV_NAME"])
        selection = {
            name: (production_data[names == key], key, types.get(key, "subsea"))
            for name, key in zip(requested, keys)
        }
        missing = [name for name, (group, _, _) in selection.items() if group.empty]
        if missing:
            raise ValueError(
                f"no production for requested developments: {', '.join(missing)}"
            )
        return selection

    def input_errors(
        self,
        production_data: pd.DataFrame,
        drilling_data: Optional[pd.DataFrame] = None,
    ) -> List[str]:
        """Selection, assignment and monthly coverage errors of validated input.

        Shared by the run and --validate-only. With requested developments,
        every drilling row must name its development (r5: a sheet without
        DEV_NAME was dropped with its CAPEX). Each selected production
        history must have a row for every month from its first to its last;
        months that drilling adds before or after it are not gaps.
        """
        try:
            selection = self._selection(production_data, drilling_data)
        except ValueError as error:
            return [str(error)]
        errors = []
        if self.config.developments and drilling_data is not None:
            unnamed = _unnamed_rows(drilling_data)
            if unnamed:
                errors.append(
                    "drilling rows without DEV_NAME cannot be assigned to a "
                    f"requested development: rows {unnamed}"
                )
        for name, (frame, key, kind) in selection.items():
            error = self._first_oil_error(name, frame, key, kind, drilling_data)
            if error:
                errors.append(error)
            months = pd.DatetimeIndex(parse_months(frame["YearMonth"]).dropna())
            if months.empty:
                continue
            every = pd.date_range(months.min(), months.max(), freq="MS")
            missing = every.difference(months)
            if len(missing):
                errors.append(
                    f"{name}: no production rows for "
                    + ", ".join(missing.strftime("%Y-%m"))
                )
        return errors

    def _first_oil_error(self, name, frame, key, kind, drilling_data):
        """An error when a dry-tree rig rate depends on an unseen first oil.

        A dry-tree rig is charged the MODU rate before first oil and the dry
        rate from it. First oil is taken from the production in the period;
        when the whole history puts it elsewhere (before the start, or after
        the end of the period) the rate is withheld (r7: ending the period
        before first oil charged an earlier rig day the dry rate).
        """
        if kind != "dry_tree" or drilling_data is None:
            return None
        try:
            if not _drilling_day_maps(drilling_data, key):
                return None
        except ValueError:  # reported by the other checks
            return None
        history = getattr(self, "_all_production", None)
        if history is None:
            history = frame
        elif key is not None:
            history = history[_dev_keys(history["DEV_NAME"]) == key]
        first = _first_oil(frame)
        if first is not None and first == _first_oil(history):
            return None
        return (
            f"{name}: the dry-tree rig rate needs first oil inside the analysis "
            "period; widen the period to include first oil"
        )

    def _process_single_development(
        self,
        name: str,
        production_data: pd.DataFrame,
        drilling_days: Dict,
        development_type: str,
    ) -> Dict:
        """
        Process a single development

        Args:
            name: Development name
            production_data: Production data for this development
            drilling_days: D&C days of this development by well and month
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
            drilling_data=drilling_days,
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
            discount_rate=self.cash_flow_calculator.params.discount_rate_annual,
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
        #
        # Each NPV is discounted to its development's first cash-flow month.
        # NPVs are added at one valuation month, the earliest of them (r5: a
        # February NPV was added to a January one undiscounted); an NPV
        # without a month cannot be moved and, beside others, is not added.
        npvs = {
            name: (res.get("metrics") or {}).get("npv")
            for name, res in development_results.items()
        }
        starts = {
            name: _first_month(development_results[name])
            for name, npv in npvs.items()
            if is_finite_number(npv)
        }
        dated = [start for start in starts.values() if start is not None]
        valuation = min(dated) if dated else None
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
                elif key != "npv" or len(starts) == 1:
                    values.append(float(value))
                elif starts[name] is None:
                    missing.append(name)
                elif starts[name] == valuation:
                    values.append(float(value))
                else:
                    values.append(
                        float(value) / self._discount(valuation, starts[name])
                    )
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
            "npv_valuation_month": valuation,
            "average_npv": (
                total_npv / development_count
                if total_npv is not None and development_count
                else None
            ),
            "not_evaluated": not_evaluated,
        }

    def _discount(self, valuation: pd.Timestamp, start: pd.Timestamp) -> float:
        """Discount factor of a month after the valuation month."""
        months = (start.year - valuation.year) * 12 + start.month - valuation.month
        rate = self.cash_flow_calculator.params.get_monthly_discount_rate()
        return (1.0 + rate) ** months


def development_names(production_data: pd.DataFrame) -> List[str]:
    """Distinct DEV_NAMEs as the selection matches them.

    Trimmed and case-folded, so "A" and " a " are one development, shown in
    their first trimmed spelling. Blank names and a table without DEV_NAME
    give none.
    """
    if "DEV_NAME" not in production_data.columns:
        return []
    names: Dict[str, str] = {}
    for name in production_data["DEV_NAME"].dropna().astype(str).str.strip():
        if name:
            names.setdefault(_dev_key(name), name)
    return list(names.values())


def _first_month(result: Dict) -> Optional[pd.Timestamp]:
    """First month of a development's cash flow, or None without one."""
    cash_flow = result.get("cash_flow")
    if isinstance(cash_flow, pd.DataFrame) and isinstance(
        cash_flow.index, pd.DatetimeIndex
    ):
        if len(cash_flow.index):
            return cash_flow.index.min()
    return None


def _first_oil(production_data: pd.DataFrame) -> Optional[pd.Timestamp]:
    """First month with oil above zero, or None; unreadable cells skipped."""
    column = oil_volume_column(production_data)
    if column is None or production_data.empty:
        return None
    oil = parse_numbers(production_data[column])[0]
    months = parse_months(production_data["YearMonth"])[oil > 0].dropna()
    return months.min() if not months.empty else None


def _unnamed_rows(drilling_data: pd.DataFrame) -> List:
    """Drilling rows with no DEV_NAME (all of them without the column)."""
    dev = pick_column(drilling_data, ["DEV_NAME"])
    if dev is None:
        return drilling_data.index.tolist()
    names = drilling_data[dev]
    blank = names.isna() | names.astype(str).str.strip().eq("")
    return drilling_data.index[blank].tolist()


def _numbers(series: pd.Series) -> pd.Series:
    """Validated volumes or days as floats, by the validation's own rule."""
    return parse_numbers(series)[0]


def _dev_key(name) -> str:
    return str(name).strip().casefold()


def _dev_keys(names: pd.Series) -> pd.Series:
    return names.astype(str).str.strip().str.casefold()


def _development_types(types: Dict[str, str]) -> Dict[str, str]:
    """Development types by normalized name.

    Conflicting spellings and a type the calculator does not know fail here,
    in the check --validate-only shares (r6: "dry-tree" failed only in the
    run).
    """
    known = [kind.value for kind in DevelopmentType]
    by_key: Dict[str, str] = {}
    for name, kind in types.items():
        if kind not in known:
            raise ValueError(
                f"development {name} has type {kind!r}; expected " + " or ".join(known)
            )
        if by_key.setdefault(_dev_key(name), kind) != kind:
            raise ValueError(f"development {name} is configured with two types")
    return by_key


def _months(series: pd.Series, what: str) -> pd.Series:
    """Calendar month start of each date; a missing month is an error."""
    months = parse_months(series)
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
    # Compared as text: a CSV and a workbook give one API different types (r6).
    ids = well_ids(production_data.loc[producing, well])
    # A producing row without an identifier (a file without the column) is
    # an unknown well: the count is withheld, not taken without it (r7).
    if ids.isna().any() or ids.astype(str).str.strip().eq("").any():
        return None
    return int(ids.nunique())


def _drilling_day_maps(drilling_data: Optional[pd.DataFrame], key: Optional[str]):
    """D&C days as {well: {"drill_days": {month: days}, "comp_days": {...}}}.

    The rows of one development are used: every row when the key is None
    (no development requested), otherwise rows whose DEV_NAME has the key.
    The selection mode is the key, not the name: a development called
    All_Leases is filtered like any other (r5). A blank day leaves the total
    of its well and month unknown (not the sum of the known days), so the
    CAPEX it would set is not established.
    """
    if drilling_data is None or drilling_data.empty:
        return {}
    frame = drilling_data
    if key is not None:
        if _unnamed_rows(frame):
            raise ValueError("drilling rows without DEV_NAME cannot be assigned")
        frame = frame[_dev_keys(frame[pick_column(frame, ["DEV_NAME"])]) == key]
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
        keys = [well_ids(frame[well]).to_numpy(), months.to_numpy()]
        by_month = days.groupby(keys).agg(lambda d: d.sum(skipna=False))
        for (well_id, month_start), value in by_month.items():
            maps.setdefault(well_id, {}).setdefault(key, {})[month_start] = value
    return maps
