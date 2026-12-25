"""
ABOUTME: Field-level decline fitting, production profiles and after-tax NPV.
ABOUTME: Generic building blocks; study assumptions live with each study.

Conventions
-----------
* Time is in years, rates in barrels per day, money in USD million.
* Annual cash flows are discounted from mid-year to the valuation date.
* Rate equations come from :mod:`worldenergydata.common.decline` (Arps).
"""

from __future__ import annotations

from dataclasses import dataclass
from numbers import Real

import numpy as np
from scipy.optimize import brentq, least_squares

from worldenergydata.common.decline import hyperbolic_rate

DAYS_PER_YEAR = 365.0


# numbers.Real accepts these, but they are not amounts: True would count as 1.
_NOT_AMOUNTS = (bool, np.bool_, np.timedelta64)


def _unwrap_zero_d(value):
    """Return the scalar inside a 0-d unmasked integer or float array, as
    ``np.where`` returns; return any other value unchanged for the type check."""
    if (
        isinstance(value, np.ndarray)
        and value.ndim == 0
        and value.dtype.kind in "iuf"
        and not np.ma.is_masked(value)
    ):
        return value[()]  # the scalar itself; .item() would round a longdouble
    return value


def _require(name: str, value: float, minimum: float = 0.0) -> None:
    """Refuse a non-real, missing (NaN) or infinite value, or one below *minimum*.

    Accepted: a ``numbers.Real`` (int, float, Fraction, NumPy integer or float)
    or a 0-d unmasked integer or float array, as ``np.where`` returns. Refused:
    booleans, timedeltas, text, None, complex, dates, masked entries, arrays
    with more than one dimension, and a value no float can hold (``10**400``).
    Only the check accepts a ``Fraction``: some callers then compute with it
    as given and return an object array, or raise TypeError (``range``).
    """
    value = _unwrap_zero_d(value)
    if isinstance(value, _NOT_AMOUNTS) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a real number, got {value!r}")
    try:
        number = float(value)  # a Fraction or a huge int has no np.isfinite
    except OverflowError:
        raise ValueError(f"{name} is too large for a float") from None
    if not (np.isfinite(number) and number >= minimum):
        raise ValueError(f"{name} must be finite and at least {minimum}, got {value}")


def _require_finite_array(name: str, values) -> np.ndarray:
    """Return *values* as floats; refuse a masked, non-real, NaN or infinite entry."""
    if np.ma.is_masked(values):
        index = int(np.flatnonzero(np.ma.getmaskarray(values))[0])
        raise ValueError(f"{name}[{index}] is masked, so the entry is missing")
    if not isinstance(values, np.ndarray) or values.dtype.kind == "O":
        # A list keeps each entry's own type; asarray would turn True into 1.0.
        for index, entry in enumerate(np.asarray(values, dtype=object).ravel()):
            entry = _unwrap_zero_d(entry)  # a list of np.where results
            if entry is not None and (
                isinstance(entry, _NOT_AMOUNTS) or not isinstance(entry, Real)
            ):
                raise ValueError(
                    f"{name}[{index}] must be a real number, got {entry!r}"
                )
    elif values.dtype.kind not in "iuf":  # bool, complex, text, dates, timedeltas
        raise ValueError(f"{name} must hold real numbers, got dtype {values.dtype}")
    array = np.asarray(values, dtype=float)  # None becomes NaN, refused below
    if not np.all(np.isfinite(array)):
        index = int(np.flatnonzero(~np.isfinite(array))[0])
        # The flat index: a 0-d input (None, a NaN) or a 2-D one has no
        # entry at array[index].
        where = name if array.ndim == 0 else f"{name}[{index}]"
        raise ValueError(f"{where} must be finite, got {array.flat[index]}")
    return array


@dataclass(frozen=True)
class DeclineFit:
    """Arps parameters for a rate normalised to 1.0 at time zero."""

    nominal_decline: float  # 1/year at time zero
    b: float
    rms_log_error: float
    n_points: int
    robust_cost: float = 0.0  # soft-L1 objective, comparable between b values


