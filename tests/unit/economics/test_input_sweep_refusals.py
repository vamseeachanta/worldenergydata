"""Input-sweep corrections (PRO-74, worldenergydata #2500): economics.

Each refused input below returned a finite, plausible number on main. Valid
results are worked by hand in the comments.
"""

import math

import pytest

from worldenergydata.economics.dcf import (
    CashFlowSchedule,
    build_cash_flow_schedule,
    calculate_mirr,
)
from worldenergydata.economics.field_valuation import (
    economic_life,
    modified_hyperbolic_rate,
    tax_deductions,
)


def _schedule(revenue):
    return CashFlowSchedule(
        years=[0, 1, 2],
        capex=[10.0, 0.0, 0.0],
        revenue=revenue,
        opex=[0.0, 0.0, 0.0],
        carbon_cost=[0.0, 0.0, 0.0],
    )


def test_mirr_hand_case():
    # Net flows -10, 6, 6 at 10 %: PV- = 10, FV+ = 6 * 1.1 + 6 = 12.6,
    # MIRR = (12.6 / 10) ** (1 / 2) - 1 = 0.122497.
    result = calculate_mirr(_schedule([0.0, 6.0, 6.0]), 0.10, 0.10)
    assert result.pv_negatives == pytest.approx(10.0)
    assert result.fv_positives == pytest.approx(12.6)
    assert result.mirr == pytest.approx(math.sqrt(1.26) - 1.0)


@pytest.mark.parametrize("field", ["capex", "revenue", "opex", "carbon_cost"])
def test_schedule_refuses_missing_amount(field):
    # On main a NaN net flow fell out of both MIRR sums: revenue[2] = NaN
    # gave MIRR = (6.6 / 10) ** 0.5 - 1 = -0.188 instead of an error.
    values = dict(
        years=[0, 1, 2],
        capex=[10.0, 0.0, 0.0],
        revenue=[0.0, 6.0, 6.0],
        opex=[0.0, 0.0, 0.0],
        carbon_cost=[0.0, 0.0, 0.0],
    )
    values[field] = [values[field][0], values[field][1], math.nan]
    with pytest.raises(ValueError, match=field):
        CashFlowSchedule(**values)


_BUILD = dict(
    years=[0, 1],
    production_boe_per_year=[0.0, 100.0],
    oil_price_usd_per_boe=50.0,
    opex_usd_per_boe=10.0,
    capex_by_year=[1000.0, 0.0],
    carbon_cost_usd_per_tonne=20.0,
    scope1_tco2_per_boe=0.02,
    scope2_tco2_per_boe=0.01,
)


def test_build_schedule_hand_case():
    # 100 boe: revenue 100 * 50 = 5000, opex 100 * 10 = 1000,
    # emissions 100 * (0.02 + 0.01) = 3 t, carbon cost 3 * 20 = 60.
    schedule = build_cash_flow_schedule(**_BUILD)
    assert schedule.revenue == pytest.approx([0.0, 5000.0])
    assert schedule.opex == pytest.approx([0.0, 1000.0])
    assert schedule.emission_tco2_per_period == pytest.approx([0.0, 3.0])
    assert schedule.carbon_cost == pytest.approx([0.0, 60.0])


@pytest.mark.parametrize(
    "name, value",
    [
        ("production_boe_per_year", [0.0, -100.0]),
        ("production_boe_per_year", [0.0, math.nan]),
        ("oil_price_usd_per_boe", math.nan),
        ("opex_usd_per_boe", -10.0),
        ("carbon_cost_usd_per_tonne", -20.0),
        ("scope1_tco2_per_boe", -0.02),
        ("scope2_tco2_per_boe", -0.01),
        ("scope2_tco2_per_boe", math.nan),
    ],
)
def test_build_schedule_refuses_bad_input(name, value):
    with pytest.raises(ValueError, match=name):
        build_cash_flow_schedule(**{**_BUILD, name: value})


def test_build_schedule_keeps_signed_price():
    # A negative price is a real (if rare) market value: revenue -5 * 100.
    schedule = build_cash_flow_schedule(**{**_BUILD, "oil_price_usd_per_boe": -5.0})
    assert schedule.revenue == pytest.approx([0.0, -500.0])


def test_economic_life_hand_case():
    # Margins 4, 4, 4, -1: the last positive year is the third, so life = 3.
    assert economic_life([5.0, 5.0, 5.0, 1.0], [1.0, 1.0, 1.0, 2.0]) == 3


@pytest.mark.parametrize("name", ["revenue", "opex"])
def test_economic_life_refuses_missing_year(name):
    # On main a NaN in year 3 ended the life after year 2 (returned 2).
    revenue, opex = [5.0, 5.0, 5.0, 1.0], [1.0, 1.0, 1.0, 2.0]
    (revenue if name == "revenue" else opex)[2] = math.nan
    with pytest.raises(ValueError, match=name):
        economic_life(revenue, opex)


def test_modified_hyperbolic_hand_case():
    # q = 100 * (1 + 0.5 * 0.5 * 1) ** (-1 / 0.5) = 100 / 1.25 ** 2 = 64.
    assert float(modified_hyperbolic_rate(1.0, 100.0, 0.5, 0.5)) == pytest.approx(64.0)


@pytest.mark.parametrize(
    "kwargs, name",
    [
        (dict(b=-0.5), "b"),  # main returned 0.0 at two years
        (dict(terminal_decline=math.nan), "terminal_decline"),
        (dict(nominal_decline=-0.5), "nominal_decline"),
        (dict(initial_rate=math.nan), "initial_rate"),
    ],
)
def test_modified_hyperbolic_refuses_bad_input(kwargs, name):
    args = dict(initial_rate=100.0, nominal_decline=0.5, b=0.5, terminal_decline=0.0)
    with pytest.raises(ValueError, match=name):
        modified_hyperbolic_rate(2.0, **{**args, **kwargs})


def test_tax_deductions_hand_case():
    # 40 % of 10 expensed in year 0 (4); the other 6 over two years (3 + 3).
    assert tax_deductions([10.0, 0.0, 0.0], 0.4, 2).tolist() == pytest.approx(
        [7.0, 3.0, 0.0]
    )


@pytest.mark.parametrize(
    "args, name",
    [
        (([10.0, 0.0, 0.0], 0.4, -1), "amortisation_years"),  # main: [4, 0, 0]
        (([10.0, 0.0, 0.0], 0.4, 0), "amortisation_years"),
        (([10.0, 0.0, 0.0], -0.4, 2), "expensed_fraction"),
        (([10.0, 0.0, 0.0], 1.5, 2), "expensed_fraction"),
        (([10.0, math.nan, 0.0], 0.4, 2), "capex"),
    ],
)
def test_tax_deductions_refuses_bad_input(args, name):
    with pytest.raises(ValueError, match=name):
        tax_deductions(*args)
