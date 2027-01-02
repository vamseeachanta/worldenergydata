"""
ABOUTME: Which input moves the after-tax value of a field case most.
ABOUTME: Ranked swings, break-even per input and adverse pairs, on field_valuation.

The value of a case is the after-tax NPV of :mod:`field_valuation`, unchanged:
revenue is production times price, income tax with losses used as they arise
(negative tax allowed), capex deducted in part at once and the rest
straight-line, and each annual flow discounted from mid-year. This is the
engine of the Deckhand tool ``after_tax_field_value`` (aceengineer-website#819);
this module is the engine of ``field_economics_drivers`` (#828).

Drivers
-------
* ``price``, ``production``, ``opex``, ``capex``, ``abandonment``: a factor on
  the whole profile (1.0 is the base case).
* ``tax_rate`` and ``discount_rate``: the value itself, a fraction.

Limits
------
* One driver moves at a time (two in :attr:`DriversResult.negative_pairs`);
  correlations between drivers are not modelled.
* A pair is tried at all four combinations of its two drivers' ends and
  keeps the lowest negative NPV, because one driver's worse end can depend
  on the other's value. Pairs containing a driver that alone turns the NPV
  negative at either end are left out. These tests do not search for an
  interior minimum of NPV between the discount-rate ends.
* Whether an end or a pair of ends turns the NPV negative is decided in
  exact rational arithmetic from the decimal inputs, so an end that lands
  exactly on its break-even (NPV 0) is not negative. The NPV reported for a
  pair is the floating-point one.
* Scaling production keeps opex, capex and abandonment fixed: no cost per
  barrel is implied.
* The NPV is affine in each profile factor and in the tax rate. Using the
  decimal inputs, we check the slope and root bounds exactly before rounding
  to float. A flat NPV has no unique break-even, even if it is zero.
* For discount rates, each input's decimal representation determines the
  exact polynomial. Distinct real roots on 0 % to 500 % are isolated before
  rounding to floats. A repeated root counts once. Only a single distinct
  root gives a break-even. An all-zero flow has no isolated roots.
* Input precision already lost before the call cannot be recovered. The
  floating-point NPV at a returned rate may differ slightly from zero.
* The equal-step high end of ``tax_rate`` is capped at 1 (100 %).

Accepted inputs
---------------
* ``discount_rate_roots`` takes a nonempty, one-dimensional sequence or
  array of finite annual cash flows. Both signs and zero are allowed.
* ``field_npv`` and ``value_drivers`` require a ``FieldCase``. Each profile is
  a one-dimensional sequence or array of at least one year, the
  same length for all five, each entry a finite real number at least 0.
* ``tax_rate``, ``expensed_fraction``: finite real numbers from 0 to 1.
  ``amortisation_years``: an integer at least 1. ``discount_rate`` and
  ``first_year_offset``: finite real numbers at least 0.
* ``step``: a finite real number strictly between 0 and 1. ``ranges``: None
  or a mapping of a driver name to a (low, high) pair of finite real numbers
  at least 0, low below high (``tax_rate`` at most 1).
* Python and NumPy integers and floats are real numbers here. None, NaN,
  infinity, masked entries, booleans (NumPy too), complex, datetime,
  timedelta (``np.timedelta64`` too) and text are refused: a missing value
  (None, NaN, masked) or an out-of-domain one with ``ValueError``, a value
  of another type with ``TypeError``, each naming the input.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from itertools import combinations

import numpy as np
from sympy import QQ, Poly, Rational, Symbol

from worldenergydata.economics.field_valuation import (
    _require,
    _require_finite_array,
    after_tax_cash_flow,
    mid_year_npv,
)

PROFILE_DRIVERS = ("price", "production", "opex", "capex", "abandonment")
SCALAR_DRIVERS = ("tax_rate", "discount_rate")
DRIVERS = PROFILE_DRIVERS + SCALAR_DRIVERS

# A real number here is a Python or NumPy integer or float. NumPy makes
# np.timedelta64 a subclass of np.signedinteger, so it is excluded by name,
# as are booleans (bool is an int; np.bool_ is not, but is refused alike).
_REAL = (int, float, np.integer, np.floating)
_NOT_REAL = (bool, np.bool_, np.timedelta64)
_INTEGER = (int, np.integer)

# Discount-rate search interval, the same as internal_rate_of_return.
RATE_LOW, RATE_HIGH = 0, 5

_FIELD = {
    "production": "production_mmbbl",
    "price": "price_usd_per_bbl",
    "opex": "opex_usd_million",
    "capex": "capex_usd_million",
    "abandonment": "abandonment_usd_million",
}


@dataclass(frozen=True)
class FieldCase:
    """Annual inputs of one field, money in USD million, rates as fractions."""

    production_mmbbl: tuple
    price_usd_per_bbl: tuple
    opex_usd_million: tuple
    capex_usd_million: tuple
    abandonment_usd_million: tuple
    tax_rate: float
    expensed_fraction: float
    amortisation_years: int
    discount_rate: float
    first_year_offset: float = 0.0


@dataclass(frozen=True)
class DriverSwing:
    """NPV at the low and high input of one driver, the others at base."""

    driver: str
    low_input: float
    high_input: float
    npv_low_usd_million: float
    npv_high_usd_million: float

    @property
    def swing_usd_million(self) -> float:
        return abs(self.npv_high_usd_million - self.npv_low_usd_million)


@dataclass(frozen=True)
class NegativePair:
    """Two drivers at the ends that together give the lowest negative NPV."""

    first: str
    second: str
    first_value: float
    second_value: float
    npv_usd_million: float


@dataclass(frozen=True)
class DriversResult:
    base_npv_usd_million: float
    equal_step: list  # DriverSwing for every driver, largest swing first
    user_range: list  # DriverSwing for each driver the user gave, largest first
    break_even: dict  # driver -> input at NPV 0, or None if no single one
    negative_pairs: list  # NegativePair, lowest NPV first
    single_negative: list  # drivers that alone, at either end, give NPV < 0
    # Distinct, isolated discount-rate roots from 0 % to 500 %, lowest first.
    # Only one distinct, isolated root gives a single break-even.
    discount_rate_roots: tuple = ()


def _profiles(profiles: Mapping) -> dict:
    """Check nonempty, equal-length annual vectors. Only cash_flow may be signed."""
    arrays = {}
    years = None
    for name, values in profiles.items():
        field = _FIELD.get(name, name)
        # Keep array masks and temporal dtypes. Boxing nanosecond dates and
        # durations can turn them into integers. Mixed lists need object dtype
        # so a boolean alongside an integer cannot silently become 0 or 1.
        entries = (
            values
            if isinstance(values, np.ndarray)
            else np.asarray(values, dtype=object)
        )
        if not np.ma.is_masked(entries):
            for index, item in enumerate(entries.flat):
                where = field if entries.ndim == 0 else f"{field}[{index}]"
                if item is None or np.ma.is_masked(item):
                    raise ValueError(f"{where} is missing")
                if isinstance(item, _NOT_REAL) or not isinstance(item, _REAL):
                    raise TypeError(
                        f"{where} must be a real number, got {type(item).__name__}"
                    )
        array = _require_finite_array(field, entries)
        if array.ndim != 1:
            raise ValueError(
                f"{field} must be a sequence with one entry per year, "
                f"got shape {array.shape}"
            )
        if not array.size:
            raise ValueError(f"{field} must have at least one year, got none")
        if years is None:
            years = len(array)
        if len(array) != years:
            raise ValueError(
                f"{field} must have {years} entries, one per year, "
                f"got shape {array.shape}"
            )
        if name != "cash_flow" and np.any(array < 0):
            raise ValueError(f"{field} must not be negative")
        arrays[name] = array
    return arrays


def _net_flow(case: FieldCase) -> np.ndarray:
    """Compute floating-point net flows for the FieldCase domain above."""
    if not isinstance(case, FieldCase):
        raise TypeError(f"case must be a FieldCase, got {type(case).__name__}")
    p = _profiles({name: getattr(case, field) for name, field in _FIELD.items()})
    for name in (
        "tax_rate",
        "expensed_fraction",
        "amortisation_years",
        "discount_rate",
        "first_year_offset",
    ):
        value = getattr(case, name)
        if value is None or np.ma.is_masked(value):
            raise ValueError(f"{name} is missing")
        if isinstance(value, _NOT_REAL) or not isinstance(value, _REAL):
            raise TypeError(f"{name} must be a real number, got {type(value).__name__}")
        _require(name, value)
        if name == "amortisation_years" and not isinstance(value, _INTEGER):
            raise TypeError(f"{name} must be an integer, got {type(value).__name__}")
    flow = after_tax_cash_flow(
        p["production"] * p["price"],
        p["opex"],
        p["capex"],
        p["abandonment"],
        case.tax_rate,
        case.expensed_fraction,
        case.amortisation_years,
    )
    return flow.net


def field_npv(case: FieldCase) -> float:
    """After-tax NPV of *case* (USD million), as ``after_tax_field_value``."""
    return mid_year_npv(_net_flow(case), case.discount_rate, case.first_year_offset)


def _base_input(case: FieldCase, driver: str) -> float:
    return 1.0 if driver in PROFILE_DRIVERS else float(getattr(case, driver))


def _with(case: FieldCase, driver: str, value: float) -> FieldCase:
    if driver in PROFILE_DRIVERS:
        field = _FIELD[driver]
        scaled = tuple(np.asarray(getattr(case, field), dtype=float) * value)
        return replace(case, **{field: scaled})
    return replace(case, **{driver: value})


def _check_input(driver: str, value: float) -> None:
    _require(driver, value)
    if driver == "tax_rate" and value > 1.0:
        raise ValueError(f"tax_rate must be at most 1, got {value}")


def _swing(case: FieldCase, driver: str, low: float, high: float) -> DriverSwing:
    return DriverSwing(
        driver,
        low,
        high,
        field_npv(_with(case, driver, low)),
        field_npv(_with(case, driver, high)),
    )


def _distinct_rates(flows: list[Rational]) -> tuple[float, ...]:
    """Isolate rates for nonempty, exact rational flows in year order.

    For y = 1 + r, multiplying mid-year NPV by y**(n - 0.5 + offset)
    leaves the flows as descending polynomial coefficients. The multiplier
    is positive throughout the search. An all-zero flow has no isolated root.
    """
    polynomial = Poly.from_list(flows, Symbol("y"), domain=QQ)
    if polynomial.is_zero:
        return ()
    # One rational interval per distinct real root, regardless of multiplicity.
    # Width controls only the reported precision, never which roots count.
    intervals = polynomial.intervals(
        inf=1 + RATE_LOW, sup=1 + RATE_HIGH, eps=Rational(1, 10**18)
    )
    return tuple(float((low + high) / 2 - 1) for (low, high), _ in intervals)


def discount_rate_roots(cash_flow) -> tuple[float, ...]:
    """Return each distinct rate from 0 % to 500 % with zero mid-year NPV.

    Supply a nonempty, one-dimensional sequence or array of signed finite
    Python or NumPy integers or floats. Each number's decimal representation
    defines its coefficient. Missing years and nonnumeric entries are errors.
    An all-zero flow or a flow with no root in the interval returns ().
    """
    _profiles({"cash_flow": cash_flow})
    return _distinct_rates([Rational(str(value)) for value in cash_flow])


def _exact(value) -> Rational:
    """Exact rational of a validated real input, from its decimal text."""
    return Rational(str(value))


def _exact_flows(case: FieldCase, settings: Mapping | None = None) -> dict:
    """Exact cash-flow parts of a FieldCase already validated by field_npv.

    *settings* maps drivers to the inputs already checked by value_drivers:
    a profile factor or a tax or discount rate. Each decimal input is exact,
    so the NPV sign at an end does not depend on float rounding.
    """
    settings = settings or {}
    factors = {d: _exact(settings.get(d, 1)) for d in PROFILE_DRIVERS}
    profiles = {
        name: [factors[name] * _exact(value) for value in getattr(case, field)]
        for name, field in _FIELD.items()
    }
    tax = _exact(settings.get("tax_rate", case.tax_rate))
    expensed = _exact(case.expensed_fraction)
    years = int(case.amortisation_years)
    capex = profiles["capex"]
    # Straight-line deductions start in the spend year. Deduct any remaining
    # balance at the end of the horizon, as in field_valuation.tax_deductions.
    annual = (1 - expensed) / years
    deductions = [
        expensed * cost + annual * sum(capex[max(0, i + 1 - years) : i + 1])
        for i, cost in enumerate(capex)
    ]
    deductions[-1] += sum(capex) - sum(deductions)
    revenue = [q * p for q, p in zip(profiles["production"], profiles["price"])]
    net, taxable = [], []
    for i, cost in enumerate(capex):
        margin = revenue[i] - profiles["opex"][i] - profiles["abandonment"][i]
        taxable.append(margin - deductions[i])
        net.append(margin - cost - tax * taxable[i])
    y = 1 + _exact(settings.get("discount_rate", case.discount_rate))
    return dict(
        profiles=profiles,
        tax=tax,
        deductions=deductions,
        revenue=revenue,
        taxable=taxable,
        net=net,
        y=y,
    )


def _numerator(flows: list[Rational], y: Rational) -> Rational:
    """Mid-year NPV times the positive y**(n - 0.5 + offset), by Horner's rule."""
    total = Rational(0)
    for flow in flows:
        total = total * y + flow
    return total


