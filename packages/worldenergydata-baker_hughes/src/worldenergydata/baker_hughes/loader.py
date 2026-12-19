# ABOUTME: Excel parser for Baker Hughes rig count data (WRK-1190).
# ABOUTME: Handles pivot table (detailed metadata) and summary (state counts) formats.

"""Baker Hughes rig count Excel loaders.

Two formats:
  - Pivot table: per-rig-record with full metadata (basin, county, trajectory, depth)
  - Summary: wide-format state x date counts, melted to long format
"""

import logging
import math
import re
from datetime import date, datetime
from decimal import Decimal, DecimalException, InvalidOperation
from fractions import Fraction
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# Column mapping: Baker Hughes Excel → standardized output
_PIVOT_COLUMN_MAP = {
    "PublishDate": "date",
    "Country": "country",
    "StateProvince": "state",
    "County": "county",
    "BasinName": "basin",
    "DrillFor": "drill_for",
    "Location": "location",
    "Trajectory": "trajectory",
    "WellType": "well_type",
    "WellDepth": "well_depth_ft",
    "WaterDepth": "water_depth_ft",
    "RigCount": "rig_count",
}

_PIVOT_OPTIONAL_COLUMNS = (
    "Country",
    "StateProvince",
    "County",
    "BasinName",
    "DrillFor",
    "Location",
    "Trajectory",
    "WellType",
)


def _pivot_schema(df: pd.DataFrame) -> dict:
    """Detect drift without silently inventing optional metadata."""
    missing = sorted({"PublishDate", "RigCount"} - set(df.columns))
    if missing:
        raise ValueError(f"pivot schema: missing required columns {missing}")
    allowed = set(_PIVOT_COLUMN_MAP) | {
        field + suffix
        for field in ("WellDepth", "WaterDepth")
        for suffix in ("_ft", "_m")
    }
    extra = [str(column) for column in df.columns if column not in allowed]
    if extra:
        raise ValueError(f"pivot schema: unexpected columns {extra}")
    missing = sorted(set(_PIVOT_OPTIONAL_COLUMNS) - set(df.columns))
    return {
        "status": "incomplete" if missing else "complete",
        "missing_columns": missing,
        "extra_columns": [],
    }


def _calendar_date(value: object) -> pd.Timestamp:
    """Read one declared calendar date; never infer a format (issue #1863).

    Accepts YYYY-MM-DD, month-first M/D/YYYY, and date or naive midnight
    datetime cells. Numbers, times, timezones and other text are rejected.
    """
    if isinstance(value, (date, datetime)):
        parsed = pd.Timestamp(value)
    elif isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        parsed = pd.Timestamp(datetime.strptime(value, "%Y-%m-%d"))
    elif isinstance(value, str) and re.fullmatch(
        r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", value
    ):
        parsed = pd.Timestamp(datetime.strptime(value, "%m/%d/%Y"))
    else:
        raise ValueError("not a supported calendar date")
    if pd.isna(parsed) or parsed.tzinfo is not None or parsed != parsed.normalize():
        raise ValueError("not a timezone-free calendar date")
    return parsed.as_unit("ns")  # out-of-range dates raise a ValueError subclass


def _is_missing(value: object) -> bool:
    """Scalar null or blank text; containers are values, not missing."""
    if isinstance(value, str):
        return not value.strip()
    return bool(pd.api.types.is_scalar(value) and pd.isna(value))


def _validated_dates(values: pd.Series, field: str) -> pd.Series:
    """Parse each cell alone, so row order cannot change its meaning."""
    dates = []
    for row, value in values.items():
        if _is_missing(value):
            dates.append(pd.NaT)
            continue
        try:
            dates.append(_calendar_date(value))
        except (ValueError, TypeError, OverflowError):
            raise ValueError(
                f"{field} row {row}: expected YYYY-MM-DD, month-first M/D/YYYY or a "
                f"midnight date cell without timezone, got {value!r}; rejected"
            ) from None
    return pd.Series(
        dates, index=values.index, name=values.name, dtype="datetime64[ns]"
    )


