"""Value drivers of a field case (aceengineer-website#828) against hand checks.

The base case is the tool example of the Deckhand tool ``after_tax_field_value``
(aceengineer-website#819): invented inputs, NPV 58.81478818793923 USD million
at 10 % and IRR 40.0403860526144 %.
"""

import datetime as dt
from dataclasses import replace

import numpy as np
import pytest

from worldenergydata.economics.field_value_drivers import (
    DRIVERS,
    FieldCase,
    discount_rate_roots,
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
        0.400403860526144, rel=1e-9
    )


def test_full_tax_leaves_only_deductions_minus_capex():
    # At 100% tax, net = deductions - capex, independent of operating margin.
    result = value_drivers(_case(tax_rate=1.0))
    assert result.base_npv_usd_million == pytest.approx(
        _mid_year_pv([-18, 4.5, 4.5, 4.5, 4.5], 0.10)
    )
    for driver in ("price", "production", "opex", "abandonment"):
        assert result.break_even[driver] is None
    assert result.break_even["capex"] == 0.0


def test_nearly_full_tax_preserves_a_small_nonzero_price_slope():
    # Deductions of 1 in each year and y = 2 give the numerator
    # 2(-2 + t) + t + (1 - t)f. Its zero is f = 3 + 1/(1 - t).
    case = FieldCase([0, 1], [1, 1], [0, 0], [2, 0], [0, 0], 0.999999999999, 0, 2, 1)
    assert value_drivers(case).break_even["price"] == 10**12 + 3


@pytest.mark.parametrize(
    "changes",
    [
        dict(expensed_fraction=1, discount_rate=0.05),
        dict(expensed_fraction=1, discount_rate=0.08),
        dict(expensed_fraction=1, discount_rate=0.10),
        dict(capex_usd_million=np.zeros(5, dtype=np.int32)),
    ],
)
def test_tax_break_even_is_exactly_one_when_deductions_equal_capex(changes):
    # Taxable and pre-tax flows coincide, so NPV(t) = (1 - t) * NPV(0).
    result = value_drivers(_case(**changes))
    assert result.break_even["tax_rate"] == 1.0


def test_tax_root_just_above_one_is_out_of_range():
    # At 30 USD/bbl the pre-tax PV is negative. Delaying even a tiny part
    # of the deduction leaves PV negative at 100% tax, too.
    case = _case(price_usd_per_bbl=[30] * 5, expensed_fraction=np.nextafter(1.0, 0.0))
    assert value_drivers(case).break_even["tax_rate"] is None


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


def test_pair_tries_all_four_end_combinations():
    # Both discount-rate ends lower the base NPV and 12 % is the worse one
    # alone, but at price factor 0.8 the 8 % end is lower. Hand check, with
    # everything expensed at once so each flow is (1 - 0.21) times pre-tax,
    # discounted from mid-year: price 0.8 gives -0.692017 at 8 %, 0.501596
    # at 10 % and 1.183358 at 12 % (USD million).
    case = FieldCase(
        [0, 1, 0.5, 0.25, 0.12, 0.06, 0.03, 0.02, 0.01, 0.01],
        [100] * 10,
        [0] + [3] * 9,
        [89] + [0] * 9,
        [0] * 9 + [62],
        0.21,
        1,
        5,
        0.10,
    )
    result = value_drivers(
        case, ranges={"price": (0.8, 1.2), "discount_rate": (0.08, 0.12)}
    )
    assert result.single_negative == []
    assert len(result.negative_pairs) == 1
    pair = result.negative_pairs[0]
    assert (pair.first, pair.second) == ("price", "discount_rate")
    assert (pair.first_value, pair.second_value) == (0.8, 0.08)
    assert pair.npv_usd_million == pytest.approx(-0.692017, abs=1e-6)
    direct = field_npv(replace(case, discount_rate=0.08, price_usd_per_bbl=[80] * 10))
    assert pair.npv_usd_million == pytest.approx(direct, rel=1e-12)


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


