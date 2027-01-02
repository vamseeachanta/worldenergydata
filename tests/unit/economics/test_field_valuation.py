"""Field valuation building blocks against hand-checkable results."""

from fractions import Fraction

import numpy as np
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
    payback_years,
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


@pytest.mark.parametrize(
    "limit, response, name",
    [
        ([], [1.0, 0.5, 0.25], "max_wells_per_year"),
        ([1.0, 1.0], [1.0, 0.5, 0.25], "max_wells_per_year"),
        ([1.0, 1.0, 1.0, 1.0], [1.0, 0.5, 0.25], "max_wells_per_year"),
        ([1.0, 1.0, 1.0], [], "response"),
        ([1.0, 1.0, 1.0], [1.0, 0.5], "response"),
        (np.ones(3, dtype=np.int32), [1.0], "response"),
        (np.int32(1), [1.0, 0.5, 0.25], "max_wells_per_year"),
        ([1.0, 1.0, 1.0], 1.0, "response"),
        ([1.0, 1.0, 1.0], [[1.0, 0.5, 0.25]], "response"),
    ],
)
def test_decline_offset_programme_refuses_mismatched_lengths(limit, response, name):
    # Short arrays used to be indexed past their end (IndexError).
    with pytest.raises(ValueError, match=rf"^{name} must have "):
        decline_offset_programme([0.5, 0.5, 0.5], 1.0, limit, response)


@pytest.mark.parametrize("existing", [np.float64(0.5), [[0.5, 0.5, 0.5]]])
def test_decline_offset_programme_refuses_existing_not_one_value_per_year(existing):
    with pytest.raises(ValueError, match=r"^existing must be one value per year"):
        decline_offset_programme(existing, 1.0, [1.0], [1.0])


def test_decline_offset_programme_takes_a_response_longer_than_the_years():
    # On the edge: response exactly n long, and one longer, give the same wells.
    exact = decline_offset_programme([0.5, 0.5, 0.5], 1.0, [9, 9, 9], [1, 0.5, 0.25])
    longer = decline_offset_programme(
        [0.5, 0.5, 0.5], 1.0, [9, 9, 9], [1, 0.5, 0.25, 0.1]
    )
    np.testing.assert_allclose(exact, longer)


def test_a_masked_year_is_refused_not_taken_as_its_stored_value():
    capex = np.ma.array([1.0, 2.0, 3.0], mask=[False, True, False])
    with pytest.raises(ValueError, match=r"^capex\[1\] is masked \(missing\)$"):
        tax_deductions(capex, 0.5, 2)
    # An unmasked masked array is still taken.
    plain = np.ma.array([1.0, 2.0, 3.0], mask=False)
    np.testing.assert_allclose(tax_deductions(plain, 1.0, 2), [1.0, 2.0, 3.0])


@pytest.mark.parametrize(
    "flow, rate, offset, name",
    [
        ([-1, 2], 0.1, -10000, "first_year_offset"),
        ([1] * 30, -1 + 1e-12, 0, "rate"),
        ([1], Fraction(1, 10**400) - 1, 0, "rate"),
        ([1, 2, 10**400], 0, 0, r"cash_flow\[2\]"),
        ([1e308, 1e308], 0, 0, "cash_flow"),
        ([np.nan] * 3, 0, 0, r"cash_flow\[0\]"),
    ],
)
def test_npv_names_unrepresentable_inputs(flow, rate, offset, name):
    with pytest.raises(ValueError, match=name):
        mid_year_npv(flow, rate, offset)


def test_npv_zero_rate_with_largest_float_as_integer_offset():
    assert mid_year_npv([np.int32(4), -2, 1], 0, 2**1024 - 2**971) == 3


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.array(1, mask=True),
        None,
        np.nan,
        np.timedelta64(1, "D"),
        np.datetime64("2000"),
        1j,
        "oops",
    ],
)
def test_valuation_rejects_non_amounts_before_conversion(bad):
    with pytest.raises(ValueError, match="cash_flow"):
        mid_year_npv([1, bad, 2], 0)
    with pytest.raises(ValueError, match="rate"):
        mid_year_npv([1], bad)
    with pytest.raises(ValueError, match="first_year_offset"):
        mid_year_npv([1], 0, bad)
    with pytest.raises(ValueError, match="expensed_fraction"):
        tax_deductions([1], bad, 1)


def test_fraction_scalars_give_float_profiles_and_tax():
    half, two = Fraction(1, 2), Fraction(2)
    deductions = tax_deductions([8, 0], half, two)
    cash = after_tax_cash_flow([8], [2], [0], [0], half)
    well = single_well_response(two, Fraction(0), half, two)
    hub = ramp_plateau_decline(Fraction(730), two, half, half, half, Fraction(3))
    for values in (deductions, cash.tax, well, hub):
        assert values.dtype == float
    assert deductions.tolist() == [6, 2]
    assert cash.tax.tolist() == [3]
    assert well.tolist() == [1, 2]
    assert hub.sum() == pytest.approx(2)


def test_payback_interpolates_inside_the_recovery_year():
    # Cumulative -100, -40, +20: the 40 left after year 1 is recovered at
    # 60 a year, so payback is 2 + 40/60 years from the start of year 0.
    assert payback_years([-100, 60, 60]) == pytest.approx(2 + 40 / 60, abs=1e-12)
    # Recovered exactly at the end of year 2 (t = 3).
    assert payback_years([-100, 50, 50]) == pytest.approx(3.0, abs=1e-12)
    # Two spend years: cumulative -50, -100, -20, +60 gives 3 + 20/80.
    assert payback_years([-50, -50, 80, 80]) == pytest.approx(3.25, abs=1e-12)


def test_payback_reports_the_first_recovery_and_none_when_never_recovered():
    # Late abandonment turns the cumulative negative again after year 2;
    # the first recovery is still the payback.
    assert payback_years([-100, 60, 60, -50]) == pytest.approx(2 + 40 / 60)
    assert payback_years([-100, 30, 30]) is None
    # Nothing to recover: no cumulative below zero.
    assert payback_years([10, 10]) == 0.0
    assert payback_years([]) is None
    assert payback_years([0.0, 0.0]) is None


def test_payback_refuses_missing_years_and_a_table():
    with pytest.raises(ValueError, match=r"cash_flow\[1\]"):
        payback_years([-100, np.nan, 60])
    with pytest.raises(ValueError, match="one year per entry"):
        payback_years([[-100, 60], [60, 60]])
