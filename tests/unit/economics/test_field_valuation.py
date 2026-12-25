"""Field valuation building blocks against hand-checkable results."""

from datetime import datetime, timedelta
from fractions import Fraction

import numpy as np
import pandas as pd
import pytest

from worldenergydata.economics.field_valuation import (
    after_tax_cash_flow,
    annual_average_rates,
    decline_offset_programme,
    economic_life,
    fit_normalised_decline,
    internal_rate_of_return,
    mid_year_npv,
    modified_hyperbolic_rate,
    programme_rate,
    ramp_plateau_decline,
    single_well_response,
    tax_deductions,
)


def test_fit_recovers_known_parameters_and_ignores_shut_in_months():
    time = np.arange(0, 10, 1 / 12)
    ratio = (1 + 0.5 * 0.2 * time) ** (-1 / 0.5)
    ratio[[5, 40]] = 0.0
    fit = fit_normalised_decline(time, ratio)
    assert fit.nominal_decline == pytest.approx(0.2, rel=1e-3)
    assert fit.b == pytest.approx(0.5, abs=1e-3)
    assert fit.n_points == len(time) - 2


def test_fit_needs_three_points():
    with pytest.raises(ValueError, match="three"):
        fit_normalised_decline([0, 1], [1, 0.9])


def test_exponential_annual_average_matches_integral():
    rates = annual_average_rates(1000.0, 0.1, 0.0, 0.0, 2)
    exact = 1000 * (1 - np.exp(-0.1)) / 0.1
    assert rates[0] == pytest.approx(exact, rel=1e-4)
    assert rates[1] == pytest.approx(exact * np.exp(-0.1), rel=1e-4)


def test_terminal_decline_is_continuous_and_caps_the_tail():
    # D(t) = 0.2 / (1 + 0.2 t) reaches 0.08 at t = 7.5 for b = 1.
    t = np.array([7.5 - 1e-9, 7.5 + 1e-9, 8.5])
    q = modified_hyperbolic_rate(t, 1.0, 0.2, 1.0, 0.08)
    assert q[0] == pytest.approx(0.4, rel=1e-6)
    assert q[1] == pytest.approx(q[0], rel=1e-6)
    assert q[2] / q[1] == pytest.approx(np.exp(-0.08), rel=1e-6)


def test_single_well_response_preserves_first_year_rate():
    response = single_well_response(1000.0, 0.2, 0.0, 5)
    assert response[0] == pytest.approx(500.0)
    assert response[1] == pytest.approx(500.0 * (1 + np.exp(-0.2)), rel=1e-4)
    assert programme_rate([1, 1], response)[1] == pytest.approx(
        response[0] + response[1]
    )


def test_programme_offsets_decline_without_growth():
    existing = annual_average_rates(100e3, 0.1, 0.0, 0.0, 12)
    response = single_well_response(10e3, 0.2, 0.0, 12)
    wells = decline_offset_programme(existing, 100e3, np.full(12, 50.0), response)
    total = existing + programme_rate(wells, response)
    assert total[1:].max() <= 100e3 * 1.015
    assert total[2:-1].min() >= 100e3 * 0.98
    capped = decline_offset_programme(existing, 100e3, np.full(12, 0.5), response)
    assert capped.max() == pytest.approx(0.5)


@pytest.mark.parametrize("volume", [60e6, 250e6, 400e6])
def test_new_hub_profile_recovers_the_stated_volume(volume):
    profile = ramp_plateau_decline(volume, 72_000, 0.5, 0.6, 0.12, 36)
    assert profile.sum() * 365 == pytest.approx(volume, rel=1e-6)
    assert profile.max() <= 72_000 * (1 + 1e-9)


def test_new_hub_profile_rejects_impossible_volume():
    with pytest.raises(ValueError):
        ramp_plateau_decline(5e9, 72_000, 0.5, 0.6, 0.12, 36)