# --- Round 2: empty horizon, several discount-rate roots, missing inputs ---

# The #872 regression case: net flows -10, 87, -230, 168. With x = 1/(1 + r)
# the NPV is x**0.5 * 168 (x - 1/1.2)(x - 1/3.5)(x - 1/4): zero at 20 %,
# 250 % and 300 %.
_THREE_ROOTS = dict(
    production_mmbbl=(0, 1, 0, 2),
    price_usd_per_bbl=(100, 100, 100, 100),
    opex_usd_million=(0, 13, 0, 22),
    capex_usd_million=(10, 0, 230, 0),
    abandonment_usd_million=(0, 0, 0, 10),
    tax_rate=0,
    expensed_fraction=1,
    amortisation_years=1,
)


def test_refuses_an_empty_horizon_by_name():
    with pytest.raises(ValueError, match="production_mmbbl.*at least one year"):
        field_npv(FieldCase((), (), (), (), (), 0.21, 0.85, 5, 0.10))
    with pytest.raises(ValueError, match="at least one year"):
        value_drivers(FieldCase((), (), (), (), (), 0.21, 0.85, 5, 0.10))


def test_several_discount_rate_roots_give_no_single_break_even():
    case = _case(**_THREE_ROOTS)
    for rate in (0.2, 2.5, 3.0):
        assert field_npv(replace(case, discount_rate=rate)) == pytest.approx(
            0.0, abs=1e-9
        )
    result = value_drivers(case)
    assert result.discount_rate_roots == pytest.approx((0.2, 2.5, 3.0), rel=1e-9)
    assert result.break_even["discount_rate"] is None


def test_two_root_flow_lists_both_and_a_unique_root_is_the_break_even():
    # -100 + 230 x - 132 x**2 = -132 (x - 1/1.1)(x - 1/1.2): 10 % and 20 %.
    assert discount_rate_roots([-100, 230, -132]) == pytest.approx((0.1, 0.2), rel=1e-9)
    result = value_drivers(_case())
    assert result.discount_rate_roots == pytest.approx((0.400403860526144,))
    assert result.break_even["discount_rate"] == result.discount_rate_roots[0]
    # No root on 0 % to 500 %, and no root for an all-zero flow.
    assert value_drivers(_case(price_usd_per_bbl=[30] * 5)).discount_rate_roots == ()
    assert discount_rate_roots([0, 0, 0]) == ()
    # Ends of the interval: 0 % for (-1, 1) and 500 % for (-1, 6).
    assert discount_rate_roots([-1, 1]) == pytest.approx((0.0,), abs=1e-12)
    assert discount_rate_roots([-1, 6]) == pytest.approx((5.0,), rel=1e-12)
    assert discount_rate_roots([-1, 6.1]) == ()


@pytest.mark.parametrize(
    "kwargs, match",
    [
        (dict(step=None), "step is missing"),
        (dict(step=np.nan), "step"),
        (dict(ranges={"price": (None, 1.2)}), "price low is missing"),
        (dict(ranges={"price": (0.8, None)}), "price high is missing"),
        (dict(ranges={"price": None}), "price range is missing"),
        (dict(ranges={"price": (0.8,)}), "price range must be a"),
        (dict(ranges={"price": (0.8, np.nan)}), "price high"),
        (dict(ranges={"price": (0.8, np.ma.masked)}), "price high is missing"),
        (dict(ranges={None: (0.8, 1.2)}), "not a driver"),
    ],
)
def test_refuses_missing_step_and_range_inputs_by_name(kwargs, match):
    with pytest.raises(ValueError, match=match):
        value_drivers(_case(), **kwargs)


_NOT_REAL = [
    True,
    np.bool_(True),
    np.timedelta64(1, "D"),
    dt.timedelta(days=1),
    dt.datetime(2026, 1, 1),
    np.datetime64("2026-01-01"),
    0.2 + 0j,
    np.complex128(0.2),
    "0.2",
    "abc",
]


