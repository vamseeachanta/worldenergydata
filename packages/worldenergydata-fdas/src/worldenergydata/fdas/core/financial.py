"""
FDAS Financial Calculations Module

Provides Excel-compatible NPV and MIRR calculations for deepwater field development
economic analysis. All functions maintain compatibility with the original FDAS
algorithms while adding comprehensive type hints, validation, and testing support.

Author: WorldEnergyData Team
Date: 2025-10-03
Source: Ported from FDAS generate_financial_summary.py
"""

import math
from dataclasses import dataclass
from numbers import Real
from typing import Optional, Tuple

import numpy as np

from worldenergydata.common.finance import (
    internal_rate_of_return,
    internal_rates_of_return,
    net_present_value,
    select_internal_rate,
)


class FinancialCalculationError(Exception):
    """Raised when financial calculations cannot be completed"""

    pass


class PaybackNotApplicable(FinancialCalculationError):
    """Raised when the cumulative cash flow is never below zero: nothing to recover."""


@dataclass(frozen=True)
class PaybackResult:
    """Payback of a cash-flow stream, with what happens after it (PRO-142).

    ``status`` is ``"reached"``, ``"not_reached"`` (``years`` is +inf) or
    ``"not_applicable"`` (no investment: ``periods`` and ``years`` are None).
    ``falls_below_zero_again_at`` is the first period after the payback at which
    the cumulative cash flow is negative again, or None.
    """

    status: str
    periods: int | None
    years: float | None
    falls_below_zero_again_at: int | None
    note: str


def _require_finite_cashflows(cashflows) -> np.ndarray:
    """Refuse a cashflow that is not a finite real number.

    Booleans, masked entries, text, complex, date and time values are refused,
    not converted (#2651). A missing (NaN) or infinite entry is refused because
    the Excel-style trimming and the sign masks would otherwise drop it, so a
    missing month would act as a zero month.
    """
    if np.ma.is_masked(cashflows):
        index = int(np.flatnonzero(np.ma.getmaskarray(cashflows))[0])
        raise FinancialCalculationError(f"cashflows[{index}] is masked (missing)")
    if isinstance(cashflows, np.ndarray) and cashflows.dtype.kind in "iuf":
        array = np.asarray(cashflows, dtype=float)
    else:
        # A list keeps each entry's own type here; np.asarray would turn True into 1.
        raw = np.asarray(cashflows, dtype=object)
        for index, value in enumerate(raw.flat):
            if isinstance(value, (bool, np.bool_)) or not isinstance(value, Real):
                where = "cashflows" if raw.ndim == 0 else f"cashflows[{index}]"
                raise FinancialCalculationError(
                    f"{where} must be a real number, got {value!r}"
                )
        try:
            array = raw.astype(float)
        except OverflowError as exc:
            raise FinancialCalculationError(f"cashflows too large: {exc}") from exc
    if not np.all(np.isfinite(array)):
        index = int(np.flatnonzero(~np.isfinite(array))[0])
        # The flat index: a 0-d or a 2-D input has no entry at array[index].
        where = "cashflows" if array.ndim == 0 else f"cashflows[{index}]"
        raise FinancialCalculationError(
            f"{where} must be finite, got {array.flat[index]}"
        )
    if array.ndim == 0:
        raise FinancialCalculationError(
            f"cashflows must be a sequence of cash flows, got the scalar {array.item()}"
        )
    return array


