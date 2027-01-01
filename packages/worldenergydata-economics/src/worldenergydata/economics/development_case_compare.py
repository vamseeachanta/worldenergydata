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
break-even price, recovery factor and uptime are closed forms.

Limits
------
* The user gives every profile, so first oil is the first year with
  production; no schedule, cost or uptime figure of ours is built in.
* Recovery and uptime scale the whole production profile; costs stay fixed.
* No ranking by safety or a recommendation is made (see worldenergydata#2660).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from worldenergydata.economics.field_valuation import (
    _require,
    _require_finite_array,
    after_tax_cash_flow,
    mid_year_npv,
)

LINES = ("revenue", "host", "subsea", "wells", "opex", "interventions", "abandonment")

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


def _lines(case: DevelopmentCase, price: float) -> dict:
    """Annual flows of each line: revenue positive, the rest as spend."""
    arrays = {
        name: _require_finite_array(name, getattr(case, name)) for name in _PROFILES
    }
    n = len(arrays["production_mmbbl"])
    for name, array in arrays.items():
        if array.ndim != 1 or len(array) != n:
            raise ValueError(
                f"{case.name}: {name} must have {n} entries, one per year, "
                f"got shape {array.shape}"
            )
        if np.any(array < 0):
            raise ValueError(f"{case.name}: {name} must not be negative")
    if not (np.isfinite(case.uptime) and 0.0 < case.uptime <= 1.0):
        raise ValueError(f"{case.name}: uptime must be above 0 and at most 1")
    _require(
        f"{case.name}: intervention_cost_usd_million",
        case.intervention_cost_usd_million,
    )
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
    """After-tax NPV of one case (USD million), from mid-year at *discount_rate*."""
    _require("price_usd_per_bbl", price_usd_per_bbl)
    _require("discount_rate", discount_rate)
    terms = dict(
        tax_rate=tax_rate,
        expensed_fraction=expensed_fraction,
        amortisation_years=amortisation_years,
    )
    return _npv_of(_lines(case, price_usd_per_bbl), discount_rate, terms)


def compare_cases(
    cases,
    price_usd_per_bbl: float,
    discount_rate: float,
    tax_rate: float,
    expensed_fraction: float = 1.0,
    amortisation_years: int = 5,
) -> ComparisonResult:
    """Value two to four cases and set each against the first."""
    cases = list(cases)
    if not 2 <= len(cases) <= 4:
        raise ValueError(f"give two to four cases, got {len(cases)}")
    names = [case.name for case in cases]
    if len(set(names)) != len(names):
        raise ValueError(f"each case needs its own name, got {names}")
    _require("price_usd_per_bbl", price_usd_per_bbl)
    _require("discount_rate", discount_rate)
    terms = dict(
        tax_rate=tax_rate,
        expensed_fraction=expensed_fraction,
        amortisation_years=amortisation_years,
    )

    parts = [
        _line_terms(_lines(case, price_usd_per_bbl), discount_rate, terms)
        for case in cases
    ]
    first_npv = sum(parts[0].values())
    results = []
    for case, part in zip(cases, parts):
        npv = sum(part.values())
        revenue = part["revenue"]  # after-tax value of revenue, linear in it
        rest = npv - revenue

        def scale_to(target: float, upper: float | None) -> float | None:
            if revenue == 0.0:
                return None
            factor = (target - rest) / revenue
            if factor < 0 or (upper is not None and factor > upper):
                return None
            return float(factor)

        price = scale_to(0.0, None)
        recovery = scale_to(first_npv, None)
        uptime_factor = scale_to(first_npv, 1.0 / case.uptime)
        results.append(
            CaseResult(
                name=case.name,
                npv_usd_million=npv,
                break_even_price_usd_per_bbl=(
                    None if price is None else price * price_usd_per_bbl
                ),
                difference_by_line_usd_million={
                    name: part[name] - parts[0][name] for name in LINES
                },
                break_even_recovery_factor=recovery,
                break_even_uptime=(
                    None
                    if uptime_factor is None or uptime_factor == 0.0
                    else uptime_factor * case.uptime
                ),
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
