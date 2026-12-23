"""Abstract base class for all regional production adapters.

Each concrete adapter wraps a specific data source (SODIR, BSEE, ANP, …)
and is responsible for returning a normalised DataFrame that conforms to
``STANDARD_COLUMNS`` defined in ``query.py``.
"""

from __future__ import annotations

import datetime
import decimal
import logging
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
            df: DataFrame that has ``year`` (int) and ``month`` (int) columns.
            start: ``"YYYY-MM"`` inclusive lower bound, or ``None``.
            end: ``"YYYY-MM"`` inclusive upper bound, or ``None``.

        Returns:
            Filtered DataFrame (original index preserved).
        """
        if df.empty:
            return df

        period = (df["year"] * 100 + df["month"]).reset_index(drop=True)
        df = df.reset_index(drop=True)

        if start:
            y, m = start.split("-")
            period_start = int(y) * 100 + int(m)
            df = df[period >= period_start]
            period = period[period >= period_start]

        if end:
            y, m = end.split("-")
            period_end = int(y) * 100 + int(m)
            df = df[period <= period_end]

        return df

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