@pytest.mark.parametrize("value", _NOT_REAL, ids=repr)
def test_refuses_a_non_real_step_range_end_or_scalar_by_name(value):
    with pytest.raises(TypeError, match="step"):
        value_drivers(_case(), step=value)
    with pytest.raises(TypeError, match="price low"):
        value_drivers(_case(), ranges={"price": (value, 1.2)})
    with pytest.raises(TypeError, match="tax_rate"):
        field_npv(_case(tax_rate=value))
    with pytest.raises(TypeError, match="discount_rate"):
        value_drivers(_case(discount_rate=value))


@pytest.mark.parametrize("value", _NOT_REAL, ids=repr)
def test_refuses_a_non_real_profile_entry_by_name(value):
    with pytest.raises(TypeError, match=r"price_usd_per_bbl\[2\]"):
        field_npv(_case(price_usd_per_bbl=[70, 70, value, 70, 70]))


def test_refuses_missing_scalars_profiles_and_a_float_year_count():
    with pytest.raises(ValueError, match="tax_rate is missing"):
        field_npv(_case(tax_rate=None))
    with pytest.raises(ValueError, match=r"opex_usd_million\[1\] is missing"):
        field_npv(_case(opex_usd_million=[0, None, 18, 16, 14]))
    with pytest.raises(ValueError, match="capex_usd_million"):
        field_npv(_case(capex_usd_million=None))
    masked = np.ma.masked_array([70.0] * 5, mask=[0, 0, 1, 0, 0])
    with pytest.raises(ValueError, match="masked"):
        field_npv(_case(price_usd_per_bbl=masked))
    with pytest.raises(TypeError, match="amortisation_years must be an integer"):
        field_npv(_case(amortisation_years=5.0))


@pytest.mark.parametrize("evaluate", [field_npv, value_drivers])
def test_nan_amortisation_years_is_a_missing_value(evaluate):
    with pytest.raises(ValueError, match="amortisation_years"):
        evaluate(_case(amortisation_years=np.nan))


def test_numpy_integer_and_float_inputs_match_python_ones():
    case = _case(
        production_mmbbl=np.array([0, 2, 1.5, 1, 0.5], dtype=np.float32),
        price_usd_per_bbl=np.full(5, 70, dtype=np.int32),
        amortisation_years=np.int32(5),
        discount_rate=np.float64(0.10),
    )
    assert field_npv(case) == pytest.approx(58.81478818793923, rel=1e-9)
    result = value_drivers(
        case, step=np.float32(0.2), ranges={"price": (np.int32(0), 1)}
    )
    assert result.base_npv_usd_million == pytest.approx(58.81478818793923, rel=1e-9)


@pytest.mark.parametrize("tax_rate", [0.9, 1.0])
def test_equal_step_tax_end_is_capped_at_one(tax_rate):
    # Round 1 (automated review): 0.9 x 1.2 = 1.08 refused the whole call.
    result = value_drivers(_case(tax_rate=tax_rate), ranges={"price": (0.8, 1.2)})
    row = {r.driver: r for r in result.equal_step}["tax_rate"]
    assert row.low_input == pytest.approx(tax_rate * 0.8)
    assert row.high_input == 1.0
    assert row.npv_high_usd_million == pytest.approx(
        field_npv(_case(tax_rate=1.0)), rel=1e-12
    )


def test_repeated_root_alongside_simple_root_withholds_break_even():
    # With y = 1 + r, the numerator is -(5y - 6)(y - 2)**4.
    case = FieldCase(
        (0, 1, 0, 4, 0, 2),
        (100,) * 6,
        (0, 54, 0, 96, 0, 104),
        (5, 0, 168, 0, 272, 0),
        (0,) * 6,
        0,
        1,
        1,
        0.10,
    )
    for rate in (0.2, 1.0):
        assert field_npv(replace(case, discount_rate=rate)) == pytest.approx(
            0.0, abs=1e-12
        )
    result = value_drivers(case)
    assert result.break_even["discount_rate"] is None
    assert result.discount_rate_roots == pytest.approx((0.2, 1.0))


