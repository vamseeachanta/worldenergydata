"""Authoritative equally spaced cash-flow discounting and rate-of-return equations.

Source: NumPy Financial 1.0.0 (2019), ``npv``, Notes and Warnings:
https://raw.githubusercontent.com/numpy/numpy-financial/v1.0.0/numpy_financial/_financial.py
The first cash flow occurs at time zero; the rate must match the cash-flow
interval. Frequency conversion, trimming and validation belong to adapters.
"""

import numpy as np


def discounted_cash_flows(cash_flows, discount_rate: float) -> np.ndarray:
    """Return CF[t] / (1 + rate)**t for a one-dimensional periodic stream.

    The unit factor and zero-based exponent follow the cited NPV definition.
    """
    values = np.asarray(cash_flows, dtype=float)
    periods = np.arange(len(values))
    return values / (1.0 + discount_rate) ** periods


def net_present_value(cash_flows, discount_rate: float) -> float:
    """Sum discounted cash flows, including the undiscounted initial flow."""
    return float(np.sum(discounted_cash_flows(cash_flows, discount_rate)))


# A root this close below zero is a stream that breaks even, not a loss.
_ZERO_RATE = -1e-9


def internal_rates_of_return(cash_flows) -> list[float]:
    """Return every rate above -1 at which the net present value is zero, ascending.

    The rates are the positive real roots x = 1 / (1 + rate) of sum(CF[t] * x**t),
    found as in NumPy Financial 1.0.0 ``irr``, which keeps only the one closest to
    zero. A stream that changes sign more than once can have several.
    """
    values = np.asarray(cash_flows, dtype=float)
    if not (np.any(values > 0) and np.any(values < 0)):
        return []
    roots = np.roots(values[::-1])
    roots = roots[(roots.imag == 0) & (roots.real > 0)].real
    return sorted(float(rate) for rate in 1.0 / roots - 1.0)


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