def _is_negative(case: FieldCase, settings: Mapping) -> bool:
    """Whether the exact NPV at *settings* is below zero (zero is not)."""
    parts = _exact_flows(case, settings)
    return _numerator(parts["net"], parts["y"]) < 0


def _case_break_evens(
    case: FieldCase,
) -> tuple[dict[str, float | None], tuple[float, ...]]:
    """Solve all drivers for a FieldCase already validated by field_npv.

    Even rounding a single revenue or deduction to float can remove a
    repeated root, introduce a slope or move a tax root outside [0, 1].
    """
    parts = _exact_flows(case)
    profiles, tax, y = parts["profiles"], parts["tax"], parts["y"]
    capex, deductions = profiles["capex"], parts["deductions"]
    revenue, taxable, net = parts["revenue"], parts["taxable"], parts["net"]

    # At fixed discount rate, the positive mid-year and offset multiplier
    # cancels in the ratio of the NPV to its slope.
    def numerator(flows: list[Rational]) -> Rational:
        return _numerator(flows, y)

    base = numerator(net)
    revenue_slope = (1 - tax) * numerator(revenue)
    slopes = {
        "price": revenue_slope,
        "production": revenue_slope,
        "opex": -(1 - tax) * numerator(profiles["opex"]),
        "capex": tax * numerator(deductions) - numerator(capex),
        "abandonment": -(1 - tax) * numerator(profiles["abandonment"]),
        "tax_rate": -numerator(taxable),
    }
    break_even: dict[str, float | None] = dict.fromkeys(DRIVERS)
    for driver, slope in slopes.items():
        if slope == 0:
            continue
        base_input = tax if driver == "tax_rate" else 1
        root = base_input - base / slope
        if root >= 0 and (driver != "tax_rate" or root <= 1):
            break_even[driver] = float(root)

    roots = _distinct_rates(net)
    if len(roots) == 1:
        break_even["discount_rate"] = roots[0]
    return break_even, roots


