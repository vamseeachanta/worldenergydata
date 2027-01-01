"""Development case comparison (aceengineer-website#829) against hand checks.

Case A is the tool example of ``after_tax_field_value`` (aceengineer-website#819)
with its capex split over host, subsea and wells; all inputs are invented.
"""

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
