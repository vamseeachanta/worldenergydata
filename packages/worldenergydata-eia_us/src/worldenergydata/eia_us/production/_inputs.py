"""Shared checks for caller-supplied production records.

A quantity that is absent, null or numeric NaN stays unknown (NaN); it is never
read as zero. Any other value must be a finite number.
"""

import re
from datetime import date
from math import isfinite, isnan
from typing import Any, Mapping

_MONTH = re.compile(r"[0-9]{4}-[0-9]{2}")


def parse_month(record: Mapping[str, Any]) -> str:
    """Return the record's 'period' when it is a calendar month (YYYY-MM)."""
    period = record.get("period")
    try:
        if isinstance(period, str) and _MONTH.fullmatch(period):
            date.fromisoformat(f"{period}-01")
            return period
    except ValueError:
        pass
    raise ValueError(f"Invalid period {period!r}: expected YYYY-MM")


def parse_label(record: Mapping[str, Any], name: str) -> str:
    """Return a nonblank text label unchanged."""
    label = record.get(name)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"Invalid {name} {label!r}: expected a name")
    return label


def parse_quantity(
    record: Mapping[str, Any], name: str, *, allow_negative: bool = False
) -> float:
    """Return a finite quantity, or NaN when the record does not supply one."""
    raw = record.get(name)
    if raw is None:
        return float("nan")
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"Invalid {name} {raw!r}: expected a number") from error
    if isnan(value) and not isinstance(raw, str):
        return value
    if not isfinite(value) or (value < 0 and not allow_negative):
        sign = "" if allow_negative else "nonnegative "
        raise ValueError(f"Invalid {name} {raw!r}: expected a finite {sign}number")
    return value
