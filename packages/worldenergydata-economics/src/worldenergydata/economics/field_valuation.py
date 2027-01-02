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

import math
from dataclasses import dataclass
from numbers import Real

import numpy as np
from scipy.optimize import brentq, least_squares

from worldenergydata.common.decline import hyperbolic_rate

DAYS_PER_YEAR = 365.0


def _require(
    name: str, value: float, minimum=0.0, *, upper=math.inf, whole=False
) -> float | int:
    """Return a finite real as a float, or an exact integer for whole years."""
    if isinstance(value, np.ndarray) and value.ndim == 0 and value.dtype.kind in "iuf":
        value = value[()]
    if not isinstance(value, Real) or isinstance(value, (bool, np.timedelta64)):
        raise ValueError(f"{name} must be a real number")
    try:
        number = float(value)
    except OverflowError:
        raise ValueError(f"{name} is too large for a float") from None
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite, got {number}")
    if number < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    if whole:
        if value != int(number):
            raise ValueError(f"{name} must be a whole number of years")
        return int(number)
    if not math.isclose(number, upper, rel_tol=1e-9) and number > upper:
        raise ValueError(f"{name} must be at most {upper}")
    return min(number, float(upper))


def _require_finite_array(name: str, values, *, annual=False) -> np.ndarray:
    """Return finite real entries as floats, one per year for annual inputs."""
    # np.asarray drops a mask, so a masked year would count as its stored data.
    if np.ma.is_masked(values):
        index = int(np.flatnonzero(np.ma.getmaskarray(values))[0])
        where = name if np.ndim(values) == 0 else f"{name}[{index}]"
        raise ValueError(f"{where} is masked (missing)")
    # Preserve mixed-list types until checked: [True, 2] would become [1, 2].
    raw = values if isinstance(values, np.ndarray) else np.asarray(values, dtype=object)
    if raw.dtype.kind == "O":
        array = np.empty(raw.shape)
        for index, entry in enumerate(raw.flat):
            where = name if raw.ndim == 0 else f"{name}[{index}]"
            value = np.nan if entry is None else entry
            array.flat[index] = _require(where, value, -math.inf)
    elif raw.dtype.kind in "iuf":
        array = np.asarray(raw, dtype=float)
    else:
        raise ValueError(f"{name} must contain real numbers")
    if not np.all(np.isfinite(array)):
        index = int(np.flatnonzero(~np.isfinite(array))[0])
        # The flat index: a 0-d input (None, a NaN) or a 2-D one has no
        # entry at array[index].
        where = name if array.ndim == 0 else f"{name}[{index}]"
        raise ValueError(f"{where} must be finite, got {array.flat[index]}")
    if annual and array.ndim != 1:
        raise ValueError(f"{name} must have one entry per year")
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
    time = _require_finite_array("time", time)
    # Arps exponents and declines are not signed; a negative b reaches zero
    # rate in finite time, and a NaN terminal decline would skip the switch.
    initial_rate = _require("initial_rate", initial_rate)
    nominal_decline = _require("nominal_decline", nominal_decline)
    b = _require("b", b)
    terminal_decline = _require("terminal_decline", terminal_decline)
    if b <= 0 or terminal_decline <= 0 or nominal_decline == 0:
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
    start = _require("start", start)
    n_years = _require("n_years", n_years, minimum=1, whole=True)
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
    first_year_rate = _require("first_year_rate", first_year_rate)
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
    # Year i reads existing[i + 1], limit[i] and response up to index n - 1.
    if existing.ndim != 1:
        raise ValueError(
            f"existing must be one value per year, got shape {existing.shape}"
        )
    n = len(existing)
    if limit.shape != (n,):
        raise ValueError(
            f"max_wells_per_year must have {n} entries, one per year, got shape {limit.shape}"
        )
    if response.ndim != 1 or (n > 1 and len(response) < n):
        raise ValueError(
            f"response must have at least {n} entries, got shape {response.shape}"
        )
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
    recoverable = _require("recoverable", recoverable)
    plateau_rate = _require("plateau_rate", plateau_rate)
    decline = _require("decline", decline)
    n_years = _require("n_years", n_years, minimum=2, whole=True)
    first_year_fraction = _require("first_year_fraction", first_year_fraction, upper=1)
    ramp_fraction = _require("ramp_fraction", ramp_fraction, upper=1)
    if recoverable == 0:
        return np.zeros(n_years)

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
    capacity = volume(float(n_years))
    if capacity < recoverable:
        if math.isclose(capacity, recoverable, rel_tol=1e-9):
            return profile(float(n_years))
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
    capex = _require_finite_array("capex", capex, annual=True)
    expensed_fraction = _require("expensed_fraction", expensed_fraction, upper=1)
    amortisation_years = _require(
        "amortisation_years", amortisation_years, minimum=1, whole=True
    )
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
        _require_finite_array(name, x, annual=True)
        for name, x in (
            ("revenue", revenue),
            ("opex", opex),
            ("capex", capex),
            ("abandonment", abandonment),
        )
    )
    tax_rate = _require("tax_rate", tax_rate, upper=1)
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
    """Discount finite flows at first_year_offset + i + 0.5, with rate > -1.

    The finite offset may be negative. Discount or sum overflow raises ValueError.
    """
    cash_flow = _require_finite_array("cash_flow", cash_flow, annual=True)
    rate = _require("rate", rate, -math.inf)
    offset = _require("first_year_offset", first_year_offset, -math.inf)
    if rate <= -1.0:
        raise ValueError("rate must be greater than -1")
    years = offset + np.arange(len(cash_flow), dtype=float) + 0.5
    try:
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            return float(np.sum(cash_flow / (1.0 + rate) ** years))
    except FloatingPointError:
        raise ValueError(
            "cash_flow cannot be discounted at this rate and first_year_offset"
        ) from None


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


def payback_years(cash_flow) -> float | None:
    """Undiscounted payback: years from the start of year 0 to recover the spend.

    Each year's flow is taken as spread evenly over that year, so the
    recovery year is interpolated linearly: payback is ``k + (-C[k-1]) /
    cash_flow[k]`` where ``C`` is the cumulative flow and year ``k`` is the
    first year whose end cumulative is not negative after a negative one.
    This is the first recovery: late spend such as abandonment can turn the
    cumulative negative again, which this figure does not show. No
    discounting is applied.

    Returns 0.0 when the cumulative is never negative, and None when the
    stream is empty or all zero, or the spend is not recovered by its end.
    """
    flows = _require_finite_array("cash_flow", cash_flow)
    if flows.ndim != 1:
        raise ValueError(
            f"cash_flow must hold one year per entry (1-D), got {flows.ndim}-D"
        )
    if not np.any(flows):
        return None
    cumulative = np.cumsum(flows)
    if not np.any(cumulative < 0):
        return 0.0
    first_negative = int(np.flatnonzero(cumulative < 0)[0])
    later = np.flatnonzero(cumulative[first_negative:] >= 0)
    if not len(later):
        return None
    k = first_negative + int(later[0])
    return float(k + (-cumulative[k - 1]) / flows[k])