def excel_like_mirr(
    cashflows: np.ndarray,
    discount_rate_annual: float,
    reinvestment_rate_annual: Optional[float] = None,
    period: str = "monthly",
) -> Tuple[float, float]:
    """
    Calculate Modified Internal Rate of Return using Excel-compatible methodology.

    This function replicates Excel's MIRR calculation, which differs from numpy-financial
    in that it trims the cashflow array to first and last non-zero values before
    calculating returns. This ensures consistency with industry standard tools.

    Args:
        cashflows: Array of periodic cashflows (typically monthly)
        discount_rate_annual: Annual discount rate (e.g., 0.10 for 10%)
        reinvestment_rate_annual: Annual reinvestment rate (defaults to discount_rate)
        period: Cashflow interval, 'monthly' (default) or 'annual'. The annual
            rates are converted to the period rate the same way ``calculate_npv``
            converts them.

    Returns:
        Tuple of (period_mirr, annual_mirr). For monthly cashflows the first value
        is the monthly MIRR; for annual cashflows both values are the annual MIRR.

    Raises:
        FinancialCalculationError: If cashflows are invalid or calculation fails

    Examples:
        >>> cf = np.array([-1000, 100, 200, 300, 400, 500])
        >>> mirr_m, mirr_a = excel_like_mirr(cf, 0.10)
        >>> print(f"Annual MIRR: {mirr_a:.2%}")
        Annual MIRR: 171.46%

    Notes:
        - Cashflows are trimmed to first/last non-zero values
        - Requires both positive and negative cashflows
        - Uses monthly compounding for monthly cashflows
        - Annual MIRR = (1 + monthly_MIRR)^12 - 1 for monthly cashflows; annual
          cashflows are not compounded again (#2373)
    """
    # Input validation
    cashflows = _require_finite_cashflows(cashflows)
    if len(cashflows) == 0:
        raise FinancialCalculationError("Cashflow array cannot be empty")

    if not (-1.0 <= discount_rate_annual <= 1.0):
        raise FinancialCalculationError(
            f"Invalid discount rate: {discount_rate_annual}. Must be between -1.0 and 1.0"
        )

    if reinvestment_rate_annual is None:
        reinvestment_rate_annual = discount_rate_annual

    if period == "monthly":
        periods_per_year = 12
    elif period == "annual":
        periods_per_year = 1
    else:
        raise FinancialCalculationError(
            f"Invalid period: {period}. Must be 'monthly' or 'annual'"
        )

    # Trim to first and last non-zero cashflow (Excel methodology)
    nonzero_indices = np.where(np.abs(cashflows) > 1e-6)[0]

    if nonzero_indices.size == 0:
        return np.nan, np.nan

    trimmed_cashflows = cashflows[nonzero_indices[0] : nonzero_indices[-1] + 1]

    # Require both positive and negative cashflows
    if not (np.any(trimmed_cashflows > 0) and np.any(trimmed_cashflows < 0)):
        return np.nan, np.nan

    # Calculate using Excel methodology
    n_periods = trimmed_cashflows.size - 1

    # Convert annual rates to the cashflow period rate
    period_discount_rate = (1.0 + discount_rate_annual) ** (1 / periods_per_year) - 1.0
    period_reinvest_rate = (1.0 + reinvestment_rate_annual) ** (
        1 / periods_per_year
    ) - 1.0

    growth_reinvest = 1.0 + period_reinvest_rate
    growth_discount = 1.0 + period_discount_rate
    if growth_reinvest <= 0.0 or growth_discount <= 0.0:
        # A -100 % rate has no logarithm; keep the direct sums for this edge.
        fv_positive = sum(
            cf * (growth_reinvest ** (n_periods - t))
            for t, cf in enumerate(trimmed_cashflows)
            if cf > 0
        )
        pv_negative = sum(
            cf / (growth_discount**t)
            for t, cf in enumerate(trimmed_cashflows)
            if cf < 0
        )
        if pv_negative >= 0 or fv_positive <= 0:
            return np.nan, np.nan
        mirr_period = (fv_positive / -pv_negative) ** (1.0 / n_periods) - 1.0
        mirr_annual = (1.0 + mirr_period) ** periods_per_year - 1.0
        return mirr_period, mirr_annual

    # Future value of positive cashflows (compounded forward at the reinvestment
    # rate) and present value of negative cashflows (discounted at the discount
    # rate), both summed in log space: (1 + r) ** t overflows a float for long
    # streams at high rates even when the MIRR itself is finite.
    t = np.arange(trimmed_cashflows.size, dtype=float)
    positive = trimmed_cashflows > 0
    negative = trimmed_cashflows < 0
    log_fv_positive = np.logaddexp.reduce(
        np.log(trimmed_cashflows[positive])
        + (n_periods - t[positive]) * np.log(growth_reinvest)
    )
    log_pv_negative = np.logaddexp.reduce(
        np.log(-trimmed_cashflows[negative]) - t[negative] * np.log(growth_discount)
    )

    # MIRR per cashflow period: (FV+ / -PV-) ** (1 / n) - 1
    log_growth = (log_fv_positive - log_pv_negative) / n_periods
    mirr_period = float(np.expm1(log_growth))

    # Annualize (compound the period rate to a year; no-op for annual input).
    # Overflow here gives inf, which callers report as not finite.
    with np.errstate(over="ignore"):
        mirr_annual = float(np.expm1(periods_per_year * log_growth))

    return mirr_period, mirr_annual


