"""Shared reading and conversion rules for the BSEE incident and penalty files.

Missing values follow the policy of the statistics importer (#1599): in a CSV
only an empty cell and the exact text "NA" are missing, and every cell is read
as text, so identifiers keep their leading zeros.
"""

import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from worldenergydata.common.logging import get_logger

logger = get_logger(__name__)

_TRUE = frozenset({"true", "yes", "y", "1"})
_FALSE = frozenset({"false", "no", "n", "0"})
# US dollar text: optional sign, plain digits or comma groups of three.
_AMOUNT = re.compile(r"\$?\s*(\d+|\d{1,3}(,\d{3})+)(\.\d*)?")


def read_records(csv_path: Path) -> List[Dict[str, Any]]:
    """Read a CSV as text records."""
    frame = pd.read_csv(
        csv_path,
        dtype=object,
        keep_default_na=False,
        na_values=["", "NA"],
        encoding="utf-8",
    )
    return frame.to_dict("records")


def without_missing(raw_data: Dict[str, Any]) -> Dict[str, Any]:
    """Copy a record with every missing scalar (NaN, NaT, pandas.NA) as None."""
    return {
        field: None if pd.api.types.is_scalar(value) and pd.isna(value) else value
        for field, value in raw_data.items()
    }


def _unreadable(field: str, value: Any) -> None:
    logger.warning("Unreadable %s %r stored as missing", field, value)


def to_float(field: str, value: Any) -> Optional[float]:
    """Finite number, or None with a warning when the text is not one."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = math.nan
    if math.isfinite(number):
        return number
    _unreadable(field, value)
    return None


def to_amount(field: str, value: Any) -> Optional[float]:
    """Dollar amount; accepts a dollar sign and thousands separators in text."""
    if isinstance(value, str) and _AMOUNT.fullmatch(value.strip()):
        value = value.strip().lstrip("$").replace(",", "")
    return to_float(field, value)


def to_bool(field: str, value: Any) -> Optional[bool]:
    """Yes/no value, or None with a warning when the text is neither."""
    if value is None or isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE or text in _FALSE:
        return text in _TRUE
    _unreadable(field, value)
    return None
