"""Display wording for missing, undefined and signed economic results (PRO-123).

A report cell must not show a missing value as zero, as a blank or as
``nan``, and an undefined result must not read as a good one:

* a missing or not-evaluated value (None, NaN, absent key) reads ``not evaluated``;
* an internal rate of return that does not exist (no sign change in the cash
  flows, or no convergent root) is NaN or None and reads ``IRR not established``;
* a payback that is never reached is +inf (ROIMetrics convention) and reads
  ``not reached``; a None/NaN payback reads ``not established``;
* a negative amount keeps its sign before the currency symbol (``-$1,234``).
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

NOT_EVALUATED = "not evaluated"
IRR_NOT_ESTABLISHED = "IRR not established"
PAYBACK_NOT_REACHED = "not reached"
PAYBACK_NOT_ESTABLISHED = "not established"


def is_missing(value: Any) -> bool:
    """True for None, NaN, pandas NA and non-numeric blanks."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip() or value.strip().lower() in {"nan", "none", "n/a"}
    if value is pd.NA or value is pd.NaT:
        return True
    try:
        return bool(value != value)  # NaN
    except (TypeError, ValueError):
        return False


def fmt_money(value: Any, decimals: int = 0, symbol: str = "$", suffix: str = "") -> str:
    """Signed currency amount: ``-$1,234`` for a loss, ``not evaluated`` when missing."""
    if is_missing(value):
        return NOT_EVALUATED
    number = float(value)
    if math.isinf(number):
        return NOT_EVALUATED
    sign = "-" if number < 0 else ""
    return f"{sign}{symbol}{abs(number):,.{decimals}f}{suffix}"


def fmt_number(value: Any, decimals: int = 1, suffix: str = "") -> str:
    """Plain signed number, ``not evaluated`` when missing or infinite."""
    if is_missing(value):
        return NOT_EVALUATED
    number = float(value)
    if math.isinf(number):
        return NOT_EVALUATED
    return f"{number:,.{decimals}f}{suffix}"


def fmt_irr_percent(value: Any, decimals: int = 1, fraction: bool = False) -> str:
    """IRR as a percentage; NaN/None means no IRR exists for the cash flows."""
    if is_missing(value):
        return IRR_NOT_ESTABLISHED
    number = float(value)
    if math.isinf(number):
        return IRR_NOT_ESTABLISHED
    if fraction:
        number *= 100.0
    return f"{number:.{decimals}f}%"


def fmt_payback_years(value: Any, decimals: int = 1, unit: str = " years") -> str:
    """Payback in years; +inf is ``not reached``, None/NaN ``not established``."""
    if is_missing(value):
        return PAYBACK_NOT_ESTABLISHED
    number = float(value)
    if math.isinf(number):
        return PAYBACK_NOT_REACHED
    return f"{number:,.{decimals}f}{unit}"


def coverage(counted: int, total: int, noun: str, missing_reason: str = "without data") -> str:
    """``41 of 43 fields; 2 without data`` (or ``all 43 fields``)."""
    if counted == total:
        return f"all {total} {noun}"
    return f"{counted} of {total} {noun}; {total - counted} {missing_reason}"


_PAYBACK_KEY = "payback"


def undefined_label(key: str, value: Any) -> str | None:
    """Wording for a missing/undefined value under *key*, or None if it is defined.

    The key decides which reading applies: an IRR key reads
    ``IRR not established``, a payback key ``not reached`` (+inf) or
    ``not established``, anything else ``not evaluated``.
    """
    name = key.lower()
    if isinstance(value, bool):
        return None
    if not is_missing(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if math.isfinite(number):
            return None
        if _PAYBACK_KEY in name and number == math.inf:
            return PAYBACK_NOT_REACHED
    if "mirr" in name:
        return "MIRR not established"
    if "irr" in name:
        return IRR_NOT_ESTABLISHED
    if _PAYBACK_KEY in name:
        return PAYBACK_NOT_ESTABLISHED
    return NOT_EVALUATED


def is_rate_or_period_key(key: str) -> bool:
    """True for keys whose values are not currency (rates, ratios, periods)."""
    name = key.lower()
    return any(
        tag in name
        for tag in ("irr", "mirr", "roi", "rate", "pct", "percent", "margin", "payback", "years", "ratio")
    )
