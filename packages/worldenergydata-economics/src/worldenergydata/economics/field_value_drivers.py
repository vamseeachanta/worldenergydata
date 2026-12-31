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
"""

from __future__ import annotations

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
    break_even: dict  # driver -> input at NPV 0, or None if none in range
    negative_pairs: list  # NegativePair, lowest NPV first
    single_negative: list  # drivers that alone, at their worse end, give NPV < 0


def _profiles(case: FieldCase) -> dict:
    arrays = {
        name: _require_finite_array(field, getattr(case, field))
        for name, field in _FIELD.items()
    }
    n = len(arrays["production"])
    for name, array in arrays.items():
        if array.ndim != 1 or len(array) != n:
            raise ValueError(
                f"{_FIELD[name]} must have {n} entries, one per year, "
                f"got shape {array.shape}"
            )
        if np.any(array < 0):
            raise ValueError(f"{_FIELD[name]} must not be negative")
    return arrays


def _net_flow(case: FieldCase) -> np.ndarray:
    p = _profiles(case)
    _require("discount_rate", case.discount_rate)
    _require("first_year_offset", case.first_year_offset)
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


def _break_even(case: FieldCase, driver: str) -> float | None:
    if driver == "discount_rate":
        # Discounting from an offset multiplies every flow alike: same root.
        return internal_rate_of_return(_net_flow(case))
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
    ranges = dict(ranges or {})
    if not (np.isfinite(step) and 0.0 < step < 1.0):
        raise ValueError(f"step must be between 0 and 1 (exclusive), got {step}")
    for driver, bounds in ranges.items():
        if driver not in DRIVERS:
            raise ValueError(f"{driver} is not a driver; use one of {DRIVERS}")
        low, high = bounds
        _check_input(f"{driver} low", low)
        _check_input(f"{driver} high", high)
        if not low < high:
            raise ValueError(f"{driver} low must be below high, got {low} and {high}")

    base_npv = field_npv(case)
    equal_ends = {}
    for driver in DRIVERS:
        base = _base_input(case, driver)
        low, high = base * (1.0 - step), base * (1.0 + step)
        _check_input(f"{driver} at +step", high)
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

    return DriversResult(
        base_npv_usd_million=base_npv,
        equal_step=by_swing(equal),
        user_range=by_swing(user),
        break_even={d: _break_even(case, d) for d in DRIVERS},
        negative_pairs=pairs,
        single_negative=single_negative,
    )