def calculate_npv(
    cashflows: np.ndarray, discount_rate_annual: float, period: str = "monthly"
) -> float:
    """
    Calculate Net Present Value of cashflow stream.

    Args:
        cashflows: Array of periodic cashflows, each a finite real number
            (a NumPy integer or float is accepted; a boolean, masked entry,
            text, complex, date or time value is refused); a single column
            of shape (n, 1) is read as one stream
        discount_rate_annual: Annual discount rate (e.g., 0.10 for 10%), a
            finite real number greater than -1.0 (not a boolean); -1.0 has no
            discount factor (#2651) and rates above 1.0 are accepted (PRO-106)
        period: Cashflow frequency ('monthly' or 'annual')

    Returns:
        Net Present Value in the same currency units as cashflows

    Raises:
        FinancialCalculationError: If any input is invalid, including a stream
            that is not one-dimensional

    Examples:
        >>> cf = np.array([-1000, 100, 200, 300, 400, 500])
        >>> npv = calculate_npv(cf, 0.10, period='monthly')
        >>> print(f"NPV: ${npv:,.2f}")
        NPV: $457.02
    """
    cashflows = _require_finite_cashflows(cashflows)
    if len(cashflows) == 0:
        raise FinancialCalculationError("Cashflow array cannot be empty")

    # PRO-106: no upper bound. An internal rate above 100 % a year is a valid
    # rate, and feeding it back must give zero present value; the former
    # limit of 1.0 refused it. At or below -100 % there is no discount factor.
    rate = discount_rate_annual
    if (
        isinstance(rate, (bool, np.bool_))
        or not isinstance(rate, Real)
        or not math.isfinite(rate)
        or not rate > -1.0
    ):
        raise FinancialCalculationError(
            f"Invalid discount rate: {rate!r}; expected a finite real number "
            "greater than -1.0"
        )

    # Convert annual rate to period rate
    if period == "monthly":
        period_rate = (1.0 + discount_rate_annual) ** (1 / 12) - 1.0
    elif period == "annual":
        period_rate = discount_rate_annual
    else:
        raise FinancialCalculationError(
            f"Invalid period: {period}. Must be 'monthly' or 'annual'"
        )

    try:
        return net_present_value(cashflows, period_rate)
    except ValueError as exc:  # e.g. a (1, n) row is not one stream
        raise FinancialCalculationError(str(exc)) from exc


def calculate_trimmed_npv(
    cashflows: np.ndarray, discount_rate_annual: float, period: str = "monthly"
) -> float:
    """
    Calculate NPV using Excel methodology (trimmed to first/last non-zero).

    This function trims the cashflow array to the first and last non-zero values
    before calculating NPV, matching Excel's approach and ensuring consistency
    with MIRR calculations.

    Args:
        cashflows: Array of periodic cashflows
        discount_rate_annual: Annual discount rate
        period: Cashflow frequency ('monthly' or 'annual')

    Returns:
        Net Present Value

    Examples:
        >>> cf = np.array([0, 0, -1000, 100, 200, 0, 0])
        >>> npv = calculate_trimmed_npv(cf, 0.10)
        # Equivalent to NPV of [-1000, 100, 200]
    """
    cashflows = _require_finite_cashflows(cashflows)
    # Trim to first and last non-zero
    nonzero_indices = np.where(np.abs(cashflows) > 1e-6)[0]

    if nonzero_indices.size == 0:
        return 0.0

    trimmed_cashflows = cashflows[nonzero_indices[0] : nonzero_indices[-1] + 1]

    return calculate_npv(trimmed_cashflows, discount_rate_annual, period)


def calculate_irr(
    cashflows: np.ndarray, period: str = "monthly"
) -> Tuple[float, float]:
    """
    Calculate Internal Rate of Return.

    Args:
        cashflows: Array of periodic cashflows
        period: Cashflow frequency ('monthly' or 'annual')

    Returns:
        Tuple of (period_irr, annual_irr)

    Raises:
        FinancialCalculationError: If no rate gives a zero NPV, or if several do
            and more or fewer than one of them is at or above zero. A stream that
            ends with an abandonment cost has a second, usually negative, rate; the
            one at or above zero is returned (#2419).

    Examples:
        >>> cf = np.array([-1000, 100, 200, 300, 400, 500])
        >>> irr_m, irr_a = calculate_irr(cf, period='monthly')
    """
    try:
        period_irr = internal_rate_of_return(cashflows)
        return period_irr, _annual_rate(period_irr, period)

    except Exception as e:
        raise FinancialCalculationError(f"IRR calculation failed: {str(e)}")


