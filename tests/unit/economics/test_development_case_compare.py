"""Development case comparison (aceengineer-website#829) against hand checks.

Case A is the tool example of ``after_tax_field_value`` (aceengineer-website#819)
with its capex split over host, subsea and wells; all inputs are invented.
"""

import math
from datetime import datetime, timedelta

import numpy as np
import pytest

from worldenergydata.economics.development_case_compare import (
    LINES,
    DevelopmentCase,
    case_npv,
    compare_cases,
)

TERMS = dict(tax_rate=0.21, expensed_fraction=0.85, amortisation_years=5)


def _case(name="A", **changes):
    base = dict(
        name=name,
        production_mmbbl=[0, 2, 1.5, 1, 0.5],
        uptime=1.0,
        host_capex_usd_million=[100, 0, 0, 0, 0],
        subsea_capex_usd_million=[30, 0, 0, 0, 0],
        wells_capex_usd_million=[20, 0, 0, 0, 0],
        opex_usd_million=[0, 20, 18, 16, 14],
        interventions_per_year=[0, 0, 0, 0, 0],
        intervention_cost_usd_million=0.0,
        abandonment_usd_million=[0, 0, 0, 0, 10],
    )
    base.update(changes)
    return DevelopmentCase(**base)


def _mid_year_pv(flows, rate):
    return sum(f / (1 + rate) ** (i + 0.5) for i, f in enumerate(flows))


def test_case_a_is_the_after_tax_field_value_tool_example():
    assert case_npv(_case(), 70.0, 0.10, **TERMS) == pytest.approx(
        58.81478818793923, rel=1e-12
    )


def test_uptime_and_interventions_enter_as_stated():
    # Uptime 0.9 takes 10 % of every year's production; two interventions of
    # 3 USD million in year 2 add 6 of opex there.
    changed = _case(uptime=0.9, interventions_per_year=[0, 0, 2, 0, 0])
    changed = DevelopmentCase(
        **{**changed.__dict__, "intervention_cost_usd_million": 3.0}
    )
    same = _case(
        production_mmbbl=[0, 1.8, 1.35, 0.9, 0.45],
        opex_usd_million=[0, 20, 24, 16, 14],
    )
    assert case_npv(changed, 70.0, 0.10, **TERMS) == pytest.approx(
        case_npv(same, 70.0, 0.10, **TERMS), rel=1e-12
    )


def test_difference_split_sums_exactly_and_matches_hand_lines():
    # B: dearer host (+40 in year 0), 10 % more recovery, opex 2 lower a year.
    b = _case(
        "B",
        host_capex_usd_million=[140, 0, 0, 0, 0],
        production_mmbbl=[0, 2.2, 1.65, 1.1, 0.55],
        opex_usd_million=[0, 18, 16, 14, 12],
    )
    result = compare_cases([_case(), b], 70.0, 0.10, **TERMS)
    split = result.cases[1].difference_by_line_usd_million
    assert set(split) == set(LINES)
    total = result.cases[1].npv_usd_million - result.cases[0].npv_usd_million
    assert sum(split.values()) == pytest.approx(total, rel=1e-12)
    # Revenue line by hand: 0.1 x (140, 105, 70, 35) after 21 % tax.
    assert split["revenue"] == pytest.approx(
        0.79 * _mid_year_pv([0, 14, 10.5, 7, 3.5], 0.10), rel=1e-12
    )
    # Opex line: 2 a year saved, after tax.
    assert split["opex"] == pytest.approx(
        0.79 * _mid_year_pv([0, 2, 2, 2, 2], 0.10), rel=1e-12
    )
    # Host line: -40 in year 0 less the tax value of its deductions
    # (0.85 x 40 = 34 in year 0, then 6 / 5 = 1.2 a year from year 0).
    deductions = [34 + 1.2, 1.2, 1.2, 1.2, 1.2]
    assert split["host"] == pytest.approx(
        _mid_year_pv([-40, 0, 0, 0, 0], 0.10) + 0.21 * _mid_year_pv(deductions, 0.10),
        rel=1e-12,
    )
    assert split["subsea"] == 0.0 and split["wells"] == 0.0


def test_break_even_price_gives_zero_npv():
    result = compare_cases([_case(), _case("B")], 70.0, 0.10, **TERMS)
    price = result.cases[0].break_even_price_usd_per_bbl
    pv_revenue_per_usd = _mid_year_pv([0, 2, 1.5, 1, 0.5], 0.10)
    assert price == pytest.approx(
        70.0 - 58.81478818793923 / (0.79 * pv_revenue_per_usd), rel=1e-10
    )
    assert case_npv(_case(), price, 0.10, **TERMS) == pytest.approx(0, abs=1e-9)