def test_deductions_sum_to_capex():
    assert tax_deductions([100, 0, 50], 0.85, 5).sum() == pytest.approx(150)
    assert tax_deductions([100, 0, 0, 0, 0, 0], 0.85, 5)[0] == pytest.approx(88)


def test_after_tax_cash_flow_by_hand():
    cash = after_tax_cash_flow([100, 100], [20, 20], [50, 0], [0, 10], 0.21)
    assert cash.tax == pytest.approx([0.21 * 30, 0.21 * 70])
    assert cash.net == pytest.approx([30 - 6.3, 70 - 14.7])


def test_mid_year_npv_and_irr():
    assert mid_year_npv([100.0], 0.10) == pytest.approx(100 / 1.1**0.5)
    assert mid_year_npv([100.0], 0.10, 3) == pytest.approx(100 / 1.1**3.5)
    assert internal_rate_of_return([-100, 110]) == pytest.approx(0.10, abs=1e-6)
    assert internal_rate_of_return([-100, 50]) is None


@pytest.mark.parametrize(
    "cash_flow",
    [[], [0, 0], [0.0, -0.0], np.zeros(3, dtype=np.int32), np.array([], dtype=float)],
    ids=["empty", "zeros", "signed-zeros", "int32-zeros", "empty-array"],
)
def test_irr_is_undefined_for_an_empty_or_all_zero_stream(cash_flow):
    # NPV is 0 at every rate, so no rate is the IRR (#2757); brentq gave 0.0.
    assert internal_rate_of_return(cash_flow) is None


def test_irr_still_returns_a_root_that_lies_on_the_low_bound():
    # -100 + 100 is 0 at rate 0, the low end of the search: a real root.
    assert internal_rate_of_return([-100, 100]) == 0.0
    assert internal_rate_of_return(np.array([0, -100, 100], dtype=np.int32)) == 0.0


NAN = float("nan")
FLOWS = [-100.0, 60.0, 60.0]


def test_mid_year_npv_accepts_numpy_integers_and_a_series():
    # 100 / 1.1**3.5 = 71.6351...; int32 flows, offset and a float32 rate.
    value = mid_year_npv(np.array([100], dtype=np.int32), np.float32(0.1), np.int32(3))
    assert value == pytest.approx(100 / 1.1**3.5, rel=1e-6)
    assert mid_year_npv(pd.Series(FLOWS), 0.1) == pytest.approx(
        -100 / 1.1**0.5 + 60 / 1.1**1.5 + 60 / 1.1**2.5
    )
    assert mid_year_npv(FLOWS, -0.5, -1) == pytest.approx(
        -100 / 0.5**-0.5 + 60 / 0.5**0.5 + 60 / 0.5**1.5
    )
    # -100/1.1**0.5 + 60/1.1**1.5 + 60/1.1**2.5 = -95.346 + 52.007 + 47.279 = 3.940
    expected = -100 / 1.1**0.5 + 60 / 1.1**1.5 + 60 / 1.1**2.5
    assert mid_year_npv(FLOWS, Fraction(1, 10)) == pytest.approx(expected)
    # A 0-d array, as np.where or np.asarray returns, is one number.
    assert mid_year_npv(FLOWS, np.asarray(0.1)) == pytest.approx(expected)
    assert mid_year_npv(FLOWS, np.where(True, 0.1, 0.12)) == pytest.approx(expected)
    assert mid_year_npv(FLOWS, 0.1, np.array(0, dtype=np.int32)) == pytest.approx(
        expected
    )


def test_zero_d_arrays_are_accepted_by_every_scalar_check():
    assert annual_average_rates(1000.0, 0.1, 0.5, np.array(0.0), 2) == pytest.approx(
        annual_average_rates(1000.0, 0.1, 0.5, 0.0, 2)
    )
    # 10 x 0.5 = 5 expensed at once, the other 5 over 2 years: [7.5, 2.5].
    assert tax_deductions([10.0, 0.0], 0.5, np.array(2)) == pytest.approx([7.5, 2.5])