def _annual_rate(period_rate: float, period: str) -> float:
    """Compound a monthly rate to a year; an annual rate is unchanged."""
    return (1.0 + period_rate) ** 12 - 1.0 if period == "monthly" else period_rate


def payback_analysis(cashflows: np.ndarray, period: str = "monthly") -> PaybackResult:
    """Payback: the first period at which the cumulative cash flow, having been
    below zero, is back at zero or above.

    A stream whose cumulative cash flow is never below zero has nothing to pay
    back: the payback is not applicable (it is not 0). When the cumulative falls
    below zero again after the payback (for example an abandonment cost), the
    first payback is reported and the note says so (PRO-142).
    """
    flows = _require_finite_cashflows(cashflows)
    cumulative = np.cumsum(flows)
    per_year = 12.0 if period == "monthly" else 1.0
    negative = np.flatnonzero(cumulative < 0)
    if negative.size == 0:
        return PaybackResult(
            "not_applicable",
            None,
            None,
            None,
            "not applicable: the cumulative cash flow is never below zero "
            "(no investment to recover)",
        )
    first_negative = int(negative[0])
    recovered = np.flatnonzero(cumulative[first_negative:] >= 0)
    if recovered.size == 0:
        return PaybackResult(
            "not_reached",
            len(flows),
            np.inf,
            None,
            f"not reached within {len(flows)} periods",
        )
    payback = first_negative + int(recovered[0])
    years = payback / per_year
    later = np.flatnonzero(cumulative[payback:] < 0)
    if later.size:
        again = payback + int(later[0])
        note = (
            f"first payback at period {payback} ({years:g} years); the cumulative "
            f"cash flow falls below zero again at period {again}"
        )
        return PaybackResult("reached", payback, years, again, note)
    return PaybackResult(
        "reached",
        payback,
        years,
        None,
        f"payback at period {payback} ({years:g} years)",
    )


def calculate_payback_period(
    cashflows: np.ndarray, period: str = "monthly"
) -> Tuple[int, float]:
    """
    Calculate payback period (when cumulative cashflow turns positive).

    Args:
        cashflows: Array of periodic cashflows
        period: Cashflow frequency ('monthly' or 'annual')

    Returns:
        Tuple of (periods_to_payback, years_to_payback); the first payback when
        the cumulative later falls below zero again (see :func:`payback_analysis`
        for that note). ``(len(cashflows), inf)`` when never reached.

    Raises:
        PaybackNotApplicable: The cumulative cash flow is never below zero, so
            there is nothing to pay back; main returned ``(0, 0.0)`` (PRO-142).

    Examples:
        >>> cf = np.array([-1000, 100, 200, 300, 400, 500])
        >>> periods, years = calculate_payback_period(cf, 'monthly')
        >>> print(f"Payback: {years:.1f} years")
    """
    result = payback_analysis(cashflows, period)
    if result.status == "not_applicable":
        raise PaybackNotApplicable(result.note)
    return result.periods, result.years


