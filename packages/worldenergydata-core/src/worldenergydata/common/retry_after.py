"""Read an HTTP ``Retry-After`` header (RFC 9110, section 10.2.3) as seconds.

The header is delay-seconds or an HTTP-date; ``int(header)`` fails on the date.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from numbers import Real

import numpy as np

__all__ = ["retry_after_seconds"]


def retry_after_seconds(
    value: str | None,
    default: float = 60.0,
    now: datetime | None = None,
) -> float:
    """Return the wait a ``Retry-After`` value asks for, in seconds.

    Accepted input:
        value: ``None`` (header absent) or a ``str``. Digits only, after
            stripping spaces, give that many seconds. An HTTP-date gives the
            seconds from ``now`` to that date, and 0 when the date is past.
            A date without a zone is read as UTC (HTTP-dates are GMT).
            Anything else (empty, signed, decimal, ``nan``, malformed date)
            is ignored and ``default`` is returned.
        default: a finite real number >= 0, NumPy integers and floats
            included; bool, NumPy bool and np.timedelta64 are refused.
        now: a timezone-aware ``datetime``; ``None`` uses the current UTC time.

    Raises:
        TypeError: ``value`` is neither ``None`` nor ``str``; ``default`` is
            not a real number, or is a bool or np.timedelta64; ``now`` is not
            a ``datetime``.
        ValueError: ``default`` is negative, NaN or infinite; ``now`` is naive.
    """
    # np.timedelta64 subclasses np.signedinteger, so it passes isinstance(Real).
    refused = isinstance(default, (bool, np.bool_, np.timedelta64))
    if refused or not isinstance(default, Real):
        raise TypeError(f"default must be a real number, got {default!r}")
    default = float(default)
    if not (math.isfinite(default) and default >= 0):
        raise ValueError(f"default must be finite and >= 0, got {default}")
    if now is not None:
        if not isinstance(now, datetime):
            raise TypeError(f"now must be a datetime, got {now!r}")
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
    if value is None:
        return default
    if not isinstance(value, str):
        raise TypeError(f"value must be a str or None, got {value!r}")

    text = value.strip()
    if text.isascii() and text.isdigit():
        return float(int(text))
    try:
        date = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError, OverflowError):
        return default
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    current = now if now is not None else datetime.now(timezone.utc)
    return max(0.0, (date - current).total_seconds())