def test_a_list_of_zero_d_arrays_is_accepted_by_every_array_check():
    # np.where and np.asarray return 0-d arrays; a list of them is one year each.
    expected = -100 / 1.1**0.5 + 60 / 1.1**1.5 + 60 / 1.1**2.5  # 3.93993
    zero_d = [np.asarray(x) for x in FLOWS]
    assert mid_year_npv(zero_d, 0.1) == pytest.approx(expected)
    where = [np.where(True, x, 0.0) for x in FLOWS]
    assert mid_year_npv(where, 0.1) == pytest.approx(expected)
    int32 = [np.array(int(x), dtype=np.int32) for x in FLOWS]
    assert mid_year_npv(int32, 0.1) == pytest.approx(expected)
    # 110 / 1.1**1.5 = 100 / 1.1**0.5, so the IRR is 0.1.
    irr = internal_rate_of_return([np.array(-100.0), np.array(110.0)])
    assert irr == pytest.approx(0.10, abs=1e-6)
    # 10 x 0.5 = 5 expensed at once, the other 5 over 2 years: [7.5, 2.5].
    deductions = tax_deductions([np.array(10.0), 0.0], 0.5, 2)
    assert deductions == pytest.approx([7.5, 2.5])
    # Revenue 10 - opex 5 = 5 > 0 in year 0, then 4 - 5 < 0: a life of 1 year.
    assert economic_life([np.array(10.0), 4.0], [5.0, 5.0]) == 1
    wells = decline_offset_programme(
        [np.array(1.0), 0.5, 0.2], 2.0, [1, 1, 1], [1, 0.5, 0.2]
    )
    assert wells == pytest.approx([1, 1, 0])


@pytest.mark.parametrize(
    "entry",
    [
        np.array(True),
        np.array(1 + 0j),
        np.array(np.timedelta64(1, "D")),
        np.array(np.datetime64("2026-01-01")),
        np.array("60"),
        np.array(None, dtype=object),
        np.ma.masked_array(60.0, mask=True),
        np.ma.masked,
        np.array(np.nan),
    ],
    ids=[
        "0d-bool",
        "0d-complex",
        "0d-timedelta",
        "0d-datetime",
        "0d-text",
        "0d-none",
        "0d-masked",
        "masked-constant",
        "0d-nan",
    ],
)
def test_mid_year_npv_refuses_an_unusable_zero_d_year(entry):
    with pytest.raises(ValueError, match=r"cash_flow\[1\]"):
        mid_year_npv([-100.0, entry, 60.0], 0.1)


@pytest.mark.parametrize(
    "value",
    [
        10**400,  # finite, but no float holds it
        Fraction(10**400),
        np.array(True),
        np.array(1 + 0j),
        np.array(np.timedelta64(1, "D")),
        np.array(None, dtype=object),
        np.array(0.1, dtype=object),
        np.ma.masked_array(0.1, mask=True),
        np.array([0.1]),
    ],
    ids=[
        "int-10**400",
        "fraction-10**400",
        "0d-bool",
        "0d-complex",
        "0d-timedelta",
        "0d-none",
        "0d-object",
        "0d-masked",
        "1-element-array",
    ],
)
@pytest.mark.parametrize("argument", ["rate", "first_year_offset"])
def test_mid_year_npv_refuses_an_unusable_scalar_with_value_error(argument, value):
    with pytest.raises(ValueError, match=argument):
        mid_year_npv(FLOWS, **{"rate": 0.1, argument: value})


@pytest.mark.parametrize("rate", [NAN, np.float32("nan"), np.inf, -np.inf])
def test_mid_year_npv_refuses_a_missing_or_infinite_rate(rate):
    with pytest.raises(ValueError, match="rate"):
        mid_year_npv(FLOWS, rate)


@pytest.mark.parametrize(
    "cash_flow",
    [
        [-100.0, NAN, 60.0],
        [-100.0, np.inf, 60.0],
        [-100.0, None, 60.0],
        pd.Series([NAN, NAN, NAN]),  # a fully missing column
        np.ma.masked_array(FLOWS, mask=[False, True, False]),
    ],
    ids=["nan", "inf", "none", "all-missing-column", "masked"],
)
def test_mid_year_npv_refuses_a_missing_year(cash_flow):
    with pytest.raises(ValueError, match="cash_flow"):
        mid_year_npv(cash_flow, 0.1)