def fit_normalised_decline(
    time,
    ratio,
    b: float | None = None,
    b_bounds: tuple[float, float] = (0.0, 1.0),
) -> DeclineFit:
    """Fit ln(ratio) = ln(Arps(t)) with a robust (soft-L1) loss.

    *ratio* is rate divided by the rate at time zero. Non-positive ratios
    (shut-in months) carry no decline information and are excluded. Pass *b*
    to hold the exponent fixed.
    """
    time = np.asarray(time, dtype=float)
    ratio = np.asarray(ratio, dtype=float)
    keep = (ratio > 0) & np.isfinite(ratio) & (time >= 0)
    time, observed = time[keep], np.log(ratio[keep])
    if len(time) < 3:
        raise ValueError("at least three producing points are needed for a fit")

    def residual(params):
        exponent = params[1] if b is None else b
        return observed - np.log(hyperbolic_rate(time, 1.0, params[0], exponent))

    if b is None:
        start, bounds = (
            [0.12, np.mean(b_bounds)],
            (
                [1e-4, b_bounds[0]],
                [3.0, b_bounds[1]],
            ),
        )
    else:
        start, bounds = [0.12], ([1e-4], [3.0])
    result = least_squares(residual, start, bounds=bounds, loss="soft_l1", f_scale=0.1)
    return DeclineFit(
        nominal_decline=float(result.x[0]),
        b=float(result.x[1] if b is None else b),
        rms_log_error=float(np.sqrt(np.mean(residual(result.x) ** 2))),
        n_points=len(time),
        robust_cost=float(result.cost),
    )


def modified_hyperbolic_rate(
    time,
    initial_rate: float,
    nominal_decline: float,
    b: float,
    terminal_decline: float = 0.0,
):
    """Arps hyperbolic that turns exponential once decline falls to *terminal_decline*.

    The switch keeps long b > 0 tails from adding volume no data supports. If
    the initial decline is already below the terminal value, it is kept.
    """
    time = np.asarray(time, dtype=float)
    # Arps exponents and declines are not signed; a negative b reaches zero
    # rate in finite time, and a NaN terminal decline would skip the switch.
    _require("initial_rate", initial_rate)
    _require("nominal_decline", nominal_decline)
    _require("b", b)
    _require("terminal_decline", terminal_decline)
    if b <= 0 or terminal_decline <= 0:
        return hyperbolic_rate(time, initial_rate, nominal_decline, b)
    floor = min(terminal_decline, nominal_decline)
    switch = (nominal_decline / floor - 1.0) / (b * nominal_decline)
    at_switch = hyperbolic_rate(switch, initial_rate, nominal_decline, b)
    early = hyperbolic_rate(np.minimum(time, switch), initial_rate, nominal_decline, b)
    return np.where(
        time <= switch,
        early,
        at_switch * np.exp(-floor * np.maximum(time - switch, 0.0)),
    )


def annual_average_rates(
    initial_rate: float,
    nominal_decline: float,
    b: float,
    start: float,
    n_years: int,
    terminal_decline: float = 0.0,
) -> np.ndarray:
    """Average rate in each of *n_years*, the first beginning at time *start*."""
    # A start before the first production is outside the decline curve.
    _require("start", start)
    _require("n_years", n_years, minimum=1)
    steps = 24
    offsets = (np.arange(steps) + 0.5) / steps
    times = start + np.arange(n_years)[:, None] + offsets[None, :]
    return modified_hyperbolic_rate(
        times, initial_rate, nominal_decline, b, terminal_decline
    ).mean(axis=1)


def single_well_response(
    first_year_rate: float,
    decline: float,
    b: float,
    n_years: int,
    terminal_decline: float = 0.0,
):
    """Calendar-year average rates of one well started, on average, mid-year.

    *first_year_rate* is the average over the well's first twelve months, half
    of which falls in the calendar year it starts.
    """
    _require("first_year_rate", first_year_rate)
    raw = annual_average_rates(1.0, decline, b, 0.0, n_years, terminal_decline)
    well = first_year_rate * raw / raw[0]
    return 0.5 * (well + np.concatenate([[0.0], well[:-1]]))


