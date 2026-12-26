"""Abstract base class for all regional production adapters.

Each concrete adapter wraps a specific data source (SODIR, BSEE, ANP, …)
and is responsible for returning a normalised DataFrame that conforms to
``STANDARD_COLUMNS`` defined in ``query.py``.
"""

from __future__ import annotations

import datetime
import decimal
import logging
import math
import re
from abc import ABC, abstractmethod
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

from worldenergydata.production.unified.query import STANDARD_COLUMNS, ProductionQuery

logger = logging.getLogger(__name__)


def _is_missing(value: object) -> bool:
    """True for None, NaN, NaT and pd.NA. Call only on scalar, non-refused cells."""
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _not_a_volume(value: object) -> bool:
    """Values pandas would read as a number that is not the volume given.

    Checked before missingness, so a missing-looking value cannot cancel it:
    ``isna([None])`` and ``isna(complex(5, nan))`` are true, and with the
    pandas option ``mode.use_inf_as_na`` so is ``isna(inf)``.
    """
    if not pd.api.types.is_scalar(value):
        # Arrays (even 0-d), lists and dicts: np.array(True) read as 1.
        return True
    if isinstance(value, np.void):
        # A NumPy structured record: pandas counts it as a scalar, then
        # astype("float64") read a one-field (True,) as 1 and (NaT,) as -2**63.
        return True
    if isinstance(value, (bool, np.bool_, complex, np.complexfloating)):
        return True
    if isinstance(
        value, (datetime.date, datetime.timedelta, np.datetime64, np.timedelta64)
    ):
        return not _is_missing(value)  # NaT is a missing marker, not a date
    if isinstance(value, (float, np.floating)) and np.isinf(value):
        return True
    if isinstance(value, decimal.Decimal) and value.is_infinite():
        return True
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, bytes):  # np.bytes_ is a bytes subclass
        return b"\x00" in value
    return False


_BOUND = re.compile(r"([0-9]{4})-([0-9]{1,2})", re.ASCII)


def _period_bound(text: object, side: str) -> Optional[int]:
    """A ``"YYYY-MM"`` bound as ``YYYY * 100 + MM``; ``None`` or ``""`` is no bound.

    Anything else raises: another type, other text, or a month outside 1-12
    ("2024-13" used to give a period after December).
    """
    if text is None or (isinstance(text, str) and text == ""):
        return None
    match = _BOUND.fullmatch(text) if isinstance(text, str) else None
    if match is None or not 1 <= int(match.group(2)) <= 12:
        raise ValueError(
            f"{side} must be 'YYYY-MM' text with a month of 1-12, got {text!r}"
        )
    return int(match.group(1)) * 100 + int(match.group(2))


def _whole_number(value: object) -> Optional[int]:
    """A year or month cell as a Python int, or ``None`` when it is not one.

    Missing markers, booleans, text, dates, durations, complex numbers,
    infinities and fractions (beyond ``rel_tol=1e-9``) give ``None``, which
    the caller refuses. The checks of ``_not_a_volume`` are reused; text is
    refused here as well.
    """
    if isinstance(value, decimal.Decimal):
        # Before ``pd.isna``, which raises on a signalling NaN.
        if not value.is_finite() or value != value.to_integral_value():
            return None
        return int(value)
    if _not_a_volume(value) or isinstance(value, (str, bytes)) or _is_missing(value):
        return None
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        # A whole number built from decimal steps (0.1 * 3 * 10 is
        # 3.0000000000000004) counts as that number.
        if not np.isfinite(value):
            return None
        whole = round(float(value))
        if not math.isclose(float(value), whole, rel_tol=1e-9):
            return None
        return int(whole)
    return None


