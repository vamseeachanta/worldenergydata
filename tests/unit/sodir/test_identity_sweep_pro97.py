"""SODIR identities that failed on main (PRO-97, worldenergydata #2502)."""

import math

import numpy as np
import pandas as pd
import pytest

from worldenergydata.sodir.forecasting import ProductionForecaster
from worldenergydata.sodir.npv_norway import NorwayNPVCalculator
from worldenergydata.sodir.npv_norway import NorwegianFinancialParameters as Params

PROFILE = pd.DataFrame({"year": range(6), "oil_production_mmbbl": [0, 0, 5, 4, 3, 2]})


def test_capex_schedule_in_million_usd_reaches_the_npv():
    # 1,700 million USD of CAPEX in years 0-3. Main subtracted it in USD units
    # from USD revenue, so the NPV moved by 874 USD; after tax relief of at most
    # 78 % and discounting at 10 % over 3 years it must move by more than
    # 1.7e9 * 0.22 / 1.1**3 = 2.8e8 USD.
    def npv(capex):
        calc = NorwayNPVCalculator(Params(capex_schedule=capex, inflation_rate=0.0))
        return calc.calculate_npv(PROFILE).npv

    drop = npv([0, 0, 0, 0]) - npv([500, 800, 300, 100])
    assert drop > 1.7e9 * 0.22 / 1.1**3


def test_profitability_index_keeps_each_flow_in_its_year():
    # Benefits 50 in years 2-6 at 10 %: sum(50 / 1.1**t) / 200 = 0.86154.
    # Main re-indexed the positive flows from year 0 and gave 1.04247.
    calc = NorwayNPVCalculator(Params(discount_rate=0.10))
    fcf = pd.Series([-100.0, -100.0, 50.0, 50.0, 50.0, 50.0, 50.0])
    expected = sum(50 / 1.1**t for t in range(2, 7)) / 200
    assert calc._calculate_profitability_index(fcf, 200.0) == pytest.approx(expected)
    assert expected == pytest.approx(0.8615424, rel=1e-6)


def test_eur_counts_history_once():
    # History 1000 exp(-0.2 t), t = 0..9, fits qi = 1000, D = 0.2. EUR is the
    # history (4,770.06) plus t = 10..59 (746.56) = 5,516.62. Main restarted the
    # forecast at t = 0 and returned 10,286.5.
    history = pd.Series(1000 * np.exp(-0.2 * np.arange(10)))
    expected = sum(1000 * math.exp(-0.2 * t) for t in range(60))
    eur = ProductionForecaster().calculate_eur(history, economic_limit=0.0)
    assert eur == pytest.approx(expected, rel=1e-6)
