"""Independent examples for the shared time-zero discounting convention."""

import numpy as np
import pytest

from worldenergydata.common.finance import (
    discounted_cash_flows,
    internal_rate_of_return,
    internal_rates_of_return,
    net_present_value,
    payback_point,
    select_internal_rate,
)


def test_published_npv_example():
    """NumPy Financial 1.0.0, npv Examples (2019), rounds to five decimals.

    https://raw.githubusercontent.com/numpy/numpy-financial/v1.0.0/numpy_financial/_financial.py
    Inputs: rate=.08; flows=[-40000, 5000, 8000, 12000, 30000].
    Published answer=3065.22267, with half a last-place rounding allowance.
    """
    assert net_present_value([-40000, 5000, 8000, 12000, 30000], 0.08) == (
        pytest.approx(3065.22267, rel=0, abs=0.000005)
    )


def test_discounted_components_and_time_zero():
    """Hand calculation: [-100,121]/[1,1.1]=[-100,110]; sum=10.

    Synthetic inputs; NumPy Financial 1.0.0 npv Notes defines the equation.
    """
    np.testing.assert_allclose(discounted_cash_flows([-100, 121], 0.1), [-100, 110])
    assert net_present_value([-100, 121], 0.1) == pytest.approx(10)


@pytest.mark.parametrize("rate", [0, 0.1, -0.5])
def test_empty_and_single_flow(rate):
    """Empty sum=0; a single time-zero flow=-100 for every chosen rate."""
    assert net_present_value([], rate) == 0
    assert net_present_value([-100], rate) == -100


def test_leading_zero_is_a_period():
    """Hand calculation at r=1: [0,-100,400] -> 0-50+100=50."""
    assert net_present_value([0, -100, 400], 1) == 50


def from_rates(*rates, scale=-100.0):
    """Cash flow scale * prod(1 - (1 + r) x), whose rates are exactly ``rates``."""
    flows = np.array([scale])
    for rate in rates:
        flows = np.convolve(flows, [1.0, -(1.0 + rate)])
    return flows


def test_published_irr_example():
    """NumPy Financial 1.0.0, irr Examples (2019): 0.28095, rounded to five decimals."""
    flows = [-100, 39, 59, 55, 20]
    assert internal_rate_of_return(flows) == pytest.approx(0.28095, rel=0, abs=0.000005)


def test_every_rate_is_found():
    rates = internal_rates_of_return(from_rates(0.1, 0.2))
    assert rates == pytest.approx([0.1, 0.2], abs=1e-9)
    assert internal_rates_of_return(from_rates(-0.3, 0.05, 1.0)) == pytest.approx(
        [-0.3, 0.05, 1.0], abs=1e-9
    )


def test_the_only_rate_at_or_above_zero_is_chosen():
    """-0.2 is closer to zero than 0.5; NumPy Financial would return it (#2419)."""
    rate, others = select_internal_rate(internal_rates_of_return(from_rates(0.5, -0.2)))
    assert rate == pytest.approx(0.5, abs=1e-9)
    assert others == pytest.approx([-0.2], abs=1e-9)


@pytest.mark.parametrize("rate", [0.0, 0.07, 0.1, 0.25, 1.0, -0.2])
def test_a_repeated_root_is_one_rate(rate):
    """-100 (1 - (1 + r) x)**2 is zero at r only, where the NPV touches zero."""
    assert internal_rates_of_return(from_rates(rate, rate)) == pytest.approx(
        [rate], abs=1e-7
    )


def test_a_single_negative_rate_is_kept():
    assert internal_rate_of_return([-100, 80]) == pytest.approx(-0.2, abs=1e-12)


def test_break_even_counts_as_zero():
    assert internal_rate_of_return([-100, 30, 70]) == pytest.approx(0.0, abs=1e-12)


@pytest.mark.parametrize("rates", [(0.1, 0.2), (-0.1, -0.2)])
def test_no_unique_rate_is_refused_and_listed(rates):
    with pytest.raises(ValueError, match="not unique") as excinfo:
        internal_rate_of_return(from_rates(*rates))
    for rate in rates:
        assert f"{rate:g}" in str(excinfo.value)


@pytest.mark.parametrize("flows", [[], [-100], [-100, -1], [0, 0], [100, -300, 250]])
def test_no_rate_is_refused(flows):
    with pytest.raises(ValueError, match="no rate"):
        internal_rate_of_return(flows)


def test_single_column_is_one_cash_flow_per_period():
    """#2502: a column must discount once per period, without broadcasting."""
    flows = np.array([[-100.0], [121.0]])
    assert net_present_value(flows, 0) == 21
    np.testing.assert_allclose(discounted_cash_flows(flows, 0.1), [-100, 110])
    rate = internal_rate_of_return(flows)
    assert rate == pytest.approx(0.21)
    assert net_present_value(flows, rate) == pytest.approx(0)
    delayed = np.vstack(([0], flows))
    assert net_present_value(delayed, 0.1) == pytest.approx(10 / 1.1)


@pytest.mark.parametrize(
    "calculate", [net_present_value, internal_rate_of_return, payback_point]
)
def test_multiple_cash_flow_columns_cannot_be_one_stream(calculate):
    args = (0.1,) if calculate is net_present_value else ()
    with pytest.raises(ValueError, match="single"):
        calculate([[-100, -200], [121, 242]], *args)