def programme_rate(wells_per_year, response) -> np.ndarray:
    """Total annual rate of a programme, given one well's *response*."""
    # A missing year of wells or of response must not count as none.
    wells = _require_finite_array("wells_per_year", wells_per_year)
    response = _require_finite_array("response", response)
    if np.any(wells < 0):
        raise ValueError("wells_per_year must not be negative")
    return np.convolve(wells, response)[: len(wells)]


def decline_offset_programme(
    existing, ceiling: float, max_wells_per_year, response
) -> np.ndarray:
    """Wells per year needed to hold *ceiling*, capped at *max_wells_per_year*.

    Wells drilled in year i are sized on year i + 1, their first full year,
    assuming the next year's wells come at the same pace. That holds a hub
    level to within about one percent instead of growing it.
    """
    existing = _require_finite_array("existing", existing)
    limit = _require_finite_array("max_wells_per_year", max_wells_per_year)
    response = _require_finite_array("response", response)
    _require("ceiling", ceiling)
    n = len(existing)
    wells = np.zeros(n)
    for i in range(n - 1):
        committed = sum(wells[j] * response[i + 1 - j] for j in range(i))
        wells[i] = np.clip(
            (ceiling - existing[i + 1] - committed) / (response[0] + response[1]),
            0.0,
            limit[i],
        )
    return wells


def ramp_plateau_decline(
    recoverable: float,
    plateau_rate: float,
    first_year_fraction: float,
    ramp_fraction: float,
    decline: float,
    n_years: int,
) -> np.ndarray:
    """Annual average rates for a new hub that recover exactly *recoverable*.

    Year one runs at ``first_year_fraction * ramp_fraction`` of plateau, year
    two at the mean of ramp and plateau. The plateau then holds for as long as
    the volume allows and is followed by exponential decline. If the volume is
    too small for any plateau, the whole profile is scaled down.
    """
    _require("recoverable", recoverable)
    _require("plateau_rate", plateau_rate)
    _require("decline", decline)
    _require("n_years", n_years, minimum=2)
    for name, value in (
        ("first_year_fraction", first_year_fraction),
        ("ramp_fraction", ramp_fraction),
    ):
        _require(name, value)
        if value > 1.0:
            raise ValueError(f"{name} must be at most 1, got {value}")

    def profile(plateau_years: float) -> np.ndarray:
        head = [first_year_fraction * ramp_fraction, 0.5 * (ramp_fraction + 1.0)]
        steps = 48
        t = (np.arange((n_years - 2) * steps) + 0.5) / steps
        tail = np.where(
            t < plateau_years,
            1.0,
            np.exp(-decline * np.maximum(t - plateau_years, 0.0)),
        )
        return plateau_rate * np.concatenate(
            [head, tail.reshape(-1, steps).mean(axis=1)]
        )

    def volume(plateau_years: float) -> float:
        return float(profile(plateau_years).sum() * DAYS_PER_YEAR)

    if volume(0.0) >= recoverable:
        return profile(0.0) * recoverable / volume(0.0)
    if volume(float(n_years)) < recoverable:
        raise ValueError("recoverable volume cannot be produced within n_years")
    return profile(
        brentq(lambda years: volume(years) - recoverable, 0.0, float(n_years))
    )


def tax_deductions(
    capex, expensed_fraction: float, amortisation_years: int
) -> np.ndarray:
    """Deduct part of capex at once and the rest straight-line from that year.

    Balances still open at the end of the horizon are deducted in the last year.
    """
    capex = _require_finite_array("capex", capex)
    _require("expensed_fraction", expensed_fraction)
    if expensed_fraction > 1.0:
        raise ValueError(
            f"expensed_fraction must be at most 1, got {expensed_fraction}"
        )
    # Fewer than one year would deduct nothing of the capitalised part.
    _require("amortisation_years", amortisation_years, minimum=1)
    out = capex * expensed_fraction
    for i, value in enumerate(capex * (1.0 - expensed_fraction)):
        for k in range(amortisation_years):
            out[min(i + k, len(capex) - 1)] += value / amortisation_years
    return out