def validate_cashflow_stream(cashflows: np.ndarray) -> dict:
    """
    Validate cashflow stream and return diagnostic information.

    Args:
        cashflows: Array of cashflows to validate

    Returns:
        Dictionary with validation results and diagnostics

    Examples:
        >>> cf = np.array([-1000, 100, 200, 0, 0, 300])
        >>> info = validate_cashflow_stream(cf)
        >>> print(info['has_both_signs'])
        True
    """
    if len(cashflows) == 0:
        return {
            "length": 0,
            "has_values": False,
            "has_nonzero": False,
            "has_positive": False,
            "has_negative": False,
            "has_both_signs": False,
            "sum": 0.0,
            "mean": 0.0,
            "std": 0.0,
            "min": 0.0,
            "max": 0.0,
            "missing_count": 0,
            "first_nonzero_index": None,
            "last_nonzero_index": None,
        }

    cashflows = np.asarray(cashflows, dtype=float)
    # A missing (NaN) entry is not a zero: it counts as an entry when the
    # stream is trimmed, and the summary statistics stay NaN.
    entries = ~(np.abs(cashflows) <= 1e-6)
    has_nonzero = bool(np.any(entries))
    has_positive = bool(np.any(cashflows > 0))
    has_negative = bool(np.any(cashflows < 0))

    return {
        "length": len(cashflows),
        "has_values": True,
        "has_nonzero": has_nonzero,
        "has_positive": has_positive,
        "has_negative": has_negative,
        "has_both_signs": has_positive and has_negative,
        "sum": float(np.sum(cashflows)),
        "mean": float(np.mean(cashflows)),
        "std": float(np.std(cashflows)),
        "min": float(np.min(cashflows)),
        "max": float(np.max(cashflows)),
        "missing_count": int(np.count_nonzero(~np.isfinite(cashflows))),
        "first_nonzero_index": (
            int(np.flatnonzero(entries)[0]) if has_nonzero else None
        ),
        "last_nonzero_index": (
            int(np.flatnonzero(entries)[-1]) if has_nonzero else None
        ),
    }


# Module-level convenience function
def calculate_all_metrics(
    cashflows: np.ndarray, discount_rate_annual: float = 0.10, period: str = "monthly"
) -> dict:
    """
    Calculate all financial metrics for a cashflow stream.

    Args:
        cashflows: Array of periodic cashflows
        discount_rate_annual: Annual discount rate (default 10%)
        period: Cashflow frequency ('monthly' or 'annual')

    Returns:
        Dictionary with all calculated metrics. ``mirr_annual`` is the MIRR per
        year for either period; ``mirr_monthly`` is the monthly MIRR for monthly
        cashflows and ``None`` for annual cashflows. NPV is referred to the date
        of the first cashflow (t = 0, undiscounted). ``irr_other_annual`` lists the
        other rates per year that also give a zero NPV; it is empty for a stream
        with one IRR.

    Examples:
        >>> cf = np.array([-1000, 100, 200, 300, 400, 500])
        >>> metrics = calculate_all_metrics(cf, 0.10)
        >>> print(f"NPV: ${metrics['npv']:,.2f}")
        >>> print(f"MIRR: {metrics['mirr_annual']:.2%}")
    """
    results = {
        "period": period,
        "discount_rate_annual": discount_rate_annual,
    }

    # Validation
    validation = validate_cashflow_stream(cashflows)
    results["validation"] = validation

    # NPV
    try:
        results["npv"] = calculate_npv(cashflows, discount_rate_annual, period)
        results["npv_trimmed"] = calculate_trimmed_npv(
            cashflows, discount_rate_annual, period
        )
    except Exception as e:
        results["npv"] = None
        results["npv_trimmed"] = None
        results["npv_error"] = str(e)

    # MIRR
    try:
        mirr_p, mirr_a = excel_like_mirr(cashflows, discount_rate_annual, period=period)
        # mirr_monthly is None for annual cashflows: there is no monthly rate.
        results["mirr_monthly"] = mirr_p if period == "monthly" else None
        results["mirr_annual"] = mirr_a
    except Exception as e:
        results["mirr_monthly"] = None
        results["mirr_annual"] = None
        results["mirr_error"] = str(e)

    # IRR
    try:
        irr_p, others = select_internal_rate(internal_rates_of_return(cashflows))
        results["irr_period"] = irr_p
        results["irr_annual"] = _annual_rate(irr_p, period)
        results["irr_other_annual"] = [_annual_rate(rate, period) for rate in others]
    except Exception as e:
        results["irr_period"] = None
        results["irr_annual"] = None
        results["irr_other_annual"] = []
        results["irr_error"] = f"IRR calculation failed: {e}"

    # Payback: "not applicable" with no investment, never 0; a later dip below
    # zero is stated in payback_note (PRO-142).
    try:
        payback = payback_analysis(cashflows, period)
        results["payback_periods"] = payback.periods
        results["payback_years"] = payback.years
        results["payback_status"] = payback.status
        results["payback_note"] = payback.note
        results["payback_falls_below_zero_again_at"] = payback.falls_below_zero_again_at
    except Exception as e:
        results["payback_periods"] = None
        results["payback_years"] = None
        results["payback_status"] = "not_evaluated"
        results["payback_error"] = str(e)

    return results