class AbstractProductionAdapter(ABC):
    """Interface every regional production adapter must implement.

    Class attributes:
        region (str): Canonical region key, e.g. ``"ncs"``.  Must be
            unique across all adapters registered with RegionRouter.

    All ``fetch()`` implementations must return a DataFrame whose columns
    are exactly ``STANDARD_COLUMNS`` (order does not matter, but names do).
    Missing numeric columns must be ``float`` with ``NaN`` for absent data.
    """

    region: str  # set on each concrete subclass

    # ------------------------------------------------------------------
    # Abstract interface
    # ------------------------------------------------------------------

    @abstractmethod
    def fetch(self, query: ProductionQuery) -> pd.DataFrame:
        """Return normalised production data for this region.

        Args:
            query: The caller's query.  Adapters must honour ``fields``,
                ``start``, and ``end`` where possible.

        Returns:
            DataFrame with all columns from ``STANDARD_COLUMNS``.
        """
        ...

    @abstractmethod
    def available_fields(self) -> List[str]:
        """Return the list of field names this adapter can serve."""
        ...

    @abstractmethod
    def date_range(self) -> Tuple[str, str]:
        """Return the earliest and latest periods available as ``"YYYY-MM"``."""
        ...

    # ------------------------------------------------------------------
    # Shared utilities
    # ------------------------------------------------------------------

    @staticmethod
    def _field_names(values: pd.Series, *, title: bool = False) -> pd.Series:
        """Field names as stripped text; a blank or missing name stays missing.

        ``astype(str)`` turned a missing name into the text "nan" ("Nan"
        after title case), which then showed up as a field of its own in
        ``available_fields`` and in per-field totals (#2511). The row is kept
        with a missing name (``None``), and the count is logged.
        """
        names = values.astype("string").str.strip()
        if title:
            names = names.str.title()
        names = names.mask(names == "")
        missing = int(names.isna().sum())
        names = names.astype(object).where(names.notna(), None)
        if missing:
            logger.warning("%d production rows have no field name", missing)
        return names

    @staticmethod
    def _volume_values(values: pd.Series, column: str) -> pd.Series:
        """Volumes as float; a blank is unknown (NaN), unreadable text raises.

        ``pd.to_numeric(errors="coerce")`` turned "1,234" or "n/a" into NaN,
        which every later sum skips, so a total was short by that volume
        without a message (#2511). A boolean is refused too: it would read
        as 1 or 0. So are dates, durations and complex numbers (pandas turns
        them into integers or drops the imaginary part), text with an embedded
        NUL, as str or bytes (the parser stops at it, so "1.2\\x00xyz" read
        as 1.2), infinity, and any cell that is not a scalar (an array or a
        list) or a NumPy structured record (``np.void``). Real NaN, NaT, None and pd.NA stay missing.
        """
        # Work cell by cell on object values: ``Series.map`` re-infers the
        # dtype, so a column of only ``NaT`` became datetime64 and
        # ``pd.to_numeric`` turned NaT into -2**63 (#2627 after-merge read).
        cells = [v.strip() if isinstance(v, str) else v for v in values.astype(object)]
        # Refusal first: a refused cell is never treated as missing.
        refused = np.array([_not_a_volume(v) for v in cells], dtype=bool)
        blank = np.array(
            [
                not r and ((isinstance(v, str) and not v) or _is_missing(v))
                for v, r in zip(cells, refused)
            ],
            dtype=bool,
        )
        readable = pd.Series(
            [np.nan if b or r else v for v, b, r in zip(cells, blank, refused)],
            index=values.index,
            dtype=object,
        )
        parsed = pd.to_numeric(readable, errors="coerce").astype("float64")
        # Infinity is not a volume; ``isna`` does not catch it.
        bad = (~np.isfinite(parsed.to_numpy()) & ~blank) | refused
        if bad.any():
            examples = ", ".join(repr(v) for v in values[bad].head(3))
            raise ValueError(
                f"{column} has {int(bad.sum())} unreadable value(s) "
                f"({examples}); totals would omit them"
            )
        return parsed

    def _empty_frame(self) -> pd.DataFrame:
        """Return an empty DataFrame with the standard schema."""
        return pd.DataFrame(columns=list(STANDARD_COLUMNS))

    @staticmethod
    def _filter_by_date(
        df: pd.DataFrame,
        start: Optional[str],
        end: Optional[str],
    ) -> pd.DataFrame:
        """Apply year/month filters based on ``start`` and ``end`` strings.

        Args:
            df: DataFrame that has ``year`` and ``month`` columns.
            start: ``"YYYY-MM"`` (or ``"YYYY-M"``) inclusive lower bound;
                ``None`` or ``""`` for none.
            end: Same form, inclusive upper bound.

        Returns:
            Filtered DataFrame with a fresh 0..n-1 index.

        Raises:
            ValueError: a bound that is not text of that form with a month
                of 1 to 12, a start after the end, or, when a bound is set,
                a row whose year or month is missing, not a whole number,
                a boolean, text, a date or duration, or a month outside 1
                to 12. Such a row failed both comparisons, or was placed in
                a month that does not exist, and left the totals without a
                message (#2511). Integer and whole-float types of any width
                are accepted; the period is worked in Python integers, so
                an int16 or uint16 year no longer wraps.
        """
        period_start = _period_bound(start, "start")
        period_end = _period_bound(end, "end")
        if (
            period_start is not None
            and period_end is not None
            and period_start > period_end
        ):
            raise ValueError(f"start {start!r} is after end {end!r}")
        if df.empty:
            return df
        if period_start is None and period_end is None:
            return df.reset_index(drop=True)

        years = [_whole_number(v) for v in df["year"].astype(object)]
        months = [_whole_number(v) for v in df["month"].astype(object)]
        for name, values, low, high in (
            ("year", years, None, None),
            ("month", months, 1, 12),
        ):
            bad = [
                i
                for i, v in enumerate(values)
                if v is None or (low is not None and not low <= v <= high)
            ]
            if bad:
                examples = ", ".join(repr(df[name].iloc[i]) for i in bad[:3])
                raise ValueError(
                    f"{name} cannot be placed in a period for {len(bad)} row(s) "
                    f"({examples}); the date filter would drop them"
                )

        period = np.array([y * 100 + m for y, m in zip(years, months)], dtype=object)
        keep = np.ones(len(period), dtype=bool)
        if period_start is not None:
            keep &= period >= period_start
        if period_end is not None:
            keep &= period <= period_end
        return df.reset_index(drop=True)[keep]

    @staticmethod
    def _filter_by_fields(
        df: pd.DataFrame,
        fields: Optional[List[str]],
    ) -> pd.DataFrame:
        """Restrict rows to the requested field names.

        Comparison is case-insensitive.

        Args:
            df: DataFrame with ``field_name`` column.
            fields: List of field names, or ``None`` to skip filtering.

        Returns:
            Filtered DataFrame.
        """
        if not fields or df.empty:
            return df

        normalised = {f.lower() for f in fields}
        mask = df["field_name"].str.lower().isin(normalised)
        return df[mask]