def test_fourfold_root_counts_once_even_with_zero_padding():
    # -(y - 2)**4 has just one distinct root. Padding scales NPV by 1/y.
    flow = np.array([0, -1, 8, -24, 32, -16, 0], dtype=np.int32)
    assert discount_rate_roots(flow) == (1.0,)


def test_close_distinct_rates_are_not_merged():
    # -(y - 2)(10_000_000 y - 20_000_001)
    assert discount_rate_roots([-10_000_000, 40_000_001, -40_000_002]) == (
        1.0,
        1.0000001,
    )


def test_near_zero_npv_is_not_a_root():
    # -(y - 2)**2 - 2**-44 is strictly negative.
    assert discount_rate_roots([-1, 4, -4 - 2**-44]) == ()


def test_root_just_outside_interval_is_not_clipped_to_endpoint():
    assert discount_rate_roots([-1, np.nextafter(6.0, np.inf)]) == ()


@pytest.mark.parametrize(
    "flow, index",
    [
        (np.ma.array([-100, 120], mask=[False, True]), 1),
        (np.ma.array([-100, 120], mask=True), 0),
        ([-100, np.ma.masked], 1),
        ([-100, None], 1),
        ([1, None, 3], 1),
        ([-100, np.nan], 1),
        (np.full(3, np.nan), 0),
        ([np.inf, 120], 0),
    ],
)
def test_root_input_refuses_missing_year_by_index(flow, index):
    with pytest.raises(ValueError, match=rf"cash_flow\[{index}\]"):
        discount_rate_roots(flow)


@pytest.mark.parametrize("flow", [None, [], 5, [[-100], [120]]])
def test_root_input_requires_a_nonempty_vector(flow):
    with pytest.raises(ValueError, match="cash_flow"):
        discount_rate_roots(flow)


@pytest.mark.parametrize("value", _NOT_REAL, ids=repr)
def test_root_input_refuses_non_real_year_before_conversion(value):
    with pytest.raises(TypeError, match=r"cash_flow\[1\]"):
        discount_rate_roots([-100, value])


@pytest.mark.parametrize("dtype", ["datetime64[ns]", "timedelta64[ns]"])
def test_root_input_preserves_temporal_array_types_during_validation(dtype):
    with pytest.raises(TypeError, match=r"cash_flow\[0\]"):
        discount_rate_roots(np.array([-100, 120], dtype=dtype))


@pytest.mark.parametrize("dtype", ["datetime64[ns]", "timedelta64[ns]"])
def test_profile_refuses_temporal_arrays_before_computing_net_flow(dtype):
    case = _case(price_usd_per_bbl=np.full(5, 70, dtype=dtype))
    with pytest.raises(TypeError, match=r"price_usd_per_bbl\[0\]"):
        value_drivers(case)


def test_root_input_preserves_integers_beyond_float_precision():
    # (2**53 + 1) / 2**53 - 1 = 2**-53.
    assert discount_rate_roots([-(2**53), 2**53 + 1]) == (2**-53,)


def test_profile_refuses_a_masked_value_in_a_python_list_as_missing():
    with pytest.raises(ValueError, match=r"price_usd_per_bbl\[1\]"):
        field_npv(_case(price_usd_per_bbl=[70, np.ma.masked, 70, 70, 70]))