NOT_REAL = [
    True,
    np.bool_(False),
    None,
    "0.1",
    "abc",
    0.1 + 0j,
    np.complex128(0.1),
    datetime(2026, 1, 1),
    timedelta(days=1),
    np.datetime64("2026-01-01"),
    np.timedelta64(1, "D"),
    np.ma.masked,
]


@pytest.mark.parametrize("value", NOT_REAL, ids=repr)
@pytest.mark.parametrize("argument", ["rate", "first_year_offset"])
def test_mid_year_npv_refuses_a_non_real_scalar(argument, value):
    with pytest.raises(ValueError, match=argument):
        mid_year_npv(FLOWS, **{"rate": 0.1, argument: value})


@pytest.mark.parametrize("value", [v for v in NOT_REAL if v is not None], ids=repr)
def test_mid_year_npv_refuses_a_non_real_year(value):
    with pytest.raises(ValueError, match=r"cash_flow\[1\]"):
        mid_year_npv([-100.0, value, 60.0], 0.1)


@pytest.mark.parametrize(
    "cash_flow",
    [
        np.array([True, False]),
        np.array([1 + 0j, 2 + 0j]),
        np.array(["1.0", "2.0"]),
        np.array(["2026-01-01", "2027-01-01"], dtype="datetime64[ns]"),
        np.array([1, 2], dtype="timedelta64[ns]"),
        np.ones((3, 1)),  # a column would discount every flow three times
    ],
    ids=["bool", "complex", "text", "datetime", "timedelta", "column"],
)
def test_mid_year_npv_refuses_a_non_real_array(cash_flow):
    with pytest.raises(ValueError, match="cash_flow"):
        mid_year_npv(cash_flow, 0.1)


def test_irr_refuses_a_missing_year_or_bound():
    with pytest.raises(ValueError, match="cash_flow"):
        internal_rate_of_return([-100.0, NAN, 110.0])
    with pytest.raises(ValueError, match="rate"):
        internal_rate_of_return([-100.0, 110.0], low=NAN)


def test_economic_life_uses_last_positive_year():
    assert economic_life([10, 4, 10, 4], [5, 5, 5, 5]) == 3
    assert economic_life([1, 1], [5, 5]) == 0


@pytest.mark.parametrize(
    "value", [None, float("nan"), np.float32("inf"), np.array(np.nan)]
)
def test_a_missing_scalar_in_place_of_an_array_raises_value_error(value):
    # 0-d input: the error path used to index the 0-d array (IndexError).
    with pytest.raises(ValueError, match=r"^capex must be finite, got (nan|inf)$"):
        tax_deductions(value, 0.5, 2)
    with pytest.raises(ValueError, match=r"^revenue must be finite"):
        economic_life(value, [5.0])
    with pytest.raises(ValueError, match=r"^existing must be finite"):
        decline_offset_programme(value, 1.0, [1.0], [1.0])


def test_a_missing_entry_of_a_2d_array_names_its_flat_index_and_value():
    # A row used to be formatted in place of the entry.
    with pytest.raises(ValueError, match=r"^capex\[3\] must be finite, got nan$"):
        tax_deductions(np.array([[1.0, 2.0], [3.0, np.nan]]), 0.5, 2)


@pytest.mark.parametrize("position", [0, 2])
def test_a_missing_first_or_last_entry_names_its_index(position):
    capex = [1.0, 2.0, 3.0]
    capex[position] = None
    with pytest.raises(
        ValueError, match=rf"^capex\[{position}\] must be finite, got nan$"
    ):
        tax_deductions(capex, 0.5, 2)
    capex[position] = np.int32(7)
    assert tax_deductions(capex, 1.0, 1).tolist() == [float(x) for x in capex]
