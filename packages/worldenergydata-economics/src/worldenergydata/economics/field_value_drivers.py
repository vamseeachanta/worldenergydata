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
* Scaling production keeps opex, capex and abandonment fixed: no cost per
  barrel is implied.
* Because tax is linear in each profile, the NPV is affine in each profile
  factor and in the tax rate, and the break-even values are exact.
* The discount-rate break-even is given only when the NPV has exactly one
  zero on 0 % to 500 %. Every zero found there is listed in
  :attr:`DriversResult.discount_rate_roots`: none, one, or several (a flow
  that changes sign more than once can have several, and then no single
  rate is the break-even).
* The equal-step high end of ``tax_rate`` is capped at 1 (100 %).

Accepted inputs
---------------
* Profiles: a one-dimensional sequence or array of at least one year, the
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

from worldenergydata.economics.field_valuation import (
    _require,
    _require_finite_array,
    after_tax_cash_flow,
    internal_rate_of_return,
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
RATE_LOW, RATE_HIGH = 0.0, 5.0

_FIELD = {
    "price": "price_usd_per_bbl",
    "production": "production_mmbbl",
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
    """Two drivers, each at its worse end, that together give a negative NPV."""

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
    single_negative: list  # drivers that alone, at their worse end, give NPV < 0
    # Every discount rate on 0 % to 500 % at which the NPV is 0, lowest first.
    # Empty: no root; one: the break-even; several: no single break-even.
    discount_rate_roots: tuple = ()


def _profiles(case: FieldCase) -> dict:
    arrays = {}
    for name, field in _FIELD.items():
        values = getattr(case, field)
        # A masked entry is refused by _require_finite_array; np.asarray
        # below would drop its mask.
        if not np.ma.is_masked(values):
            entries = np.asarray(values, dtype=object)
            for index, item in enumerate(entries.flat):
                where = field if entries.ndim == 0 else f"{field}[{index}]"
                if item is None:
                    raise ValueError(f"{where} is missing (None)")
                if isinstance(item, _NOT_REAL) or not isinstance(item, _REAL):
                    raise TypeError(
                        f"{where} must be a real number, got {type(item).__name__}"
                    )
        arrays[name] = _require_finite_array(field, values)
    for name, array in arrays.items():
        if array.ndim != 1:
            raise ValueError(
                f"{_FIELD[name]} must be a sequence with one entry per year, "
                f"got shape {array.shape}"
            )
    n = len(arrays["production"])
    if n == 0:
        # No year of data is missing data, not a case worth 0.
        raise ValueError("production_mmbbl must have at least one year, got none")
    for name, array in arrays.items():
        if len(array) != n:
            raise ValueError(
                f"{_FIELD[name]} must have {n} entries, one per year, "
                f"got shape {array.shape}"
            )
        if np.any(array < 0):
            raise ValueError(f"{_FIELD[name]} must not be negative")
    return arrays


def _net_flow(case: FieldCase) -> np.ndarray:
    p = _profiles(case)
    for name in (
        "tax_rate",
        "expensed_fraction",
        "amortisation_years",
        "discount_rate",
        "first_year_offset",
    ):
        value = getattr(case, name)
        kind = _INTEGER if name == "amortisation_years" else _REAL
        if value is None or np.ma.is_masked(value):
            raise ValueError(f"{name} is missing")
        if isinstance(value, _NOT_REAL) or not isinstance(value, kind):
            what = "an integer" if kind is _INTEGER else "a real number"
            raise TypeError(f"{name} must be {what}, got {type(value).__name__}")
        _require(name, value)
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


def discount_rate_roots(cash_flow) -> tuple:
    """Every rate on 0 % to 500 % at which the mid-year NPV of *cash_flow* is 0.

    With x = 1 / (1 + r), NPV(r) = x ** 0.5 * sum(f_i * x ** i), so the roots
    are those of the polynomial sum(f_i * x ** i) with x from 1/6 to 1. A
    first-year offset multiplies every term alike and moves no root. An
    all-zero flow is 0 at every rate: no rate is its root, the answer is ().
    """
    flow = np.asarray(cash_flow, dtype=float)
    if not np.any(flow):
        return ()
    scale = np.max(np.abs(flow))
    x_low, x_high = 1.0 / (1.0 + RATE_HIGH), 1.0 / (1.0 + RATE_LOW)
    tol = 1e-9
    rates = []
    for x in np.polynomial.Polynomial(flow / scale).roots():
        # A double root (NPV touching 0) comes back as a near-real pair.
        if abs(x.imag) > 1e-6 or not x_low - tol <= x.real <= x_high + tol:
            continue
        x = min(max(x.real, x_low), x_high)
        rate = 1.0 / x - 1.0
        # Polish a simple root on a sign change; keep the polynomial root else.
        a, b = max(RATE_LOW, rate - 1e-6), min(RATE_HIGH, rate + 1e-6)
        if mid_year_npv(flow, a) * mid_year_npv(flow, b) < 0:
            rate = internal_rate_of_return(flow, a, b)
        rates.append(float(rate))
    distinct = []
    for rate in sorted(rates):
        if not distinct or rate - distinct[-1] > 1e-6:
            distinct.append(rate)
    return tuple(distinct)


def _break_even(case: FieldCase, driver: str, roots: tuple) -> float | None:
    if driver == "discount_rate":
        # One root is the break-even; none or several give no single rate.
        return roots[0] if len(roots) == 1 else None
    # NPV is affine in a profile factor and in the tax rate.
    origin = 0.0
    at_origin = field_npv(_with(case, driver, origin))
    unit = _base_input(case, driver) if driver == "tax_rate" else 1.0
    if unit == origin:
        unit = 1.0
    slope = (field_npv(_with(case, driver, unit)) - at_origin) / (unit - origin)
    if slope == 0.0:
        return None
    root = origin - at_origin / slope
    upper = 1.0 if driver == "tax_rate" else np.inf
    return float(root) if 0.0 <= root <= upper else None


def value_drivers(
    case: FieldCase, ranges: dict | None = None, step: float = 0.2
) -> DriversResult:
    """Rank the drivers of the NPV of *case* and find where it turns negative.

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
        if not isinstance(bounds, (tuple, list, np.ndarray)) or len(bounds) != 2:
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
    worse = {}
    for driver, row in swings.items():
        if row.npv_low_usd_million <= row.npv_high_usd_million:
            worse[driver] = (row.low_input, row.npv_low_usd_million)
        else:
            worse[driver] = (row.high_input, row.npv_high_usd_million)
    candidates = [d for d in DRIVERS if d in worse]
    single_negative = [d for d in candidates if worse[d][1] < 0]

    pairs = []
    for first, second in combinations(candidates, 2):
        if first in single_negative or second in single_negative:
            continue
        both = _with(_with(case, first, worse[first][0]), second, worse[second][0])
        npv = field_npv(both)
        if npv < 0:
            pairs.append(
                NegativePair(first, second, worse[first][0], worse[second][0], npv)
            )
    pairs.sort(key=lambda pair: pair.npv_usd_million)

    roots = discount_rate_roots(_net_flow(case))
    return DriversResult(
        base_npv_usd_million=base_npv,
        equal_step=by_swing(equal),
        user_range=by_swing(user),
        break_even={d: _break_even(case, d, roots) for d in DRIVERS},
        negative_pairs=pairs,
        single_negative=single_negative,
        discount_rate_roots=roots,
    )