@pytest.mark.parametrize("tax_rate", [0, 0.21])
def test_decimal_revenue_preserves_stationary_root_after_tax(tax_rate):
    # 0.68 * 75 - 9 = 42. Immediate expensing scales -(3y - 4)**2 (y - 2)
    # by 1 - tax_rate. Rounding revenue first can erase the double root.
    case = FieldCase(
        (0, 0.68, 0, 0.6),
        (75,) * 4,
        (0, 9, 0, 13),
        (9, 0, 64, 0),
        (0,) * 4,
        tax_rate,
        1,
        1,
        0.10,
    )
    result = value_drivers(case)
    assert result.break_even["discount_rate"] is None
    assert result.discount_rate_roots == pytest.approx((1 / 3, 1))


def test_fractional_deductions_preserve_repeated_rate_and_last_year_balance():
    # Deductions 3, 3, 3 + 112/3, 224/3 give net -7.5, 50, -280/3, 160/3.
    # The numerator is -(5/6)(3y - 4)**2 (y - 4).
    case = FieldCase(
        (0, 1, 0, 1),
        (100,) * 4,
        (0, 3, 3, 0),
        (9, 0, 112, 0),
        (0, 0, 0, 68),
        0.5,
        0,
        np.int32(3),
        0.10,
    )
    result = value_drivers(case)
    assert result.discount_rate_roots == pytest.approx((1 / 3, 3))
    assert result.break_even["discount_rate"] is None


@pytest.mark.parametrize("evaluate", [field_npv, value_drivers])
def test_missing_case_is_refused_by_name(evaluate):
    with pytest.raises(TypeError, match="case must be a FieldCase"):
        evaluate(None)


def test_scalar_array_is_not_a_range():
    with pytest.raises(ValueError, match="price range"):
        value_drivers(_case(), ranges={"price": np.array(0.8)})


def _zero_at_price_end_case():
    # 21 % tax, all capex expensed: at price factor 0.8 the net flows are
    # -15.8 and 17.38 = 1.1 x 15.8, so the NPV at 10 % is exactly 0.
    return FieldCase([0, 1], [0, 27.5], [0, 0], [20, 0], [0, 0], 0.21, 1, 1, 0.10)


def test_end_exactly_on_break_even_is_not_negative_and_keeps_its_pairs():
    case = _zero_at_price_end_case()
    result = value_drivers(
        case, ranges={"price": (0.8, 1.2), "discount_rate": (0.08, 0.12)}
    )
    assert result.break_even["price"] == pytest.approx(0.8, rel=1e-12)
    assert result.single_negative == []
    # By hand at 12 %: (-15.8 + 17.38 / 1.12) / 1.12 ** 0.5 = -0.266600.
    expected = (-15.8 + 17.38 / 1.12) / 1.12**0.5
    assert expected == pytest.approx(-0.266600, abs=5e-7)
    [pair] = result.negative_pairs
    assert (pair.first, pair.second) == ("price", "discount_rate")
    assert (pair.first_value, pair.second_value) == (0.8, 0.12)
    assert pair.npv_usd_million == pytest.approx(expected, rel=1e-12)


def test_full_tax_at_zero_discount_is_zero_not_negative_for_every_driver():
    # At 100 % tax net = deductions - capex, which sums to exactly 0
    # undiscounted for every profile factor; the float NPVs are about 1e-14.
    result = value_drivers(_case(tax_rate=1.0, discount_rate=0.0))
    assert result.base_npv_usd_million == pytest.approx(0.0, abs=1e-12)
    assert result.single_negative == []
    assert result.negative_pairs == []


def test_exact_zero_end_with_numpy_int32_and_float32_inputs():
    case = FieldCase(
        np.array([0, 1], dtype=np.int32),
        [np.int32(0), np.float64(27.5)],
        [0, 0],
        np.array([20, 0], dtype=np.int32),
        [0, 0],
        np.float64(0.21),
        np.int32(1),
        np.int32(1),
        np.float64(0.10),
    )
    result = value_drivers(
        case, ranges={"price": (0.8, 1.2), "discount_rate": (0.08, 0.12)}
    )
    assert result.single_negative == []
    assert [(p.first, p.second) for p in result.negative_pairs] == [
        ("price", "discount_rate")
    ]