@dataclass(frozen=True)
class CashFlow:
    """Annual after-tax cash flow, all USD million, owner's net share."""

    revenue: np.ndarray
    opex: np.ndarray
    capex: np.ndarray
    abandonment: np.ndarray
    tax: np.ndarray

    @property
    def net(self) -> np.ndarray:
        return self.revenue - self.opex - self.capex - self.abandonment - self.tax


def after_tax_cash_flow(
    revenue,
    opex,
    capex,
    abandonment,
    tax_rate: float,
    expensed_fraction: float = 1.0,
    amortisation_years: int = 5,
) -> CashFlow:
    """Apply income tax with losses used as they arise.

    Negative tax is allowed: the owner is assumed to have other taxable income
    in the same country. That is an assumption of the caller's case.
    """
    # A missing year must not be taxed as a zero; a rate outside 0 to 1
    # reverses or exceeds the taxable amount.
    revenue, opex, capex, abandonment = (
        _require_finite_array(name, x)
        for name, x in (
            ("revenue", revenue),
            ("opex", opex),
            ("capex", capex),
            ("abandonment", abandonment),
        )
    )
    _require("tax_rate", tax_rate)
    if tax_rate > 1.0:
        raise ValueError(f"tax_rate must be at most 1, got {tax_rate}")
    taxable = (
        revenue
        - opex
        - abandonment
        - tax_deductions(capex, expensed_fraction, amortisation_years)
    )
    return CashFlow(revenue, opex, capex, abandonment, tax_rate * taxable)


def economic_life(revenue, opex) -> int:
    """Number of leading years before operating cash flow first turns negative for good."""
    # A missing year is not a loss-making year: refuse it instead of ending
    # the life there.
    margin = _require_finite_array("revenue", revenue) - _require_finite_array(
        "opex", opex
    )
    positive = np.flatnonzero(margin > 0)
    return int(positive[-1] + 1) if len(positive) else 0


def mid_year_npv(cash_flow, rate: float, first_year_offset: float = 0.0) -> float:
    """Present value with flow *i* received at ``first_year_offset + i + 0.5``.

    *cash_flow* is one finite real amount per year (a 1-D sequence; a missing
    year is refused, not counted as zero). *rate* is a finite real above -1.
    *first_year_offset* is a finite real of either sign, in years.
    """
    cash_flow = _require_finite_array("cash_flow", cash_flow)
    if cash_flow.ndim != 1:
        raise ValueError(f"cash_flow must be one-dimensional, got {cash_flow.shape}")
    _require("rate", rate, minimum=-np.inf)
    if rate <= -1.0:
        raise ValueError("rate must be greater than -1")
    _require("first_year_offset", first_year_offset, minimum=-np.inf)
    return float(
        np.sum(
            cash_flow
            / (1.0 + rate) ** (first_year_offset + np.arange(len(cash_flow)) + 0.5)
        )
    )


def internal_rate_of_return(
    cash_flow, low: float = 0.0, high: float = 5.0
) -> float | None:
    """IRR of a spend-then-earn stream, or None if NPV keeps its sign on [low, high].

    The search starts at zero because late abandonment spend creates a second,
    meaningless root at strongly negative rates. An empty or all-zero stream
    has NPV 0 at every rate, so no rate is its IRR and the answer is None.
    """
    if mid_year_npv(cash_flow, low) * mid_year_npv(cash_flow, high) > 0:
        return None
    if not np.any(np.asarray(cash_flow, dtype=float)):
        return None
    return float(brentq(lambda r: mid_year_npv(cash_flow, r), low, high))