def _validate_dimension_types(values: pd.Series, field: str) -> None:
    """Dimensions are text labels; codes are not converted to labels."""
    for row, value in values.items():
        if not isinstance(value, str) and not _is_missing(value):
            raise ValueError(
                f"{field} row {row}: expected a text label, got "
                f"{type(value).__name__}; rejected"
            )


def _summary_schema(df: pd.DataFrame) -> tuple[str, dict]:
    """Select one named identifier and unique, unambiguous calendar dates."""
    identifiers = [column for column in df.columns if column in {"State", "state"}]
    if len(identifiers) != 1:
        raise ValueError("summary schema: exactly one State/state column is required")
    state_column = identifiers[0]
    dates = {}
    for column in df.columns:
        if column == state_column:
            continue
        try:
            parsed = _calendar_date(column)
        except (ValueError, TypeError, OverflowError):
            raise ValueError(
                f"summary schema: unexpected/non-date column {column!r}"
            ) from None
        if parsed in dates.values():
            raise ValueError("summary schema: duplicate calendar date headers")
        dates[column] = parsed
    if not dates:
        raise ValueError("summary schema: at least one date column is required")
    return state_column, dates


# Issue #1334: accept decimal/scientific notation with no locale/grouping
# inference. Decimal alone would silently accept underscore grouping.
_NUMERIC_TOKEN = re.compile(
    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
)


def _decimal_number(value: object) -> Decimal:
    text = str(value).strip()
    if isinstance(value, bool) or not _NUMERIC_TOKEN.fullmatch(text):
        raise InvalidOperation
    return Decimal(text)


# Software representation budgets (#1859), not physical rig-count limits.
_MAX_COUNT_TOKEN_CHARS = 4096
_MAX_COUNT_INTEGER_DIGITS = 4096


def _validated_counts(values: pd.Series) -> pd.Series:
    """Reject rather than repair counts (issue #1334, F1/F2/F11/F12).

    The count domain is the nonnegative integers; zero is a true count,
    never an imputed missing value. Decimal avoids a float round trip.
    Count-only budgets bound token parsing and expanded integer allocation.
    """
    counts = []
    for row, value in values.items():
        try:
            if len(str(value).strip()) > _MAX_COUNT_TOKEN_CHARS:
                raise ValueError
        except ValueError:
            raise ValueError(
                f"rig_count row {row}: count token resource budget exceeded; rejected"
            ) from None
        try:
            number = _decimal_number(value)
        except InvalidOperation:
            number = Decimal("NaN")
        if isinstance(value, bool) or not number.is_finite() or number < 0:
            raise ValueError(
                f"rig_count row {row}: expected a nonnegative integer; rejected"
            )
        if not number.is_zero() and number.adjusted() + 1 > _MAX_COUNT_INTEGER_DIGITS:
            raise ValueError(
                f"rig_count row {row}: expanded integer resource budget exceeded; rejected"
            )
        if number != number.to_integral_value():
            raise ValueError(
                f"rig_count row {row}: expected a nonnegative integer; rejected"
            )
        counts.append(int(number))
    # Preserve exact Python integers beyond pandas' unsigned 64-bit storage;
    # ordinary counts retain the existing numeric dtype inference.
    dtype = object if any(count >= 2**64 for count in counts) else None
    return pd.Series(counts, index=values.index, name=values.name, dtype=dtype)


# NIST SP 811 (2008), Appendix B.6: international foot, defined by the
# 1959 agreement. https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication811e2008.pdf
_METRES_PER_FOOT = Decimal("0.3048")


