"""Value drivers of a field case (aceengineer-website#828) against hand checks.

The base case is the tool example of the Deckhand tool ``after_tax_field_value``
(aceengineer-website#819): invented inputs, NPV 58.81478818793923 USD million
at 10 % and IRR 40.04038605261441 %.
"""

import numpy as np
import pytest

from worldenergydata.economics.field_value_drivers import (
    DRIVERS,
    FieldCase,
    field_npv,
    value_drivers,
)


def _case(**changes):
    base = dict(
        production_mmbbl=[0, 2, 1.5, 1, 0.5],
        price_usd_per_bbl=[70] * 5,
        opex_usd_million=[0, 20, 18, 16, 14],
        capex_usd_million=[150, 0, 0, 0, 0],
        abandonment_usd_million=[0, 0, 0, 0, 10],
        tax_rate=0.21,
        expensed_fraction=0.85,
        amortisation_years=5,
        discount_rate=0.10,
    )
    base.update(changes)
    return FieldCase(**base)


def _mid_year_pv(flows, rate):
    return sum(f / (1 + rate) ** (i + 0.5) for i, f in enumerate(flows))


def test_base_npv_is_the_after_tax_field_value_tool_example():
    # Net flows of the tool example, worked by hand: revenue 0, 140, 105, 70,
    # 35; deductions 132 then 4.5; tax 21 % of revenue - opex - abandonment -
    # deductions.
    net = [-122.28, 95.745, 69.675, 43.605, 9.635]
    assert field_npv(_case()) == pytest.approx(_mid_year_pv(net, 0.10), rel=1e-12)
    assert field_npv(_case()) == pytest.approx(58.81478818793923, rel=1e-12)


def test_price_break_even_is_the_closed_form_of_an_affine_npv():
    # Tax is linear in revenue (losses lower tax at once), so NPV(f) =
    # NPV(1) + (f - 1)(1 - t) PV(revenue) and f* = 1 - NPV(1) / ((1 - t) PV(rev)).
    pv_revenue = _mid_year_pv([0, 140, 105, 70, 35], 0.10)
    expected = 1 - 58.81478818793923 / ((1 - 0.21) * pv_revenue)
    result = value_drivers(_case())
    assert result.break_even["price"] == pytest.approx(expected, rel=1e-10)
    # Price and production enter only as their product.
    assert result.break_even["production"] == pytest.approx(expected, rel=1e-10)
    assert field_npv(_case(price_usd_per_bbl=[70 * expected] * 5)) == pytest.approx(
        0.0, abs=1e-9
    )


def test_discount_rate_break_even_is_the_irr():
    result = value_drivers(_case())
    assert result.break_even["discount_rate"] == pytest.approx(
        0.4004038605261441, rel=1e-9
    )


def test_tax_rate_break_even_is_pre_tax_pv_over_taxable_pv():
    # NPV(t) = PV(pre-tax flow) - t PV(taxable income), so t* is their ratio.
    # Taxable income: revenue - opex - abandonment - deductions (132, then 4.5).
    pv_pre_tax = _mid_year_pv([-150, 120, 87, 54, 11], 0.10)
    pv_taxable = _mid_year_pv([-132, 115.5, 82.5, 49.5, 6.5], 0.10)
    assert pv_pre_tax - 0.21 * pv_taxable == pytest.approx(58.81478818793923)
    result = value_drivers(_case())
    assert result.break_even["tax_rate"] == pytest.approx(
        pv_pre_tax / pv_taxable, rel=1e-10
    )


def test_no_break_even_tax_rate_when_the_pre_tax_value_is_negative():
    # At 30 USD/bbl the pre-tax PV is negative: no rate from 0 to 1 gives NPV 0.
    case = _case(price_usd_per_bbl=[30] * 5)
    assert field_npv(_case(price_usd_per_bbl=[30] * 5, tax_rate=0.0)) < 0
    result = value_drivers(case)
    assert result.break_even["tax_rate"] is None
    assert result.break_even["discount_rate"] is None
    assert result.single_negative == list(DRIVERS)


def test_each_end_equals_a_direct_run_and_ranking_is_by_swing():
    result = value_drivers(_case(), step=0.2)
    rows = {row.driver: row for row in result.equal_step}
    assert set(rows) == set(DRIVERS)
    assert rows["opex"].npv_low_usd_million == pytest.approx(
        field_npv(_case(opex_usd_million=[0, 16, 14.4, 12.8, 11.2])), rel=1e-12
    )
    assert rows["capex"].npv_high_usd_million == pytest.approx(
        field_npv(_case(capex_usd_million=[180, 0, 0, 0, 0])), rel=1e-12
    )
    assert rows["discount_rate"].npv_high_usd_million == pytest.approx(
        field_npv(_case(discount_rate=0.12)), rel=1e-12
    )
    swings = [row.swing_usd_million for row in result.equal_step]
    assert swings == sorted(swings, reverse=True)
    # Price and production at +/-20 % move revenue alike and lead the ranking.
    assert {r.driver for r in result.equal_step[:2]} == {"price", "production"}


def test_user_ranges_replace_the_step_and_match_direct_runs():
    result = value_drivers(
        _case(), ranges={"price": (0.5, 1.2), "tax_rate": (0.0, 0.35)}
    )
    rows = {row.driver: row for row in result.user_range}
    assert set(rows) == {"price", "tax_rate"}
    assert rows["price"].npv_low_usd_million == pytest.approx(
        field_npv(_case(price_usd_per_bbl=[35] * 5)), rel=1e-12
    )
    assert rows["tax_rate"].npv_high_usd_million == pytest.approx(
        field_npv(_case(tax_rate=0.35)), rel=1e-12
    )


def test_pair_that_turns_value_negative_when_neither_alone_does():
    ranges = {"price": (0.8, 1.0), "capex": (1.0, 1.3)}
    result = value_drivers(_case(), ranges=ranges)
    price_low = field_npv(_case(price_usd_per_bbl=[56.0] * 5))
    capex_high = field_npv(_case(capex_usd_million=[195, 0, 0, 0, 0]))
    both = field_npv(
        _case(price_usd_per_bbl=[56.0] * 5, capex_usd_million=[195, 0, 0, 0, 0])
    )
    assert price_low > 0 and capex_high > 0 and both < 0
    assert len(result.negative_pairs) == 1
    pair = result.negative_pairs[0]
    assert (pair.first, pair.second) == ("price", "capex")
    assert (pair.first_value, pair.second_value) == (0.8, 1.3)
    assert pair.npv_usd_million == pytest.approx(both, rel=1e-12)


@pytest.mark.parametrize(
    "kwargs, match",
    [
        (dict(ranges={"royalty": (0.9, 1.1)}), "royalty"),
        (dict(ranges={"price": (1.1, 0.9)}), "price"),
        (dict(ranges={"opex": (-0.1, 1.1)}), "opex"),
        (dict(step=0.0), "step"),
        (dict(step=1.0), "step"),
    ],
)
def test_refuses_impossible_driver_inputs_by_name(kwargs, match):
    with pytest.raises(ValueError, match=match):
        value_drivers(_case(), **kwargs)


def test_refuses_profiles_of_unequal_length():
    with pytest.raises(ValueError, match="opex_usd_million"):
        field_npv(_case(opex_usd_million=[0, 20, 18]))


def test_refuses_a_missing_price_year():
    with pytest.raises(ValueError, match="price_usd_per_bbl"):
        field_npv(_case(price_usd_per_bbl=[70, 70, np.nan, 70, 70]))