def value_drivers(
    case: FieldCase, ranges: dict | None = None, step: float = 0.2
) -> DriversResult:
    """Rank the drivers of the NPV of *case* and find where it turns negative.

    *case*, *ranges* and *step* follow the module's accepted input domain.
    A break-even is a nonnegative profile factor, a tax rate in [0, 1] or
    a discount rate in [0, 5]. It is None if there is no unique solution.
    *step* is the equal fractional change applied to every driver's base
    input. *ranges* maps a driver to its (low, high) input from the user: a
    profile factor, or the tax or discount rate itself. Adverse pairs are
    taken among the drivers in *ranges* at the user's ends when *ranges* is
    given, else among all drivers at the equal step.
    """
    if ranges is None:
        ranges = {}
    if not isinstance(ranges, Mapping):
        raise TypeError(
            f"ranges must be a mapping of driver to (low, high), "
            f"got {type(ranges).__name__}"
        )
    ranges = dict(ranges)
    checks = [("step", step)]
    for driver, bounds in ranges.items():
        if not isinstance(driver, str) or driver not in DRIVERS:
            raise ValueError(f"{driver!r} is not a driver; use one of {DRIVERS}")
        if bounds is None or np.ma.is_masked(bounds):
            raise ValueError(f"{driver} range is missing, give (low, high)")
        if (
            not isinstance(bounds, (tuple, list, np.ndarray))
            or (isinstance(bounds, np.ndarray) and bounds.ndim != 1)
            or len(bounds) != 2
        ):
            raise ValueError(
                f"{driver} range must be a (low, high) pair, got {bounds!r}"
            )
        checks += [(f"{driver} low", bounds[0]), (f"{driver} high", bounds[1])]
    for name, value in checks:
        if value is None or np.ma.is_masked(value):
            raise ValueError(f"{name} is missing")
        if isinstance(value, _NOT_REAL) or not isinstance(value, _REAL):
            raise TypeError(f"{name} must be a real number, got {type(value).__name__}")
    if not (np.isfinite(step) and 0.0 < step < 1.0):
        raise ValueError(f"step must be between 0 and 1 (exclusive), got {step}")
    for driver, (low, high) in ranges.items():
        _check_input(f"{driver} low", low)
        _check_input(f"{driver} high", high)
        if not low < high:
            raise ValueError(f"{driver} low must be below high, got {low} and {high}")

    base_npv = field_npv(case)
    equal_ends = {}
    for driver in DRIVERS:
        base = _base_input(case, driver)
        low, high = base * (1.0 - step), base * (1.0 + step)
        if driver == "tax_rate":
            # A rate above 100 % taxes more than the taxable amount.
            high = min(high, 1.0)
        equal_ends[driver] = (low, high)
    equal = [_swing(case, d, *equal_ends[d]) for d in DRIVERS]
    user = [_swing(case, d, *ranges[d]) for d in DRIVERS if d in ranges]

    def by_swing(rows):
        return sorted(rows, key=lambda row: row.swing_usd_million, reverse=True)

    swings = {row.driver: row for row in (user if ranges else equal)}
    ends = {d: (row.low_input, row.high_input) for d, row in swings.items()}
    candidates = [d for d in DRIVERS if d in ends]
    # Signs come from exact arithmetic: an end on its break-even has NPV 0,
    # not the float rounding of it, and is not negative.
    single_negative = [
        d for d in candidates if any(_is_negative(case, {d: end}) for end in ends[d])
    ]

    pairs = []
    for first, second in combinations(candidates, 2):
        if first in single_negative or second in single_negative:
            continue
        # The worse end of one driver can depend on the other's value (the
        # discount rate does), so try all four end combinations.
        lowest = None
        for a in ends[first]:
            for b in ends[second]:
                if not _is_negative(case, {first: a, second: b}):
                    continue
                npv = field_npv(_with(_with(case, first, a), second, b))
                if lowest is None or npv < lowest[2]:
                    lowest = (a, b, npv)
        if lowest is not None:
            pairs.append(NegativePair(first, second, *lowest))
    pairs.sort(key=lambda pair: pair.npv_usd_million)

    break_even, roots = _case_break_evens(case)
    return DriversResult(
        base_npv_usd_million=base_npv,
        equal_step=by_swing(equal),
        user_range=by_swing(user),
        break_even=break_even,
        negative_pairs=pairs,
        single_negative=single_negative,
        discount_rate_roots=roots,
    )