def _depth_in_feet(number: Decimal, unit: str) -> float:
    """Round the exact unit ratio once, without caller Decimal arithmetic."""
    if unit == "ft" or number.is_zero():
        return float(number)
    # Numerical Computation Guide (November 2005), sections 2.1.1 (rounding)
    # and 2.2.3, Tables 2-4/2-5 (double format):
    # https://docs.oracle.com/cd/E19422-01/819-3693/ncg_math.html
    # Least subnormal: 2**-1074 ft; nearest/even zero midpoint: 2**-1075 ft.
    # 10**-325 < 0.3048 * 2**-1075 < 10**-324, so metre inputs with
    # adjusted() < -325 round to zero. The midpoint tie also rounds to zero.
    # Greatest finite: (2 - 2**-52) * 2**1023 ft. Even the outer overflow
    # bound gives 0.3048 * 2**1024 < 10**308 m, so adjusted() > 308 cannot
    # round to finite feet. Decade 308 is deliberately retained loosely.
    # Check before constructing ratios for compact, enormous-exponent inputs;
    # the existing float checks handle overflow/underflow in boundary decades.
    if not -325 <= number.adjusted() <= 308:
        raise ValueError
    return float(Fraction(number) / Fraction(_METRES_PER_FOOT))


def _validated_depths(df: pd.DataFrame, depth_unit: str | None) -> dict[str, str]:
    """Validate source units and values before assigning feet-labelled columns.

    Empty cells are absent depths; all other cells must be numeric, finite
    and nonnegative (issue #1334, F3--F6 input contract). Unit suffixes are
    declarations, not an inference from numeric magnitude.
    """
    if depth_unit is not None and depth_unit not in {"ft", "m"}:
        raise ValueError("depth_unit must be 'ft' or 'm'")
    units = {}
    for source in ("WellDepth", "WaterDepth"):
        columns = [c for c in (source, source + "_ft", source + "_m") if c in df]
        if len(columns) != 1:
            raise ValueError(f"{source}: exactly one source column is required")
        column = columns[0]
        tagged_unit = column.removeprefix(source + "_") if column != source else None
        if tagged_unit and depth_unit and tagged_unit != depth_unit:
            raise ValueError(f"{source}: source/declaration unit mismatch")
        unit = tagged_unit or depth_unit
        if unit is None:
            raise ValueError(f"depth_unit is required for ambiguous {source} header")
        output = _PIVOT_COLUMN_MAP[source]
        values = []
        for row, value in df[column].items():
            if value is None or (isinstance(value, str) and not value.strip()):
                values.append(float("nan"))
                continue
            try:
                number = _decimal_number(value)
                if not number.is_finite() or number < 0 or isinstance(value, bool):
                    raise ValueError
                # Output remains international feet; convert before labelling.
                converted = _depth_in_feet(number, unit)
                # A nonzero input must not silently underflow to zero.
                if not math.isfinite(converted) or (number != 0 and converted == 0):
                    raise ValueError
            except (DecimalException, ValueError, OverflowError):
                raise ValueError(
                    f"{output} row {row}: expected finite nonnegative depth; rejected"
                ) from None
            values.append(converted)
        df[output] = pd.Series(values, index=df.index, dtype=float)
        df.drop(columns=[column], inplace=True)
        units[output] = unit
    return units


