"""Authoritative decline rate equations, independent of fitting and calendars.

Source: whitson manual, Decline Curve Analysis, sections 2.1.1–2.1.4,
web edition accessed 2026-10-19 (no publication year supplied):
https://manual.whitson.com/modules/well-performance/decline-curve-analysis/
Time and nominal decline must use reciprocal units. These equations do not
convert effective decline, select fitting bounds, or estimate recovery.
"""

import numpy as np


def _check(time, initial_rate, nominal_decline, signed_decline=False):
    """Refuse a negative rate, decline or time; each raised or reversed the rate.

    The exponential form accepts a negative decline as a rising trend, which
    the well dashboard fits; the hyperbolic base 1 + b*D*t reaches zero then.
    """
    if not initial_rate >= 0:
        raise ValueError(f"initial_rate must be nonnegative, got {initial_rate}")
    if not (nominal_decline >= 0 or (signed_decline and nominal_decline < 0)):
        raise ValueError(f"nominal_decline must be nonnegative, got {nominal_decline}")
    time = np.asarray(time, dtype=float)
    if np.any(time < 0):
        raise ValueError("time must be nonnegative")
    return time


def exponential_rate(time, initial_rate: float, nominal_decline: float):
    """Return qi*exp(-D*t), manual section 2.1.1."""
    time = _check(time, initial_rate, nominal_decline, signed_decline=True)
    return initial_rate * np.exp(-nominal_decline * time)


def hyperbolic_rate(time, initial_rate: float, nominal_decline: float, b: float):
    """Return qi*(1+b*D*t)**(-1/b), including the exact exponential limit.

    The zero-exponent branch and unit coefficients follow manual section 2.1.
    log1p avoids cancellation when b*D*t is small, without a cutoff constant.
    """
    if not b >= 0:
        # A negative exponent reaches zero rate in finite time (main returned
        # 0.0 for b = -1 at b*D*t = 1); the Arps exponent is not signed.
        raise ValueError(f"b must be nonnegative, got {b}")
    time = _check(time, initial_rate, nominal_decline)
    if b == 0:
        return exponential_rate(time, initial_rate, nominal_decline)
    return initial_rate * np.exp(-np.log1p(b * nominal_decline * time) / b)


def harmonic_rate(time, initial_rate: float, nominal_decline: float):
    """Return the b=1 special case, manual section 2.1.3."""
    return hyperbolic_rate(time, initial_rate, nominal_decline, b=1.0)
