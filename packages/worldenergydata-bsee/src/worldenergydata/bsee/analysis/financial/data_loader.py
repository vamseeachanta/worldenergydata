"""
SME Data Loader for Financial Analysis
Imports and uses HierarchicalDataLoader from comprehensive reports
Implements SME V20 specific data loading logic
"""

import datetime
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from dateutil import parser as date_parser

from worldenergydata.common.data_resolver import get_module_data

from ...data.sources.bin.api_data import APIData
from ...data.sources.bin.block_data import BlockData
from ...data.sources.bin.lease_data import LeaseData

# Import from comprehensive reports module
from ...reports.comprehensive.data_loader_enhanced import HierarchicalDataLoader
from ...reports.comprehensive.hierarchical_aggregator import CostStructure, PriceDeck


def normalize_lease_number(val: Any) -> str:
    """
    Normalize lease number to standard format (G-prefix)

    Args:
        val: Lease number value

    Returns:
        Normalized lease number with G prefix
    """
    s = str(val).strip().upper()
    m = re.fullmatch(r"G?(\d+)", s)
    return "G" + m.group(1) if m else s


def std_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Standardize column names by stripping whitespace

    Args:
        df: DataFrame to standardize

    Returns:
        DataFrame with standardized column names
    """
    if df is None or df.empty:
        return df
    out = df.copy()
    out.columns = [str(c).strip() for c in out.columns]
    return out


def pick_column(
    df: pd.DataFrame, keys: List[str], required: bool = False
) -> Optional[str]:
    """
    Find first matching column from list of candidates (case-insensitive)

    Args:
        df: DataFrame to search
        keys: List of candidate column names
        required: Raise error if not found

    Returns:
        First matching column name or None
    """
    colsU = [c.upper() for c in df.columns]
    for k in keys:
        if k.upper() in colsU:
            return df.columns[colsU.index(k.upper())]
    if required:
        raise KeyError(
            f"Missing required column; tried {keys}; have {list(df.columns)}"
        )
    return None


def well_column(df: pd.DataFrame) -> Optional[str]:
    """Prefer a bore identifier to a display name shared by several wells.

    WELL_ID is the one name the drilling loader gives each sheet's own
    identifier column, so sheets that identify wells differently combine.
    """
    column = pick_column(df, ["WELL_ID", "API_WELL_NUMBER", "API", "WELL_NAME", "WELL"])
    if column:
        blank = df[column].isna() | df[column].astype(str).str.strip().eq("")
        if blank.any():
            raise ValueError(f"missing {column} at rows {df.index[blank].tolist()}")
    return column


def well_ids(series: pd.Series) -> pd.Series:
    """Well identifiers as text, whatever type the file gave them.

    A CSV gives 608124003300 as text and a workbook as a number, so one well
    counted as two (r6). Integral numbers become their digits and text is
    trimmed; text keeps its leading zeros, which a number cannot hold.
    """

    def one(value):
        if isinstance(value, (bool, np.bool_)):
            return value
        if isinstance(value, (int, np.integer)):
            return str(int(value))
        if isinstance(value, (float, np.floating)):
            return (
                str(int(value)) if np.isfinite(value) and value == int(value) else value
            )
        return value.strip() if isinstance(value, str) else value

    return series.map(one)


# Two defaults that differ in year and month: a string that leaves either
# out parses to two different months (r6: "12:00" took today's date).
_DEFAULT_DATES = (datetime.datetime(2000, 1, 1), datetime.datetime(2001, 2, 1))


def _names_year_and_month(text: str) -> bool:
    try:
        first, second = (date_parser.parse(text, default=d) for d in _DEFAULT_DATES)
    except (ValueError, OverflowError):
        return False
    return (first.year, first.month) == (second.year, second.month)


def _month_start(value: Any) -> pd.Timestamp:
    """Calendar month start of one month cell, or NaT when it is not one.

    A date (an Excel date, a parsed datetime or a date string such as
    2024-01-01 or 2024-01) gives its month. A number or a digit string must be
    BSEE's six-character YYYYMM with a month 01-12: pandas would otherwise
    read 202401 as 1970-01-01 plus 202,401 ns (r4 review). Booleans, other
    numbers and other digit strings are not months. A date string must
    name its year and month: a clock time alone is not a month.
    """
    if isinstance(value, (bool, np.bool_)):
        return pd.NaT
    if isinstance(value, (datetime.date, np.datetime64)):
        stamp = pd.Timestamp(value)
        return pd.NaT if pd.isna(stamp) else stamp.to_period("M").to_timestamp()
    if isinstance(value, (int, np.integer)):
        text = str(int(value))
    elif isinstance(value, (float, np.floating)):
        if not np.isfinite(value) or value != int(value):
            return pd.NaT
        text = str(int(value))
    elif isinstance(value, str):
        text = value.strip()
    else:
        return pd.NaT
    digits = re.fullmatch(r"\d+", text) is not None
    if not digits and not isinstance(value, str):  # a negative number
        return pd.NaT
    try:
        if digits:
            month = int(text[4:]) if len(text) == 6 else 0
            if not 1 <= month <= 12:
                return pd.NaT
            stamp = pd.Timestamp(int(text[:4]), month, 1)
        elif _names_year_and_month(text):
            stamp = pd.Timestamp(text)
        else:
            return pd.NaT
    except (TypeError, ValueError, OverflowError):  # also out-of-range years
        return pd.NaT
    return pd.NaT if pd.isna(stamp) else stamp.to_period("M").to_timestamp()


def parse_months(series: pd.Series) -> pd.Series:
    """Month start of every cell (NaT when missing or not a month).

    The one month rule for the period filter, validation and aggregation.
    """
    if pd.api.types.is_datetime64_any_dtype(series):
        return series.dt.to_period("M").dt.to_timestamp()
    cache: Dict[Any, pd.Timestamp] = {}

    def month(value):
        try:
            return cache[value]
        except KeyError:
            cache[value] = _month_start(value)
            return cache[value]
        except TypeError:  # an unhashable cell
            return _month_start(value)

    return pd.to_datetime(series.map(month).astype(object))


def validate_required_columns(df: pd.DataFrame, required_cols: List[str]) -> None:
    """
    Validate that required columns exist in dataframe

    Args:
        df: DataFrame to validate
        required_cols: List of required column names

    Raises:
        ValueError: If required columns are missing
    """
    if df.empty:
        raise ValueError("DataFrame is empty")

    missing = [col for col in required_cols if col not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")


def validate_date_columns(df: pd.DataFrame, date_cols: List[str]) -> pd.DataFrame:
    """
    Validate and convert date columns to datetime

    Args:
        df: DataFrame with date columns
        date_cols: List of column names to convert

    Returns:
        DataFrame with converted date columns
    """
    result = df.copy()
    for col in date_cols:
        if col in result.columns:
            result[col] = pd.to_datetime(result[col], errors="coerce")
    return result


PRODUCTION_FILE_PATTERNS = ("*production*.csv", "*production*.xlsx")

# Production well identifiers, in order of preference within one file.
WELL_ID_COLUMNS = ["API_WELL_NUMBER", "API", "API12", "WELL_NAME", "WELL"]


def refuse_repeated_headers(df: pd.DataFrame, where: str) -> None:
    """Refuse a table with two columns of one name.

    pandas renames the second OIL_BBL to OIL_BBL.1, which no check read, so
    a negative there passed (r7). A header repeated after trimming is
    refused too.
    """
    names = [str(c).strip() for c in df.columns]
    repeated = set()
    for name in names:
        match = re.fullmatch(r"(.+)\.\d+", name)
        if names.count(name) > 1:
            repeated.add(name)
        elif match and match.group(1) in names:
            repeated.add(match.group(1))
    if repeated:
        raise ValueError(
            f"{where} has more than one {' and '.join(sorted(repeated))} column"
        )


def production_files(path: Path) -> List[Path]:
    """The production files read from a file or directory (none: an error)."""
    if path.is_file():
        files = [path]
    else:
        files = sorted(
            {f for pattern in PRODUCTION_FILE_PATTERNS for f in path.glob(pattern)}
        )
    if not files:
        raise FileNotFoundError(
            f"no production file in {path} (expected "
            + " or ".join(PRODUCTION_FILE_PATTERNS)
            + ")"
        )
    return files


def read_production_tables(path: Path) -> pd.DataFrame:
    """Read production tables from a file or from the files in a directory.

    No type is inferred: a CSV is read as text and a workbook as the cells
    it holds (a number, a date, a Boolean or text). Inference per file let a
    TRUE in one file become 1 when the files were concatenated (r5), and
    keep_default_na=False keeps "n/a" as text, so validation sees every cell
    as written. A month column named PRODUCTION_DATE is renamed YearMonth.
    Each file's own well identifier (the first of WELL_ID_COLUMNS it has) is
    copied to WELL_ID before the files are combined, so files that name it
    differently are compared (r7: API12 beside API lost a well); a file
    without one leaves WELL_ID blank. A repeated header is refused.
    """
    frames = []
    for file in production_files(path):
        if file.suffix.lower() == ".csv":
            frame = pd.read_csv(file, dtype=str, keep_default_na=False)
        else:
            frame = pd.read_excel(file, dtype=object, keep_default_na=False)
        refuse_repeated_headers(frame, f"production file {file.name}")
        frame = std_columns(frame)
        well = pick_column(frame, WELL_ID_COLUMNS)
        if well is not None and "WELL_ID" not in frame.columns:
            frame["WELL_ID"] = well_ids(frame[well])
        if "YearMonth" not in frame.columns and "PRODUCTION_DATE" in frame.columns:
            frame = frame.rename(columns={"PRODUCTION_DATE": "YearMonth"})
        frames.append(frame)
    production = pd.concat(frames, ignore_index=True)
    if "LEASE_NUM" in production.columns:
        production["LEASE_NUM"] = production["LEASE_NUM"].map(normalize_lease_number)
    return production


# Drilling headers by their upper-case, underscored spelling (r6: a sheet
# headed Drill_Days was taken to have no day columns and was skipped).
DRILLING_HEADERS = {
    "DRILL_DAYS": "DRILL_DAYS",
    "DRILLING_DAYS": "DRILL_DAYS",
    "COMP_DAYS": "COMP_DAYS",
    "COMPLETION_DAYS": "COMP_DAYS",
    "DEV_NAME": "DEV_NAME",
    "LEASE_NUM": "LEASE_NUM",
    "LEASE_NAME": "LEASE_NAME",
    "WELL_SPUD_DATE": "WELL_SPUD_DATE",
    "TOTAL_DEPTH_DATE": "TOTAL_DEPTH_DATE",
    "TOTAL_DEPTH": "TOTAL_DEPTH_DATE",
    "TD_DATE": "TOTAL_DEPTH_DATE",
}


def _standard_drilling_headers(df: pd.DataFrame, sheet: str) -> pd.DataFrame:
    """Drilling headers in their standard spelling, whatever their case.

    Two columns of one sheet that mean the same thing are refused rather
    than one of them being dropped.
    """
    rename = {}
    for column in df.columns:
        standard = DRILLING_HEADERS.get(re.sub(r"\s+", "_", column.upper()))
        if standard:
            rename[column] = standard
    doubled = sorted({s for s in rename.values() if list(rename.values()).count(s) > 1})
    if doubled:
        raise ValueError(
            f"drilling workbook sheet {sheet!r} has more than one "
            f"{' and '.join(doubled)} column"
        )
    return df.rename(columns=rename)


class SMEDataLoader:
    """
    SME-specific data loader that uses HierarchicalDataLoader from comprehensive reports
    Implements V20 data processing logic while reusing existing infrastructure
    """

    def __init__(self, data_path: Optional[Path] = None):
        """
        Initialize SME data loader

        Args:
            data_path: Path to BSEE data directory
        """
        self.data_path = data_path or get_module_data("bsee")

        # Initialize HierarchicalDataLoader from comprehensive reports
        self.hierarchical_loader = HierarchicalDataLoader(data_path=self.data_path)

        # Initialize individual data fetchers (reusing from comprehensive)
        self.block_data_fetcher = BlockData()
        self.lease_data_fetcher = LeaseData()
        self.api_data_fetcher = APIData()

        # Cache for processed data
        self._cache = {}

    def load_leases_data(self, excel_path: Optional[str] = None) -> pd.DataFrame:
        """
        Load lease data from Excel or binary files

        Args:
            excel_path: Optional path to Excel file

        Returns:
            DataFrame with lease information
        """
        if excel_path and Path(excel_path).exists():
            # Load from Excel if provided
            df = pd.read_excel(excel_path)
        else:
            # Use hierarchical loader to get lease data
            df = self.lease_data_fetcher.get_lease_data()

        df = std_columns(df)

        # Normalize lease numbers
        if "LEASE_NUM" in df.columns:
            df["LEASE_NUM"] = df["LEASE_NUM"].map(normalize_lease_number)

        return df

    def load_production_data(self, dev_name: Optional[str] = None) -> pd.DataFrame:
        """
        Load production data for a development

        Reads every ``*production*.csv`` and ``*production*.xlsx`` file in the
        configured input directory (or the one file it names), one row per
        well and month with YearMonth and OIL_BBL or MON_O_PROD_VOL.

        Args:
            dev_name: Development name to filter

        Returns:
            DataFrame with production data
        """
        # APIData has no production reader (issue #1873); read the tables in
        # the configured input instead.
        prod_data = read_production_tables(Path(self.data_path))

        if dev_name:
            # Filter by development if specified
            prod_data = self.filter_by_development(prod_data, dev_name)

        return prod_data

    def load_drilling_completion_data(
        self, excel_path: str
    ) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """
        Load drilling and completion data from Excel
        Returns both monthly and totals dataframes

        Args:
            excel_path: Path to D&C Excel file

        Returns:
            Tuple of (monthly_df, totals_df)
        """
        xls = pd.ExcelFile(excel_path)
        monthly_frames = []
        totals_frames = []

        for sheet in xls.sheet_names:
            # Cells as written: text such as "n/a" stays text and TRUE stays
            # a Boolean (dtype=object), so validation refuses both instead of
            # reading a blank or one day.
            df = xls.parse(sheet, dtype=object, keep_default_na=False)
            refuse_repeated_headers(df, f"drilling workbook sheet {sheet!r}")
            df = std_columns(df)
            if df.empty:
                continue

            df = _standard_drilling_headers(df, sheet)

            # Each sheet's own identifier column (API, WELL, ...) becomes
            # WELL_ID, so sheets that identify wells differently combine (r6).
            well_col = well_column(df)
            if well_col:
                df = df.rename(columns={well_col: "WELL_ID"})
                df["WELL_ID"] = well_ids(df["WELL_ID"])
                well_col = "WELL_ID"
            month_col = pick_column(df, ["YEARMONTH", "MONTH", "DATE"])

            # Process monthly data. A sheet with day counts must have a well,
            # a month and both day columns: a sheet that was skipped for
            # lacking one dropped its known days from CAPEX (r4 review).
            # Sheets without day counts are not D&C data and are ignored.
            day_columns = [c for c in ("DRILL_DAYS", "COMP_DAYS") if c in df.columns]
            if day_columns:
                lacking = [
                    what
                    for what, present in (
                        ("well column", well_col),
                        ("month column", month_col),
                        ("DRILL_DAYS", "DRILL_DAYS" in df.columns),
                        ("COMP_DAYS", "COMP_DAYS" in df.columns),
                    )
                    if not present
                ]
                if lacking:
                    raise ValueError(
                        f"drilling workbook sheet {sheet!r} has "
                        f"{' and '.join(day_columns)} but no {' or '.join(lacking)}: "
                        "its CAPEX cannot be established"
                    )
                df = df.rename(columns={month_col: "YearMonth"})
                df["YearMonth"] = parse_months(df["YearMonth"])

                keep_cols = [
                    c
                    for c in [
                        "YearMonth",
                        well_col,
                        "DRILL_DAYS",
                        "COMP_DAYS",
                        "LEASE_NUM",
                        "LEASE_NAME",
                        "DEV_NAME",
                        "WELL_SPUD_DATE",
                        "TOTAL_DEPTH_DATE",
                    ]
                    if c in df.columns
                ]
                monthly_frames.append(df[keep_cols].copy())

            # Process totals data
            if (
                well_col
                and "WELL_SPUD_DATE" in df.columns
                and "TOTAL_DEPTH_DATE" in df.columns
                and "DRILL_DAYS" in df.columns
            ):

                keep_cols = [
                    c
                    for c in [
                        well_col,
                        "WELL_SPUD_DATE",
                        "TOTAL_DEPTH_DATE",
                        "DRILL_DAYS",
                        "COMP_DAYS",
                        "LEASE_NUM",
                        "LEASE_NAME",
                        "DEV_NAME",
                    ]
                    if c in df.columns
                ]
                totals_frames.append(df[keep_cols].copy())

        monthly = (
            pd.concat(monthly_frames, ignore_index=True)
            if monthly_frames
            else pd.DataFrame()
        )
        totals = (
            pd.concat(totals_frames, ignore_index=True)
            if totals_frames
            else pd.DataFrame()
        )

        # Normalize lease numbers
        for df in (monthly, totals):
            if not df.empty and "LEASE_NUM" in df.columns:
                df["LEASE_NUM"] = df["LEASE_NUM"].map(normalize_lease_number)

        return monthly, totals

    def filter_by_development(
        self, df: pd.DataFrame, dev_name: str, leases_df: Optional[pd.DataFrame] = None
    ) -> pd.DataFrame:
        """
        Filter dataframe by development name

        Args:
            df: DataFrame to filter
            dev_name: Development name
            leases_df: Optional lease DataFrame for joining

        Returns:
            Filtered DataFrame
        """
        if df is None or df.empty:
            return df

        result = df.copy()
        result.columns = [c.upper() for c in result.columns]

        # If DEV_NAME not in columns, try to join with leases
        if "DEV_NAME" not in result.columns and leases_df is not None:
            leases = leases_df.copy()
            leases.columns = [c.upper() for c in leases.columns]

            # A lease listed twice for the same development would repeat each
            # row it joins to; keep one (lease, development) pair.
            if "LEASE_NUM" in result.columns and "LEASE_NUM" in leases.columns:
                result = result.merge(
                    leases[["LEASE_NUM", "DEV_NAME"]].drop_duplicates(),
                    on="LEASE_NUM",
                    how="left",
                )
            elif "LEASE_NAME" in result.columns and "LEASE_NAME" in leases.columns:
                result = result.merge(
                    leases[["LEASE_NAME", "DEV_NAME"]].drop_duplicates(),
                    on="LEASE_NAME",
                    how="left",
                )

        # Filter by development name
        if "DEV_NAME" in result.columns:
            result = result[
                result["DEV_NAME"].astype(str).str.strip().str.upper()
                == str(dev_name).strip().upper()
            ]

        return result

    def _matrix_to_timeseries(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Convert matrix-style production data to timeseries format

        Args:
            df: Matrix-style DataFrame with well columns and month rows

        Returns:
            Timeseries DataFrame with YearMonth and well production
        """
        df = df.copy()
        df.columns = [str(c).strip() for c in df.columns]

        # Identify ID columns and month columns
        id_cols = [
            c for c in df.columns if c.upper() in ("WELL_NAME", "API_WELL_NUMBER")
        ]
        month_cols = [c for c in df.columns if re.fullmatch(r"\d{4}-\d{2}", str(c))]

        if not id_cols:
            raise ValueError("Cannot identify well name column in matrix-style sheet")

        # Preserve both the display name and the API through the reshape.
        long = df.melt(
            id_vars=id_cols,
            value_vars=month_cols,
            var_name="YearMonth",
            value_name="BBLS_PER_DAY",
        ).rename(columns={c: c.upper() for c in id_cols})
        long["BBLS_PER_DAY"] = pd.to_numeric(long["BBLS_PER_DAY"], errors="coerce")
        missing = long["BBLS_PER_DAY"].isna()
        if missing.any():
            identifiers = [c.upper() for c in id_cols] + ["YearMonth"]
            rows = long.loc[missing, identifiers].to_dict("records")
            raise ValueError(
                f"missing or invalid daily rate at {rows}: oil not established"
            )
        long["YearMonth"] = pd.to_datetime(long["YearMonth"], format="%Y-%m")

        # Calculate monthly production from daily rate
        days_in_month = long["YearMonth"].dt.days_in_month
        long["OIL_BBL"] = (long["BBLS_PER_DAY"] * days_in_month).astype(float)

        if "WELL_NAME" not in long:
            long["WELL_NAME"] = long["API_WELL_NUMBER"]
        return long.drop(columns="BBLS_PER_DAY")

    def build_development_day_maps(
        self,
        dev_name: str,
        leases_df: pd.DataFrame,
        production_df: pd.DataFrame,
        dc_totals: pd.DataFrame,
    ) -> Tuple[Dict, Dict, set]:
        """
        Build drilling and completion day maps for a development

        Args:
            dev_name: Development name
            leases_df: Lease data
            production_df: Production data
            dc_totals: D&C totals data

        Returns:
            Tuple of (drill_map, comp_map, all_wells)
        """
        # Filter D&C data for development
        dc_dev = self.filter_by_development(dc_totals, dev_name, leases_df)

        drill_map = {}
        comp_map = {}
        all_wells = set()

        if not dc_dev.empty:
            well_col = well_column(dc_dev)

            if well_col:
                for _, row in dc_dev.iterrows():
                    well = str(row[well_col]).strip()
                    if well:
                        all_wells.add(well)

                        # Add to drill map if has drill days
                        if (
                            "DRILL_DAYS" in row
                            and pd.notna(row["DRILL_DAYS"])
                            and row["DRILL_DAYS"] > 0
                        ):
                            spud_date = pd.to_datetime(
                                row.get("WELL_SPUD_DATE"), errors="coerce"
                            )
                            if pd.notna(spud_date):
                                month_key = spud_date.strftime("%Y-%m")
                                if month_key not in drill_map:
                                    drill_map[month_key] = {}
                                drill_map[month_key][well] = float(row["DRILL_DAYS"])

                        # Add to comp map if has comp days
                        if (
                            "COMP_DAYS" in row
                            and pd.notna(row["COMP_DAYS"])
                            and row["COMP_DAYS"] > 0
                        ):
                            td_date = pd.to_datetime(
                                row.get("TOTAL_DEPTH_DATE"), errors="coerce"
                            )
                            if pd.notna(td_date):
                                month_key = td_date.strftime("%Y-%m")
                                if month_key not in comp_map:
                                    comp_map[month_key] = {}
                                comp_map[month_key][well] = float(row["COMP_DAYS"])

        return drill_map, comp_map, all_wells

    def load_wti_price_deck(
        self, excel_path: Optional[str] = None, flat_price: float = 80.0
    ) -> PriceDeck:
        """
        Load WTI price deck using comprehensive report's PriceDeck class

        Args:
            excel_path: Optional path to WTI price Excel
            flat_price: Flat price if no Excel provided

        Returns:
            PriceDeck instance
        """
        if excel_path and Path(excel_path).exists():
            # Load monthly WTI prices
            df = pd.read_excel(excel_path)
            df = std_columns(df)

            # Find date and price columns
            date_col = pick_column(df, ["Date", "Month", "YearMonth", "Period"])
            price_col = pick_column(df, ["WTI", "Price", "Oil Price", "$/bbl"])

            if date_col and price_col:
                df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
                prices = dict(zip(df[date_col], df[price_col]))
            else:
                prices = {}
        else:
            prices = {}

        # Create PriceDeck instance from comprehensive reports
        return PriceDeck(oil_price=flat_price, wti_monthly=prices)

    def load_cost_structure(self, assumptions: Dict[str, Any]) -> CostStructure:
        """
        Load cost structure using comprehensive report's CostStructure class

        Args:
            assumptions: Dictionary of cost assumptions

        Returns:
            CostStructure instance
        """
        # Map SME assumptions to CostStructure parameters
        return CostStructure(
            drill_cost_per_day=assumptions.get("Drilling_Cost_Per_Day_USD", 100000),
            comp_cost_per_day=assumptions.get("Completion_Cost_Per_Day_USD", 75000),
            opex_per_bbl=assumptions.get("OPEX_Per_Barrel", 25.0),
            tax_rate=assumptions.get("Tax_Rate", 0.35),
        )

    def get_cached_data(self, key: str, loader_func: callable) -> Any:
        """
        Get data from cache or load if not cached

        Args:
            key: Cache key
            loader_func: Function to load data if not cached

        Returns:
            Cached or loaded data
        """
        if key not in self._cache:
            self._cache[key] = loader_func()
        return self._cache[key]

    def load_block_data(self, block_name: str) -> pd.DataFrame:
        """
        Load block data using hierarchical loader

        Args:
            block_name: Block name to load

        Returns:
            Block data DataFrame
        """
        return self.hierarchical_loader.load_block(block_name)

    def load_field_data(self, field_name: str) -> pd.DataFrame:
        """
        Load field data using hierarchical loader

        Args:
            field_name: Field name to load

        Returns:
            Field data DataFrame
        """
        return self.hierarchical_loader.load_field(field_name)

    def _load_from_source(self, source_func: callable) -> Any:
        """
        Helper to load from source function

        Args:
            source_func: Function that loads data

        Returns:
            Loaded data
        """
        return source_func()