def load_pivot_table(
    path: str | Path,
    *,
    country: str | None = None,
    basin: str | None = None,
    sheet_name: str = "Pivot Table",
    depth_unit: str | None = None,
) -> pd.DataFrame:
    """Load Baker Hughes NA pivot table Excel into a standardized DataFrame.

    Args:
        path: Path to the pivot table Excel file.
        country: Filter to a specific country (e.g. 'UNITED STATES').
        basin: Filter to a specific basin (e.g. 'PERMIAN').
        sheet_name: Excel sheet name to read.
        depth_unit: Source depth unit, 'ft' (international feet) or 'm'.
            Required for WellDepth/WaterDepth without a unit suffix. Headers
            WellDepth_ft/WellDepth_m and WaterDepth_ft/WaterDepth_m declare
            units per field; a conflicting explicit declaration is rejected.

    Returns:
        DataFrame with standardized columns: date, country, state, county,
        basin, drill_for, location, trajectory, well_type, well_depth_ft,
        water_depth_ft, rig_count. Depth outputs are international feet after
        conversion. DataFrame attrs['numeric_validation'] records the source
        and output units and count policy. Invalid counts/depths raise
        ValueError with field and row; empty depth cells remain NaN. Values
        outside finite/nonzero float representation are rejected.
        Dates are YYYY-MM-DD, month-first M/D/YYYY or midnight date cells
        without timezone; blank cells become NaT and anything else raises
        ValueError with its row. Dimension cells are text or blank.
        Missing optional metadata is listed in attrs['schema_validation'];
        unknown columns, missing required fields and unmatched exact filters
        raise ValueError. No spelling, case or whitespace normalization is used.
    """
    df = pd.read_excel(path, sheet_name=sheet_name, keep_default_na=False, dtype=object)
    schema = _pivot_schema(df)
    source_units = _validated_depths(df, depth_unit)
    df = df.rename(columns=_PIVOT_COLUMN_MAP)

    df["date"] = _validated_dates(df["date"], "date")
    for source in _PIVOT_OPTIONAL_COLUMNS:
        field = _PIVOT_COLUMN_MAP[source]
        if field in df:
            _validate_dimension_types(df[field], field)
    df["rig_count"] = _validated_counts(df["rig_count"])
    df.attrs["numeric_validation"] = {
        "rig_count": "nonnegative_integer_reject",
        "source_depth_units": source_units,
        "output_depth_unit": "ft",
        "depth_policy": "empty_cell_missing_otherwise_finite_nonnegative_reject",
    }
    df.attrs["schema_validation"] = schema

    for field, value in (("country", country), ("basin", basin)):
        if value is not None:
            if field not in df.columns:
                raise ValueError(f"{field} filter: missing dimension column")
            df = df[df[field] == value].copy()
            if df.empty:
                raise ValueError(f"{field} filter: matched no records")

    logger.info("Loaded pivot table: %d records from %s", len(df), path)
    return df.reset_index(drop=True)


def load_summary(
    path: str | Path,
    *,
    sheet_name: str = "Rigs by State",
) -> pd.DataFrame:
    """Load Baker Hughes summary (rigs by state) Excel into long format.

    The summary Excel has states as rows and dates as columns. This function
    melts the wide format into long format with columns: state, date, rig_count.

    Args:
        path: Path to the summary Excel file.
        sheet_name: Excel sheet name to read.

    Returns:
        DataFrame with columns: state, date, rig_count. Counts must be
        nonnegative integers; invalid/missing/fractional inputs raise ValueError
        with field and melted row index. No locale separators are inferred.
        DataFrame attrs['numeric_validation'] records the rejection policy.
        Exactly one State/state column may appear in any position. All other
        headers must be unique ISO YYYY-MM-DD or month-first M/D/YYYY strings,
        or naive midnight Excel
        dates. Missing/extra/ambiguous headers raise ValueError; accepted schema
        metadata is recorded in attrs['schema_validation'].
        A state is a supplied label, not a unique key: repeated, blank and
        total-like labels are kept in source order and are not detected, so
        totals over the result can count a rig twice.
    """
    df = pd.read_excel(path, sheet_name=sheet_name, keep_default_na=False, dtype=object)

    state_col, dates = _summary_schema(df)
    _validate_dimension_types(df[state_col], "state")
    df = df.rename(columns=dates)

    melted = df.melt(
        id_vars=[state_col],
        value_vars=list(dates.values()),
        var_name="date",
        value_name="rig_count",
    )
    melted = melted.rename(columns={state_col: "state"})
    melted["date"] = _validated_dates(melted["date"], "date")
    melted["rig_count"] = _validated_counts(melted["rig_count"])
    melted.attrs["numeric_validation"] = {"rig_count": "nonnegative_integer_reject"}
    melted.attrs["schema_validation"] = {
        "status": "complete",
        "missing_columns": [],
        "extra_columns": [],
    }

    logger.info("Loaded summary: %d records from %s", len(melted), path)
    return melted.reset_index(drop=True)
