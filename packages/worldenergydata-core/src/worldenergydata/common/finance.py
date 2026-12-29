"""Authoritative equally spaced cash-flow discounting and rate-of-return equations.

Source: NumPy Financial 1.0.0 (2019), ``npv``, Notes and Warnings:
https://raw.githubusercontent.com/numpy/numpy-financial/v1.0.0/numpy_financial/_financial.py
The first cash flow occurs at time zero; the rate must match the cash-flow
interval. Frequency conversion, trimming and validation belong to adapters.
"""

import numpy as np


def _cash_flow_stream(cash_flows) -> np.ndarray:
    """Keep one value per period, including a single table column."""
    values = np.asarray(cash_flows, dtype=float)
    if values.ndim == 2 and values.shape[1] == 1:
        # Otherwise dividing (n, 1) by (n,) discounts each flow n times.
        return values[:, 0]
    if values.ndim != 1:
        raise ValueError("Expected a single cash-flow stream (vector or column)")
    return values


def discounted_cash_flows(cash_flows, discount_rate: float) -> np.ndarray:
    """Return CF[t] / (1 + rate)**t for a one-dimensional periodic stream.

    The unit factor and zero-based exponent follow the cited NPV definition.
    """
    # A rate at or below -1 has no discount factor; one above -1 may be negative.
    if not discount_rate > -1.0:
        raise ValueError(f"discount_rate must be greater than -1, got {discount_rate}")
    values = _cash_flow_stream(cash_flows)
    periods = np.arange(len(values))
    return values / (1.0 + discount_rate) ** periods


def net_present_value(cash_flows, discount_rate: float) -> float:
    """Sum discounted cash flows, including the undiscounted initial flow."""
    return float(np.sum(discounted_cash_flows(cash_flows, discount_rate)))


# A root this close below zero is a stream that breaks even, not a loss.
_ZERO_RATE = -1e-9
# The solver splits a repeated root into a close pair, real or complex, about the
# square root of the double-precision rounding error (1.5e-8) apart.
_SAME_ROOT = 1e-7


def internal_rates_of_return(cash_flows) -> list[float]:
    """Return every rate above -1 at which the net present value is zero, ascending.

    The rates are the positive real roots x = 1 / (1 + rate) of sum(CF[t] * x**t),
    found as in NumPy Financial 1.0.0 ``irr``, which keeps only the one closest to
    zero. A stream that changes sign more than once can have several. A repeated
    root is one rate.
    """
    values = _cash_flow_stream(cash_flows)
    if not (np.any(values > 0) and np.any(values < 0)):
        return []
    roots = np.roots(values[::-1])
    real = np.abs(roots.imag) <= _SAME_ROOT * np.abs(roots)
    distinct: list[list[float]] = []
    for root in np.sort(roots[real & (roots.real > 0)].real):
        if distinct and root - distinct[-1][-1] <= _SAME_ROOT * root:
            distinct[-1].append(root)
        else:
            distinct.append([root])
    return sorted(float(1.0 / np.mean(group) - 1.0) for group in distinct)


def select_internal_rate(rates: list[float]) -> tuple[float, list[float]]:
    """Return the internal rate of return and the other rates that also satisfy it.

    A single rate is the answer. Of several, the only one at or above zero is the
    answer: a payment at the end of the stream, such as abandonment, adds a negative
    rate that does not describe the investment. Anything else has no unique answer.

    Raises:
        ValueError: If there is no rate, or no unique one. The message lists them.
    """
    if not rates:
        raise ValueError("no rate gives a net present value of zero")
    chosen = rates if len(rates) == 1 else [r for r in rates if r >= _ZERO_RATE]
    if len(chosen) != 1:
        listed = ", ".join(f"{rate:.6g}" for rate in rates)
        raise ValueError(f"not unique; rates per period: {listed}")
    others = list(rates)
    others.remove(chosen[0])
    return chosen[0], others


def internal_rate_of_return(cash_flows) -> float:
    """Return the unique internal rate of return per period, or raise ValueError."""
    return select_internal_rate(internal_rates_of_return(cash_flows))[0]


PAYBACK_REACHED = "reached"
PAYBACK_NOT_REACHED_STATUS = "not_reached"
PAYBACK_NOT_APPLICABLE = "not_applicable"


def payback_point(cash_flows) -> tuple[str, int | None, int | None]:
    """Where a cash-flow stream pays back: ``(status, position, again)``.

    The payback is the first position at which the cumulative cash flow, having
    been below zero, is back at zero or above (the rule of PRO-142, #2523).
    ``status`` is ``"not_applicable"`` when the cumulative is never below zero
    (no investment to recover; position None), ``"not_reached"`` when it never
    recovers (position None) and ``"reached"`` otherwise. ``again`` is the first
    later position at which the cumulative falls below zero again, or None.
    """
    cumulative = np.cumsum(_cash_flow_stream(cash_flows))
    negative = np.flatnonzero(cumulative < 0)
    if negative.size == 0:
        return PAYBACK_NOT_APPLICABLE, None, None
    start = int(negative[0])
    recovered = np.flatnonzero(cumulative[start:] >= 0)
    if recovered.size == 0:
        return PAYBACK_NOT_REACHED_STATUS, None, None
    position = start + int(recovered[0])
    later = np.flatnonzero(cumulative[position:] < 0)
    return PAYBACK_REACHED, position, (position + int(later[0]) if later.size else None)
