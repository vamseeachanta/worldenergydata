"""Adapter bridging BSEE production data to sodir decline curve models.

Converts BSEE production DataFrames (monthly/annual) into (time, rate) arrays
suitable for ProductionForecaster.fit_decline_curve(). Handles data gaps,
shut-in periods, and rate conversions.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
import pandas as pd

from worldenergydata.common.validation.rules import CommonRules, RequiredRule

logger = logging.getLogger(__name__)

# Columns in BSEE production data (annual totals from mv_productionsum.bin)
_OIL_VOL_CANDIDATES = ["MON_O_PROD_VOL", "OIL_STB", "OIL_PROD_VOL"]
_GAS_VOL_CANDIDATES = ["MON_G_PROD_VOL", "GAS_MCF", "GAS_PROD_VOL"]
_WATER_VOL_CANDIDATES = ["MON_WTR_PROD_VOL", "WATER_BBL", "WTR_PROD_VOL"]
_DATE_CANDIDATES = ["PRODUCTION_DATE", "PROD_YEAR", "PRODUCTION_DATETIME"]
_DAYS_CANDIDATES = ["DAYS_ON_PROD", "DAYS_PRODUCED"]
_FIELD_CANDIDATES = ["FIELD_NAME_CODE", "BOTM_FLD_NAME_CD", "FIELD_CODE", "BOEM_FIELD"]
_LEASE_CANDIDATES = ["LEASE_NUMBER", "LEASE_NUM"]


@dataclass
class ProductionTimeSeries:
    """Extracted time series ready for decline curve fitting."""

    time_indices: np.ndarray
    rates: np.ndarray
    dates: np.ndarray
    product_type: str
    field_name: str
    unit: str
    n_original: int
    n_after_filter: int
    shut_in_periods: int
    # Producing days are reported per completion (BOEM OGOR-A), with no
    # dates, so a multi-completion period's field producing days are only
    # known to lie between the longest single completion's days and the
    # summed days capped at the calendar days. ``rates`` uses the former
    # (an upper bound); ``rates_low`` uses the latter (a lower bound).
    # ``ambiguous_periods`` counts kept periods where the two differ.
    rates_low: Optional[np.ndarray] = None
    ambiguous_periods: int = 0
    ambiguous_shut_in_periods: int = 0


def _pick_col(df: pd.DataFrame, candidates: list) -> Optional[str]:
    """Find first matching column from candidates."""
    for c in candidates:
        if c in df.columns:
            return c
    return None


def _month_text(value) -> Optional[str]:
    """Normalize a single month in a mixed column before parsing the text."""
    if isinstance(value, (float, np.floating)) and value.is_integer():
        return str(int(value))
    if isinstance(value, pd.Period):
        return value.strftime("%Y%m") if value.freqstr == "M" else None
    if isinstance(value, (datetime, np.datetime64)):
        return pd.Timestamp(value).strftime("%Y%m")
    return str(value).strip()


def _month_keys(dates: pd.Series, date_col: str, label: str) -> pd.Series:
    """Convert a BSEE date Series to monthly keys for a nonblank text label.

    Grouping, sorting and the calendar-day cap all use this key, so the same
    production month written two ways (``202002``, ``"2020-02-01"``,
    ``202002.0``, a datetime or a monthly Period) is one period, not two.
    ``PRODUCTION_DATE`` and ``PRODUCTION_DATETIME`` accept dates, datetimes,
    monthly Periods, six-digit integral ``YYYYMM`` numbers or text, and
    ``YYYY-MM-DD`` text. Missing months stay NaT so the caller can reject
    rows with volume but no month. Annual ``PROD_YEAR`` passes through.
    """
    if not isinstance(dates, pd.Series):
        raise ValueError("dates must be a pandas Series")
    if not isinstance(date_col, str) or date_col not in _DATE_CANDIDATES:
        raise ValueError(f"date_col must be one of {_DATE_CANDIDATES}")
    if not isinstance(label, str) or not RequiredRule("label").validate(label).is_valid:
        raise ValueError("label must be nonblank text")
    if date_col == "PROD_YEAR":
        return dates
    if isinstance(dates.dtype, pd.PeriodDtype):
        if dates.dtype != pd.PeriodDtype("M"):
            raise ValueError(
                f"{label}: {date_col} has {dates.dtype} values, not monthly periods"
            )
        return dates
    if pd.api.types.is_datetime64_any_dtype(dates):
        return dates.dt.to_period("M")
    # pandas accepts a single digit for %m or %d. Check widths first so
    # 20201 cannot add a second completion to January 2020.
    text = dates.map(_month_text, na_action="ignore").astype("string")
    compact = text.str.fullmatch(CommonRules.production_date().pattern)
    parsed = pd.to_datetime(text.where(compact), format="%Y%m", errors="coerce")
    rest = parsed.isna()
    if rest.any():
        iso = text.str.fullmatch(r"\d{4}-\d{2}-\d{2}")
        parsed = parsed.where(
            ~rest, pd.to_datetime(text.where(iso), format="%Y-%m-%d", errors="coerce")
        )
    unknown = parsed.isna() & dates.notna()
    if unknown.any():
        raise ValueError(
            f"{label}: {date_col} has values that are not recognized months "
            f"{sorted(set(dates[unknown].astype(str)))[:5]}; expected a "
            "datetime, a monthly Period, YYYYMM or YYYY-MM-DD"
        )
    return parsed.dt.to_period("M")


def _calendar_days(keys: pd.Series, date_col: str) -> pd.Series:
    """Calendar days in each :func:`_month_keys` month; NaN for PROD_YEAR."""
    if date_col == "PROD_YEAR":
        return pd.Series(np.nan, index=keys.index)
    # A missing key (NaT) reports -1 days; keep it NaN instead.
    return keys.dt.days_in_month.astype(float).where(keys.notna())


def _row_day_bounds(
    df: pd.DataFrame, days_col: str, vol_col: str, date_col: str, label: str
) -> Tuple[pd.Series, pd.Series]:
    """Per-row producing-day bounds ``(lo, hi)``, numeric, before grouping.

    Text such as ``"9"`` is parsed, so ``max`` and ``sum`` compare and add
    numbers, not strings. A count that cannot be a producing-day count
    raises: unparseable text, negative, infinite or fractional days (ONRR
    reports whole days), more days than the calendar month has, or zero
    days on a row with volume.

    Only rows with volume of the product count. A completion's reported
    days include injection days (ONRR reporter handbook, field 17), so an
    injector, or a well with none of this product, adds no producing days
    to either bound or to the shut-in test.

    A row with volume but no days reported (blank, NaN, or the text
    sentinels ``None``, ``NaN`` and ``nan``) produced on at
    least one and at most every calendar day of its month, so it gets
    ``(1, calendar days)``: the uncertainty is kept, not skipped by pandas.
    """
    raw = df[days_col]
    days = pd.to_numeric(raw, errors="coerce")
    blank = raw.isna() | raw.astype(str).str.strip().isin(["", "nan", "NaN", "None"])
    bad = days.isna() & ~blank
    if bad.any():
        raise ValueError(
            f"{label}: {days_col} has non-numeric values "
            f"{sorted(set(raw[bad].astype(str)))[:5]}"
        )
    if ((days < 0) | np.isinf(days)).any():
        raise ValueError(f"{label}: {days_col} has negative or infinite values")
    vol = pd.to_numeric(df[vol_col], errors="coerce")
    producing = vol > 0
    cap = _calendar_days(df[date_col], date_col)
    impossible = {
        "fractional": days.notna() & (days != np.floor(days)),
        "more than the calendar month": days > cap,
        "zero with positive volume": (days == 0) & producing,
    }
    for reason, mask in impossible.items():
        if mask.any():
            raise ValueError(
                f"{label}: {int(mask.sum())} rows have {days_col} {reason} "
                f"(e.g. {raw[mask].iloc[0]!r} in {df[date_col][mask].iloc[0]}); "
                "not a producing-day count"
            )
    missing = days.isna() & producing
    lo = days.where(producing, 0.0).fillna(0.0)
    hi = lo.copy()
    if missing.any():
        if cap[missing].isna().any():
            raise ValueError(
                f"{label}: {int(missing.sum())} rows have volume but no "
                f"{days_col}, and their periods are not calendar months, so "
                "the producing days cannot be bounded"
            )
        known = (days.notna() & producing).groupby(df[date_col]).any()
        no_days = producing.groupby(df[date_col]).any() & ~known
        if no_days.any():
            raise ValueError(
                f"{label}: periods {list(no_days[no_days].index)[:5]} have "
                f"volume but no {days_col} on any row; the only upper rate "
                "would be the month's volume in one day, so they are refused"
            )
        lo = lo.where(~missing, 1.0)
        hi = hi.where(~missing, cap)
        logger.warning(
            "%s: %d rows have volume but no %s; their days are taken as "
            "1 to the calendar days of the month, so those periods are ambiguous",
            label,
            int(missing.sum()),
            days_col,
        )
    return lo.astype(float), hi.astype(float)


class BseeDeclineAdapter:
    """Bridge between BSEE production data and sodir decline curve models."""

    def __init__(self, min_points: int = 3, shut_in_threshold_days: int = 5):
        self._min_points = min_points
        self._shut_in_threshold = shut_in_threshold_days

    def extract_field_production(
        self,
        production_df: pd.DataFrame,
        field_code: str,
        product: str = "oil",
    ) -> ProductionTimeSeries:
        """Extract production time series for a single field.

        Args:
            production_df: BSEE production DataFrame (monthly or annual).
            field_code: BSEE field code to filter on.
            product: "oil", "gas", or "water".

        Returns:
            ProductionTimeSeries ready for decline curve fitting.
        """
        field_col = _pick_col(production_df, _FIELD_CANDIDATES)
        if field_col is None:
            raise ValueError(
                f"No field column found. Expected one of: {_FIELD_CANDIDATES}"
            )

        field_df = production_df[
            production_df[field_col].astype(str) == str(field_code)
        ].copy()
        if field_df.empty:
            raise ValueError(f"No data found for field '{field_code}'")

        return self._extract_time_series(
            field_df, product=product, label=str(field_code)
        )

    def extract_lease_production(
        self,
        production_df: pd.DataFrame,
        lease_number: str,
        product: str = "oil",
    ) -> ProductionTimeSeries:
        """Extract production time series for a single lease."""
        lease_col = _pick_col(production_df, _LEASE_CANDIDATES)
        if lease_col is None:
            raise ValueError(
                f"No lease column found. Expected one of: {_LEASE_CANDIDATES}"
            )

        lease_df = production_df[
            production_df[lease_col].astype(str) == str(lease_number)
        ].copy()
        if lease_df.empty:
            raise ValueError(f"No data found for lease '{lease_number}'")

        return self._extract_time_series(
            lease_df, product=product, label=str(lease_number)
        )

    def extract_from_dataframe(
        self,
        df: pd.DataFrame,
        product: str = "oil",
        label: str = "custom",
    ) -> ProductionTimeSeries:
        """Extract time series from an already-filtered DataFrame."""
        return self._extract_time_series(df, product=product, label=label)

    def _extract_time_series(
        self,
        df: pd.DataFrame,
        product: str,
        label: str,
    ) -> ProductionTimeSeries:
        """Core extraction logic."""
        vol_col, unit = self._resolve_volume_column(df, product)
        date_col = _pick_col(df, _DATE_CANDIDATES)
        days_col = _pick_col(df, _DAYS_CANDIDATES)

        if date_col is None:
            raise ValueError(
                f"No date column found. Expected one of: {_DATE_CANDIDATES}"
            )

        # Aggregate by date period. Volumes add across wells/completions;
        # producing days do not. OGOR-A reports days per completion without
        # dates, so the period's field producing days lie between the most any
        # completion reported (all concurrent) and the summed days capped at
        # the calendar days (no overlap). Both bounds are kept: the rate from
        # the first is an upper bound, from the second a lower bound.
        df = df.copy()
        df[date_col] = _month_keys(df[date_col], date_col, label)
        vol = pd.to_numeric(df[vol_col], errors="coerce")
        no_month = df[date_col].isna() & (vol > 0)
        if no_month.any():
            raise ValueError(
                f"{label}: {int(no_month.sum())} rows have volume but no "
                f"{date_col} (e.g. {df.loc[no_month, vol_col].iloc[0]!r} "
                f"{vol_col}); their period is unknown, so they are refused"
            )
        if days_col:
            df["_days_lo"], df["_days_hi"] = _row_day_bounds(
                df, days_col, vol_col, date_col, label
            )
            grouped = df.groupby(date_col).agg(
                **{vol_col: (vol_col, "sum")},
                _days_max=("_days_lo", "max"),
                _days_sum=("_days_hi", "sum"),
            )
        else:
            grouped = df.groupby(date_col).agg({vol_col: "sum"})
        grouped = grouped.reset_index().sort_values(date_col)

        n_original = len(grouped)

        ambiguous = pd.Series(False, index=grouped.index)
        shut_in_mask = pd.Series(False, index=grouped.index)
        ambiguous_shut_in = 0
        if days_col:
            days_low = grouped["_days_max"].astype(float)
            cap = _calendar_days(grouped[date_col], date_col)
            days_high = grouped["_days_sum"].astype(float)
            # Each row's days are at most the calendar month (checked per
            # row), so the capped sum is never below the longest completion.
            days_high = days_high.where(cap.isna(), np.minimum(days_high, cap))
            grouped["_rate"] = grouped[vol_col] / days_low.replace(0, np.nan)
            grouped["_rate_low"] = grouped[vol_col] / days_high.replace(0, np.nan)
            ambiguous = days_high > days_low
            unit = f"{product}_per_day"
            # Shut in only when even the no-overlap reading is below the
            # threshold; a period that clears it on summed days is ambiguous,
            # not definitely shut in.
            shut_in_mask = days_high < self._shut_in_threshold
            ambiguous_shut_in = int(
                ((days_low < self._shut_in_threshold) & ~shut_in_mask).sum()
            )
        else:
            grouped["_rate"] = grouped[vol_col]
            grouped["_rate_low"] = grouped[vol_col]
        grouped["_ambiguous"] = ambiguous
        shut_in_count = shut_in_mask.sum()

        active = grouped[~shut_in_mask].copy()

        # Drop zero/negative/NaN rates
        active = active[active["_rate"].notna() & (active["_rate"] > 0)]
        n_after = len(active)

        if n_after < self._min_points:
            raise ValueError(
                f"Insufficient data after filtering: {n_after} points "
                f"(need {self._min_points}). Original: {n_original}, "
                f"shut-in: {shut_in_count}"
            )

        n_ambiguous = int(active["_ambiguous"].sum())
        if n_ambiguous:
            logger.warning(
                "%s: %d of %d periods have several completions whose producing "
                "days may or may not overlap; their rates are upper bounds "
                "(see rates_low for the no-overlap reading)",
                label,
                n_ambiguous,
                n_after,
            )

        rates = active["_rate"].values.astype(float)
        dates = active[date_col]
        if date_col != "PROD_YEAR":
            # Month-start timestamps, one per monthly key.
            dates = dates.dt.to_timestamp()
        dates = dates.values
        time_indices = np.arange(len(rates), dtype=float)

        return ProductionTimeSeries(
            time_indices=time_indices,
            rates=rates,
            dates=dates,
            product_type=product,
            field_name=label,
            unit=unit,
            n_original=n_original,
            n_after_filter=n_after,
            shut_in_periods=int(shut_in_count),
            rates_low=active["_rate_low"].values.astype(float),
            ambiguous_periods=n_ambiguous,
            ambiguous_shut_in_periods=ambiguous_shut_in,
        )

    def _resolve_volume_column(self, df: pd.DataFrame, product: str) -> Tuple[str, str]:
        """Resolve volume column name based on product type."""
        if product == "oil":
            col = _pick_col(df, _OIL_VOL_CANDIDATES)
            unit = "bbl"
        elif product == "gas":
            col = _pick_col(df, _GAS_VOL_CANDIDATES)
            unit = "mcf"
        elif product == "water":
            col = _pick_col(df, _WATER_VOL_CANDIDATES)
            unit = "bbl"
        else:
            raise ValueError(f"Unknown product type: {product}")

        if col is None:
            raise ValueError(
                f"No {product} volume column found in DataFrame. "
                f"Columns: {list(df.columns)}"
            )
        return col, unit

    def load_production_binary(self, bin_path: Path) -> Optional[pd.DataFrame]:
        """Load a BSEE production .bin file, handling LFS stubs.

        Returns None if the file is an LFS stub.
        """
        if not bin_path.exists():
            logger.warning("Production binary not found: %s", bin_path)
            return None

        with open(bin_path, "rb") as f:
            header = f.read(40)

        if header.startswith(b"version https://git-lfs"):
            logger.info("LFS stub detected: %s", bin_path.name)
            return None

        try:
            return pd.read_pickle(bin_path)
        except Exception as e:
            logger.error("Failed to load %s: %s", bin_path, e)
            return None
