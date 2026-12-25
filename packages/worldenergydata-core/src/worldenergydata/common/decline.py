"""Authoritative decline rate equations, independent of fitting and calendars.

Source: whitson manual, Decline Curve Analysis, sections 2.1.1–2.1.4,
web edition accessed 2026-10-19 (no publication year supplied):
https://manual.whitson.com/modules/well-performance/decline-curve-analysis/
Time and nominal decline must use reciprocal units. These equations do not
convert effective decline, select fitting bounds, or estimate recovery.
"""

import numpy as np


def _check(time, initial_rate, nominal_decline, b=0.0, signed_decline=False):
    """Return time as floats, or raise ValueError naming the input outside its domain.

    Every input must be a finite real number: Python or NumPy integer or float
    (time may also be an array, list or Series of them, including an
    object-dtype or empty Series). NaN, infinity, None,
    masked entries, booleans, complex, datetime, timedelta and text are refused
    (main returned NaN for a NaN time, #2648). Time, initial_rate, b and
    nominal_decline must be nonnegative; a negative value raised or reversed
    the rate, and a negative b reaches zero rate in finite time. Only the
    exponential form (signed_decline) accepts a negative decline, as a rising
    trend, which the well dashboard fits; the hyperbolic base 1 + b*D*t
    reaches zero then.
    """
    inputs = {"b": b, "initial_rate": initial_rate, "nominal_decline": nominal_decline}
    for name, value in {**inputs, "time": time}.items():
        array = np.asarray(value)
        scalar = name != "time"
        # An object Series of plain numbers, or an empty Series or frame column
        # (object dtype in pandas 2), holds valid times. np.timedelta64
        # subclasses np.signedinteger, so it is excluded by name.
        if (
            not scalar
            and array.dtype == object
            and all(
                isinstance(item, (int, float, np.integer, np.floating))
                and not isinstance(item, (bool, np.bool_, np.timedelta64))
                for item in array.flat
            )
        ):
            with np.errstate(over="ignore"):
                try:
                    array = array.astype(float)
                except OverflowError:  # a Python int beyond the float range
                    pass
        if (
            np.ma.is_masked(value)
            or array.dtype.kind not in "iuf"
            or (scalar and array.ndim)
            or not np.all(np.isfinite(array))
        ):
            shown = repr(value) if scalar else f"dtype {array.dtype}"
            raise ValueError(f"{name} must be a finite real number, got {shown}")
    time = array.astype(float)  # the loop ends on time
    for name, value in inputs.items():
        if value < 0 and not (signed_decline and name == "nominal_decline"):
            raise ValueError(f"{name} must be nonnegative, got {value}")
    if np.any(time < 0):
        raise ValueError("time must be nonnegative")
    return time


def exponential_rate(time, initial_rate: float, nominal_decline: float):
    """Return qi*exp(-D*t), manual section 2.1.1. Inputs: see ``_check``."""
    time = _check(time, initial_rate, nominal_decline, signed_decline=True)
    return initial_rate * np.exp(-nominal_decline * time)


def hyperbolic_rate(time, initial_rate: float, nominal_decline: float, b: float):
    """Return qi*(1+b*D*t)**(-1/b), including the exact exponential limit.

    The zero-exponent branch and unit coefficients follow manual section 2.1.
    log1p avoids cancellation when b*D*t is small, without a cutoff constant.
    Inputs: see ``_check``; main returned 0.0 for b = -1 at b*D*t = 1.
    """
    time = _check(time, initial_rate, nominal_decline, b)
    if b == 0:
        return exponential_rate(time, initial_rate, nominal_decline)
    return initial_rate * np.exp(-np.log1p(b * nominal_decline * time) / b)


def harmonic_rate(time, initial_rate: float, nominal_decline: float):
    """Return the b=1 special case, manual section 2.1.3."""
    return hyperbolic_rate(time, initial_rate, nominal_decline, b=1.0)
