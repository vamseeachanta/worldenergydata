"""Exchange-rate and heating-value basis to the USD engine (#824).

Every price, rate and heating value here is a synthetic input. No FX rate,
averaging basis or heating value is assumed by the code under test.
"""

import math

import pandas as pd
import pytest

from worldenergydata.fdas.analysis.fx_basis import (
    energy_price_per_gj_to_per_mcf,
    monthly_prices_to_usd,
)
from worldenergydata.fdas.analysis.gas_revenue import monthly_gas_revenue


def test_converts_each_month_with_its_own_rate():
    # Hand check: 12.00 local/GJ x 0.65 USD per local unit = 7.80 USD/GJ;
    # 10.00 x 0.70 = 7.00 USD/GJ.
    usd = monthly_prices_to_usd(
        {"2025-01": 12.0, "2025-02": 10.0},
        {"2025-01": 0.65, "2025-02": 0.70, "2025-03": 0.80},
    )
    assert usd == pytest.approx({"2025-01": 7.80, "2025-02": 7.00}, rel=1e-12)


def test_energy_basis_to_mcf_uses_the_caller_heating_value():
    # Hand check: 7.80 USD/GJ x 1.08 GJ/Mcf = 8.424 USD/Mcf.
    per_mcf = energy_price_per_gj_to_per_mcf({"2025-01": 7.80}, gj_per_mcf=1.08)
    assert per_mcf["2025-01"] == pytest.approx(8.424, rel=1e-12)


def test_composed_series_prices_gas_in_the_engine_helper():
    # 50 Mcf x (12.00 x 0.65 x 1.08 = 8.424 USD/Mcf) = 421.2 USD.
    series = energy_price_per_gj_to_per_mcf(
        monthly_prices_to_usd({"2025-01": 12.0}, {"2025-01": 0.65}), gj_per_mcf=1.08
    )
    production = pd.DataFrame({"YEAR_MONTH": ["2025-01"], "MONTHLY_GAS_MCF": [50]})
    _, revenue = monthly_gas_revenue(production, series)
    assert revenue["2025-01"] == pytest.approx(421.2, rel=1e-12)


def test_missing_fx_month_is_refused():
    with pytest.raises(ValueError, match="Missing USD exchange rate for 2025-02"):
        monthly_prices_to_usd({"2025-01": 1.0, "2025-02": 1.0}, {"2025-01": 0.65})


@pytest.mark.parametrize("rate", [0.0, -0.65, math.nan, math.inf, True, "0.65"])
def test_invalid_fx_rate_is_refused(rate):
    with pytest.raises(ValueError, match="exchange rate for 2025-01"):
        monthly_prices_to_usd({"2025-01": 1.0}, {"2025-01": rate})


@pytest.mark.parametrize("price", [-1.0, math.nan, math.inf, False])
def test_invalid_price_is_refused(price):
    with pytest.raises(ValueError, match="price for 2025-01"):
        monthly_prices_to_usd({"2025-01": price}, {"2025-01": 0.65})


@pytest.mark.parametrize("month", ["2025-1", "2025-13", "Jan-2025", 202501])
def test_invalid_month_key_is_refused(month):
    with pytest.raises(ValueError, match="expected calendar YYYY-MM"):
        monthly_prices_to_usd({month: 1.0}, {month: 0.65})


@pytest.mark.parametrize("hv", [0.0, -1.08, math.nan, math.inf, True, None])
def test_invalid_heating_value_is_refused(hv):
    with pytest.raises(ValueError, match="gj_per_mcf"):
        energy_price_per_gj_to_per_mcf({"2025-01": 7.8}, gj_per_mcf=hv)


def test_non_mapping_series_is_refused():
    with pytest.raises(ValueError, match="mapping"):
        monthly_prices_to_usd([("2025-01", 1.0)], {"2025-01": 0.65})
    with pytest.raises(ValueError, match="mapping"):
        monthly_prices_to_usd({"2025-01": 1.0}, [("2025-01", 0.65)])