def test_break_even_recovery_and_uptime_against_the_first_case():
    b = _case("B", host_capex_usd_million=[140, 0, 0, 0, 0])
    result = compare_cases([_case(), b], 70.0, 0.10, **TERMS)
    row = result.cases[1]
    # Recovery factor on B's profile that makes B worth what A is worth.
    scaled = _case(
        "B",
        host_capex_usd_million=[140, 0, 0, 0, 0],
        production_mmbbl=list(
            np.array([0, 2, 1.5, 1, 0.5]) * row.break_even_recovery_factor
        ),
    )
    assert case_npv(scaled, 70.0, 0.10, **TERMS) == pytest.approx(
        result.cases[0].npv_usd_million, rel=1e-10
    )
    # B at full uptime is still worth less than A, so no uptime up to 1 helps.
    assert row.break_even_uptime is None
    assert result.cases[0].break_even_recovery_factor == pytest.approx(1.0)


def test_break_even_uptime_when_one_exists():
    a = _case(uptime=0.9)
    b = _case("B", uptime=0.95, opex_usd_million=[0, 21, 19, 17, 15])
    result = compare_cases([a, b], 70.0, 0.10, **TERMS)
    uptime = result.cases[1].break_even_uptime
    assert 0.9 < uptime < 0.95
    matched = _case("B", uptime=uptime, opex_usd_million=[0, 21, 19, 17, 15])
    assert case_npv(matched, 70.0, 0.10, **TERMS) == pytest.approx(
        result.cases[0].npv_usd_million, rel=1e-10
    )


@pytest.mark.parametrize("price", [4.0, 7.0, 9.0, 70.0, np.int32(79)])
def test_first_case_breaks_even_with_itself_exactly(price):
    # Rounding once gave 1 + 2 ulp here, so the uptime came out as None.
    a = _case(
        production_mmbbl=[0, 2.9, 2.4, 1.7, 2.6],
        opex_usd_million=[0, 12, 17, 21, 16],
        host_capex_usd_million=[110, 0, 0, 0, 0],
    )
    for first in (a, _case(), _case(uptime=0.9)):
        row = compare_cases([first, _case("B")], price, 0.10, **TERMS).cases[0]
        assert row.break_even_recovery_factor == 1.0
        assert row.break_even_uptime == first.uptime


@pytest.mark.parametrize("price", [60.0, 70.0, 80.0, 100.0])
def test_break_even_uptime_of_exactly_one_is_reported(price):
    # B is A at uptime 0.8: it matches A at uptime 1, recovery 1 / 0.8 = 1.25.
    row = compare_cases([_case(), _case("B", uptime=0.8)], price, 0.10, **TERMS)
    assert row.cases[1].break_even_recovery_factor == 1.25
    assert row.cases[1].break_even_uptime == 1.0


def test_break_even_price_of_zero_is_positive_zero():
    free = _case(
        **{
            name: [0] * 5
            for name in (
                "host_capex_usd_million",
                "subsea_capex_usd_million",
                "wells_capex_usd_million",
                "opex_usd_million",
                "abandonment_usd_million",
            )
        }
    )
    price = compare_cases([free, _case("B")], 70.0, 0.10, **TERMS).cases[0]
    assert str(price.break_even_price_usd_per_bbl) == "0.0"


@pytest.mark.parametrize(
    "cases, match",
    [
        ([], "two to four"),
        ([_case(str(i)) for i in range(5)], "two to four"),
        ([_case(), _case("A")], "name"),
        ([_case(), _case("B", uptime=1.2)], "uptime"),
        ([_case(), _case("B", uptime=0.0)], "uptime"),
        ([_case(), _case("B", opex_usd_million=[0, 20, 18])], "opex_usd_million"),
        (
            [_case(), _case("B", interventions_per_year=[0, -1, 0, 0, 0])],
            "interventions",
        ),
    ],
)
def test_refuses_impossible_cases_by_name(cases, match):
    with pytest.raises(ValueError, match=match):
        compare_cases(cases, 70.0, 0.10, **TERMS)


@pytest.mark.parametrize("quote", [np.int32(0), 1e20])
def test_break_even_price_is_independent_of_the_quote(quote):
    cases = [_case(), _case("B", uptime=0.8), _case("C", production_mmbbl=[0] * 5)]
    result = compare_cases(cases, quote, 0.10, **TERMS)
    for case, row in zip(cases[:2], result.cases):
        price = row.break_even_price_usd_per_bbl
        assert price == pytest.approx(51.1878993841 / case.uptime, rel=1e-11)
        assert case_npv(case, price, 0.10, **TERMS) == pytest.approx(0, abs=1e-10)
        if quote == 0:
            assert row.break_even_recovery_factor is None
            assert row.break_even_uptime is None
    assert result.cases[2].break_even_price_usd_per_bbl is None


PROFILES = [name for name, value in vars(_case()).items() if isinstance(value, list)]
INVALID = (
    None,
    np.nan,
    np.inf,
    True,
    np.bool_(False),
    np.ma.masked,
    timedelta(days=1),
    datetime(2020, 1, 1),
    np.timedelta64(1, "D"),
    np.datetime64("2020-01-01"),
    1 + 0j,
    "bad",
    "1",
)


