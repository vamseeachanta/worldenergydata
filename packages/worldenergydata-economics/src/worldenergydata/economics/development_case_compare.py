"""
ABOUTME: Compare two to four development cases on after-tax value.
ABOUTME: Value, break-even price, difference by line, break-even recovery and uptime.

Each case is valued with :mod:`field_valuation` unchanged, as the Deckhand
tool ``after_tax_field_value`` (aceengineer-website#819) does. This module is
the engine of ``development_type_compare`` (#829).

Per case
--------
* revenue = price x production x uptime;
* opex = operating cost + interventions per year x cost of one intervention;
* capex = host + subsea + wells, all deducted with the same tax terms;
* abandonment as given.

Because tax is linear in each of these lines (losses lower tax at once), the
NPV is a sum of one after-tax term per line. The difference between a case
and the first case is therefore split over the lines exactly, and the
break-even price, recovery factor and uptime are closed forms. Price divides
after-tax costs by discounted after-tax production, even at a quoted price
of zero. A zero denominator gives no unique break-even value. The first
case matches itself at recovery 1 and its own uptime; a later break-even
uptime within a relative 1e-12 of 1 is reported as exactly 1, so rounding
cannot drop a break-even that lies on the limit.

Inputs for both valuations
--------------------------
Each DevelopmentCase needs a nonblank text name and seven nonempty, equally
long one-dimensional profiles of nonnegative annual values. Uptime is in
(0, 1]. Intervention cost, price and discount rate are nonnegative. Tax and
expensed fractions are in [0, 1]; a value within a relative 1e-9 above 1
counts as exactly 1, as in :mod:`field_valuation`. Numbers must be finite
Python or NumPy integers or floats. Amortisation years must be a positive integer. Missing
or masked values, booleans, text in numeric fields, dates, durations and
complex numbers are refused.

Limits
------
* The user gives every profile, so first oil is the first year with
  production; no schedule, cost or uptime figure of ours is built in.
* Recovery and uptime scale the whole production profile; costs stay fixed.
* No ranking by safety or a recommendation is made (see worldenergydata#2660).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from worldenergydata.economics.field_valuation import (
    _require,
    _require_finite_array,
    after_tax_cash_flow,
    mid_year_npv,
)

LINES = ("revenue", "host", "subsea", "wells", "opex", "interventions", "abandonment")

# Relative tolerance within which a break-even uptime counts as exactly 1.
_ONE_TOLERANCE = 1e-12

_PROFILES = (
    "production_mmbbl",
    "host_capex_usd_million",
    "subsea_capex_usd_million",
    "wells_capex_usd_million",
    "opex_usd_million",
    "interventions_per_year",
    "abandonment_usd_million",
)


@dataclass(frozen=True)
class DevelopmentCase:
    """One development, annual profiles from year 0, money in USD million."""

    name: str
    production_mmbbl: tuple
    uptime: float
    host_capex_usd_million: tuple
    subsea_capex_usd_million: tuple
    wells_capex_usd_million: tuple
    opex_usd_million: tuple
    interventions_per_year: tuple
    intervention_cost_usd_million: float
    abandonment_usd_million: tuple


@dataclass(frozen=True)
class CaseResult:
    name: str
    npv_usd_million: float
    break_even_price_usd_per_bbl: float | None
    # Against the first case: NPV of this case less NPV of the first, by line.
    difference_by_line_usd_million: dict = field(default_factory=dict)
    # Factor on this case's production, or its uptime, at which it is worth
    # what the first case is worth; None if no value in range does it.
    break_even_recovery_factor: float | None = None
    break_even_uptime: float | None = None


@dataclass(frozen=True)
class ComparisonResult:
    cases: list  # CaseResult, in the order given


def _lines(
    case: DevelopmentCase, price: float, discount_rate: float, terms: dict
) -> dict:
    """Validate the case and valuation inputs above and return annual flows."""
    if not isinstance(case, DevelopmentCase):
        raise ValueError("case must be a DevelopmentCase")
    if not isinstance(case.name, str) or not case.name.strip():
        raise ValueError("case name must be nonblank text")

    scalars = dict(
        uptime=case.uptime,
        intervention_cost_usd_million=case.intervention_cost_usd_million,
        price_usd_per_bbl=price,
        discount_rate=discount_rate,
        **terms,
    )
    for name, value in scalars.items():
        kinds = "iu" if name == "amortisation_years" else "iuf"
        if not np.isscalar(value) or np.asarray(value).dtype.kind not in kinds:
            expected = "an integer" if kinds == "iu" else "a real number"
            raise ValueError(f"{case.name}: {name} must be {expected}")
        fraction = name in ("tax_rate", "expensed_fraction")
        checked = _require(
            f"{case.name}: {name}", value, upper=1 if fraction else math.inf
        )
        if fraction:
            # Use the capped value everywhere: a rate a rounding step above 1
            # would make (1 - tax_rate) a tiny negative break-even denominator.
            terms[name] = checked
    if not 0.0 < case.uptime <= 1.0:
        raise ValueError(f"{case.name}: uptime must be above 0 and at most 1")

    arrays = {}
    for name in _PROFILES:
        values = getattr(case, name)
        label = f"{case.name}: {name}"
        if not isinstance(values, (list, tuple)) and getattr(values, "ndim", None) != 1:
            raise ValueError(f"{label} must be an annual profile")
        if not len(values):
            raise ValueError(f"{label} must contain at least one year")
        # Check before float conversion, which can turn True or a duration into 1.
        for index, value in enumerate(values):
            if not np.isscalar(value) or np.asarray(value).dtype.kind not in "iuf":
                raise ValueError(f"{label}[{index}] must be a real number")
        array = _require_finite_array(label, values)
        if arrays and len(array) != len(arrays["production_mmbbl"]):
            raise ValueError(f"{label} must have one entry per production year")
        if np.any(array < 0):
            raise ValueError(f"{label} must not be negative")
        arrays[name] = array
    return {
        "revenue": price * arrays["production_mmbbl"] * case.uptime,
        "host": arrays["host_capex_usd_million"],
        "subsea": arrays["subsea_capex_usd_million"],
        "wells": arrays["wells_capex_usd_million"],
        "opex": arrays["opex_usd_million"],
        "interventions": arrays["interventions_per_year"]
        * case.intervention_cost_usd_million,
        "abandonment": arrays["abandonment_usd_million"],
    }


def _npv_of(lines: dict, rate: float, terms: dict) -> float:
    capex = lines["host"] + lines["subsea"] + lines["wells"]
    flow = after_tax_cash_flow(
        lines["revenue"],
        lines["opex"] + lines["interventions"],
        capex,
        lines["abandonment"],
        **terms,
    )
    return mid_year_npv(flow.net, rate)


def _line_terms(lines: dict, rate: float, terms: dict) -> dict:
    """After-tax NPV contributed by each line alone (they sum to the NPV)."""
    zero = {name: np.zeros_like(values) for name, values in lines.items()}
    return {name: _npv_of({**zero, name: lines[name]}, rate, terms) for name in LINES}


def case_npv(
    case: DevelopmentCase,
    price_usd_per_bbl: float,
    discount_rate: float,
    tax_rate: float,
    expensed_fraction: float = 1.0,
    amortisation_years: int = 5,
) -> float:
    """Mid-year after-tax NPV in USD million for one case. See module inputs."""
    terms = dict(
        tax_rate=tax_rate,
        expensed_fraction=expensed_fraction,
        amortisation_years=amortisation_years,
    )
    lines = _lines(case, price_usd_per_bbl, discount_rate, terms)
    return _npv_of(lines, discount_rate, terms)


def compare_cases(
    cases,
    price_usd_per_bbl: float,
    discount_rate: float,
    tax_rate: float,
    expensed_fraction: float = 1.0,
    amortisation_years: int = 5,
) -> ComparisonResult:
    """Compare an iterable of two to four uniquely named cases. See module inputs."""
    try:
        cases = list(cases)
    except TypeError as exc:
        raise ValueError("cases must be an iterable of development cases") from exc
    if not 2 <= len(cases) <= 4:
        raise ValueError(f"give two to four cases, got {len(cases)}")
    terms = dict(
        tax_rate=tax_rate,
        expensed_fraction=expensed_fraction,
        amortisation_years=amortisation_years,
    )

    results = []
    names = set()
    for case in cases:
        lines = _lines(case, price_usd_per_bbl, discount_rate, terms)
        if case.name in names:
            raise ValueError(f"each case needs its own name, got {case.name!r} twice")
        names.add(case.name)
        part = _line_terms(lines, discount_rate, terms)
        revenue = part["revenue"]
        # Sum costs directly so even a very large quoted price cannot erase them.
        rest = sum(part[name] for name in LINES if name != "revenue")
        npv = revenue + rest
        if not results:
            first_part = part
            first_npv = npv

        volume = mid_year_npv(case.production_mmbbl, discount_rate)
        unit_revenue = volume * case.uptime * (1.0 - terms["tax_rate"])
        # "+ 0.0" turns -0.0 (no costs at all) into 0.0.
        price = -rest / unit_revenue + 0.0 if unit_revenue and rest <= 0 else None
        recovery = None
        uptime = None
        if revenue and len(results) == 0:
            # The first case matches itself exactly; do not let rounding decide.
            recovery, uptime = 1.0, float(case.uptime)
        elif revenue and first_npv >= rest:
            recovery = (first_npv - rest) / revenue
            full = recovery * float(case.uptime)
            if abs(full - 1.0) <= _ONE_TOLERANCE:
                # Break-even exactly at full uptime, a few ulp off after rounding.
                recovery, uptime = 1.0 / float(case.uptime), 1.0
            elif 0 < full < 1.0:
                uptime = full
        results.append(
            CaseResult(
                name=case.name,
                npv_usd_million=npv,
                break_even_price_usd_per_bbl=price,
                difference_by_line_usd_million={
                    name: part[name] - first_part[name] for name in LINES
                },
                break_even_recovery_factor=recovery,
                break_even_uptime=uptime,
            )
        )
    return ComparisonResult(cases=results)


__all__ = [
    "LINES",
    "CaseResult",
    "ComparisonResult",
    "DevelopmentCase",
    "case_npv",
    "compare_cases",
]
