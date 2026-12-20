"""Text for results that are missing, undefined or never reached (PRO-123).

A report cell must not read a missing value as zero, as blank or as ``nan``,
and must not read an undefined result as a good one. These helpers turn the
documented sentinels into words:

* ``None`` or NaN: the value was not evaluated (no input, not computed);
* an internal rate of return that does not exist (no sign change, no unique
  root) is NaN or ``None`` from the calculators: "does not exist";
* a payback that is never reached is ``+inf``: "not reached".

Signed results (NPV, IRR, net income) keep their sign: ``-$1,234``, never the
absolute value.
"""

from __future__ import annotations

import math
from numbers import Real
from typing import Any

NOT_EVALUATED = "not evaluated"
IRR_DOES_NOT_EXIST = "does not exist"
PAYBACK_NOT_REACHED = "not reached"
NOT_FINITE = "not finite"


def is_missing(value: Any) -> bool:
    """True for ``None``, NaN (float, NumPy or pandas) and ``pd.NA``/``NaT``."""
    if value is None:
        return True
    if isinstance(value, (str, bytes)):
        return False
    try:
        import pandas as pd

        result = pd.isna(value)
    except (TypeError, ValueError):
        return False
    # Arrays are not a single missing value.
    return bool(result) if getattr(result, "ndim", 0) == 0 else False


def _number(value: Any) -> float | None:
    """Return a float for a real number, ``None`` for anything missing."""
    if is_missing(value) or isinstance(value, bool):
        return None
    if isinstance(value, Real):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def format_amount(
    value: Any,
    *,
    prefix: str = "$",
    decimals: int = 0,
    suffix: str = "",
    missing: str = NOT_EVALUATED,
) -> str:
    """Format a signed money amount: ``-$1,234``; missing reads *missing*."""
    number = _number(value)
    if number is None:
        return missing
    if not math.isfinite(number):
        return NOT_FINITE
    sign = "-" if number < 0 and round(abs(number), decimals) != 0 else ""
    return f"{sign}{prefix}{abs(number):,.{decimals}f}{suffix}"


def format_rate(
    value: Any,
    *,
    decimals: int = 1,
    missing: str = NOT_EVALUATED,
) -> str:
    """Format a fraction as a signed percentage: ``-4.2%``."""
    number = _number(value)
    if number is None:
        return missing
    if not math.isfinite(number):
        return NOT_FINITE
    return f"{number * 100:.{decimals}f}%"


def format_irr(value: Any, *, decimals: int = 1, reason: str | None = None) -> str:
    """Format an IRR fraction; NaN/None reads that the IRR does not exist."""
    text = IRR_DOES_NOT_EXIST + (f" ({reason})" if reason else "")
    return format_rate(value, decimals=decimals, missing=text)


def format_payback(
    value: Any,
    *,
    unit: str = "years",
    decimals: int = 1,
    horizon: str | None = None,
    missing: str = NOT_EVALUATED,
) -> str:
    """Format a payback; ``+inf`` reads "not reached", ``None``/NaN *missing*."""
    number = _number(value)
    if number is None:
        return missing
    if number == math.inf:
        return PAYBACK_NOT_REACHED + (f" within {horizon}" if horizon else "")
    if not math.isfinite(number):
        return NOT_FINITE
    return f"{number:.{decimals}f} {unit}"


def metric_status(kind: str, value: Any, error: str | None = None) -> str:
    """Return a one-word-ish status for a metric value in a table column.

    ``kind`` is ``"npv"``, ``"irr"``, ``"mirr"`` or ``"payback"``.
    """
    number = _number(value)
    if kind == "payback" and number == math.inf:
        return PAYBACK_NOT_REACHED
    if number is None:
        if kind in ("irr", "mirr"):
            text = IRR_DOES_NOT_EXIST if kind == "irr" else "not defined"
        else:
            text = NOT_EVALUATED
        return f"{text}: {error}" if error else text
    if not math.isfinite(number):
        return NOT_FINITE
    return "evaluated"


def coverage_note(counted: int, total: int, noun: str = "wells") -> str:
    """Say how many rows a total covers: "total over 41 of 43 wells; 2 without data"."""
    left_out = total - counted
    if left_out <= 0:
        return f"total over all {total} {noun}"
    return f"total over {counted} of {total} {noun}; {left_out} without data"