@pytest.mark.parametrize("evaluate", [case_npv, compare_cases])
def test_requires_at_least_one_year(evaluate):
    empty = _case("B", **{name: [] for name in PROFILES})
    with pytest.raises(ValueError, match="at least one year"):
        evaluate(empty if evaluate is case_npv else [_case(), empty], 70, 0.1, **TERMS)


@pytest.mark.parametrize("evaluate", [case_npv, compare_cases])
@pytest.mark.parametrize("field", ["name", "uptime", "intervention_cost_usd_million"])
def test_invalid_case_fields_name_the_field(evaluate, field):
    invalid = (None, np.nan, True, [], "", "   ") if field == "name" else INVALID
    for bad in invalid:
        case = _case(**{"name": "B", field: bad})
        with pytest.raises(ValueError, match=field):
            evaluate(
                case if evaluate is case_npv else [_case(), case], 70, 0.1, **TERMS
            )


@pytest.mark.parametrize("evaluate", [case_npv, compare_cases])
@pytest.mark.parametrize("field", ["price_usd_per_bbl", "discount_rate", *TERMS])
def test_invalid_valuation_terms_name_the_field(evaluate, field):
    cases = _case() if evaluate is case_npv else [_case(), _case("B")]
    for bad in INVALID + ([1],):
        args = dict(price_usd_per_bbl=70, discount_rate=0.1, **TERMS)
        args[field] = bad
        with pytest.raises(ValueError, match=field):
            evaluate(cases, **args)


@pytest.mark.parametrize("evaluate", [case_npv, compare_cases])
@pytest.mark.parametrize("field", PROFILES)
def test_bad_years_cannot_be_coerced_to_numbers(evaluate, field):
    for profile in (
        *([0, 1, bad, 1, 0] for bad in INVALID),
        [1, [2], 3, 4, 5],
        None,
        np.full(5, np.nan),
        np.ma.masked_all(5),
        np.arange(5).astype("timedelta64[ns]"),
        np.ones(5, dtype=complex),
        1,
    ):
        case = _case("B", **{field: profile})
        with pytest.raises(ValueError, match=field):
            evaluate(
                case if evaluate is case_npv else [_case(), case], 70, 0.1, **TERMS
            )


@pytest.mark.parametrize("evaluate", [case_npv, compare_cases])
def test_amortisation_requires_integer_years(evaluate):
    cases = _case() if evaluate is case_npv else [_case(), _case("B")]
    with pytest.raises(ValueError, match="amortisation_years"):
        evaluate(cases, 70, 0.1, 0.21, amortisation_years=1.5)
    args = dict(TERMS, amortisation_years=np.int32(5))
    result = evaluate(cases, np.int32(70), 0.1, **args)
    npv = result if evaluate is case_npv else result.cases[0].npv_usd_million
    assert npv == pytest.approx(58.81478818793923, rel=1e-12)


def test_missing_case_is_refused_by_name():
    with pytest.raises(ValueError, match="case"):
        case_npv(None, 70, 0.1, **TERMS)
    with pytest.raises(ValueError, match="cases"):
        compare_cases(None, 70, 0.1, **TERMS)
    with pytest.raises(ValueError, match="case"):
        compare_cases([_case(), None], 70, 0.1, **TERMS)


@pytest.mark.parametrize("expensed_fraction", [0.0, 1.0])
@pytest.mark.parametrize("above", [math.nextafter(1.0, 2), 1 + 5e-10])
def test_tax_rate_a_rounding_step_above_one_acts_as_one(above, expensed_fraction):
    # field_valuation counts a fraction within a relative 1e-9 above 1 as 1;
    # the break-even price must use that same capped rate, not the raw one,
    # or (1 - rate) turns into a tiny negative denominator.
    a = _case(
        production_mmbbl=[0, 10, 10],
        uptime=0.9,
        host_capex_usd_million=[500, 0, 0],
        subsea_capex_usd_million=[0, 0, 0],
        wells_capex_usd_million=[0, 0, 0],
        opex_usd_million=[0, 10, 10],
        interventions_per_year=[0, 0, 0],
        abandonment_usd_million=[0, 0, 0],
    )
    b = DevelopmentCase(
        **{**a.__dict__, "name": "B", "host_capex_usd_million": [700, 0, 0]}
    )
    terms = dict(expensed_fraction=expensed_fraction, amortisation_years=3)
    exact = compare_cases([a, b], 70.0, 0.1, tax_rate=1.0, **terms)
    noisy = compare_cases([a, b], 70.0, 0.1, tax_rate=above, **terms)
    assert noisy == exact
    assert [c.break_even_price_usd_per_bbl for c in noisy.cases] == [None, None]
    assert case_npv(a, 70.0, 0.1, above, **terms) == case_npv(
        a, 70.0, 0.1, 1.0, **terms
    )


@pytest.mark.parametrize("rate", [1 + 2e-9, np.nan, None, True, np.timedelta64(1, "D")])
def test_tax_rate_outside_the_fraction_range_is_still_refused(rate):
    with pytest.raises(ValueError, match="tax_rate"):
        compare_cases([_case(), _case("B")], 70.0, 0.1, rate)
