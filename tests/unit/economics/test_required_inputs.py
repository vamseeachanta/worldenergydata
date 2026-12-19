"""Missing inputs must raise instead of giving a plausible number."""

import numpy as np
import pytest

from worldenergydata.economics import (
    breakeven_carbon_price,
    calculate_mirr,
    carbon_npv_curve,
)
from worldenergydata.economics.dcf import CashFlowSchedule


def _schedule(emissions=None, years=3):
    return CashFlowSchedule(
        years=list(range(years)),
        capex=[100.0] + [0.0] * (years - 1),
        revenue=[0.0] + [80.0] * (years - 1),
        opex=[0.0] * years,
        carbon_cost=[0.0] * years,
        emission_tco2_per_period=emissions,
    )


def test_carbon_results_need_emissions():
    with pytest.raises(ValueError, match="emission_tco2_per_period is required"):
        carbon_npv_curve(_schedule(), 0.1, np.array([0.0, 50.0]))
    with pytest.raises(ValueError, match="emission_tco2_per_period is required"):
        breakeven_carbon_price(_schedule(), 0.1)


def test_stated_zero_emissions_make_the_carbon_price_irrelevant():
    result = carbon_npv_curve(_schedule([0.0] * 3), 0.1, np.array([0.0, 50.0]))
    assert result.npv_values[0] == result.npv_values[1] == result.base_npv


def test_mirr_needs_two_cash_flows():
    with pytest.raises(ValueError, match="at least two cash flows"):
        calculate_mirr(_schedule(years=1), 0.1, 0.1)
    # Hand calculation: 80 received one year after paying 100 is -20%.
    assert calculate_mirr(_schedule(years=2), 0.1, 0.1).mirr == pytest.approx(-0.2)
