"""PRO-142 rule 3: SODIR PI and break-even are not 0 when they are undefined.

Hand reasoning (no source data):
    PI = PV(benefits) / CAPEX. With CAPEX 0 the ratio is x / 0: undefined.
        Main returned 0 (reads "no value created per dollar").
    Break-even price = total cost / total oil. With 0 bbl of oil the ratio is
        undefined. Main returned 0 USD/bbl (reads "profitable at any price").
    With CAPEX 100 and benefits [0, 110] at 10 %: PV = 110 / 1.1 = 100, PI = 100 / 100 = 1.0.
"""

import pandas as pd
import pytest

from worldenergydata.sodir.npv_norway import (
    NorwayNPVCalculator,
    NorwegianFinancialParameters,
)


def test_pi_without_capex_is_undefined():
    calc = NorwayNPVCalculator(NorwegianFinancialParameters())
    calc.params.discount_rate = 0.10
    assert calc._calculate_profitability_index(pd.Series([0.0, 110.0]), 0.0) is None
    assert calc._calculate_profitability_index(
        pd.Series([-100.0, 110.0]), 100.0
    ) == pytest.approx(1.0)


def test_breakeven_without_oil_is_undefined():
    calc = NorwayNPVCalculator(NorwegianFinancialParameters())
    profile = pd.DataFrame({"oil_production_mmbbl": [0.0, 0.0]})
    flows = pd.DataFrame({"opex": [1.0, 1.0], "capex": [5.0, 0.0], "taxes": [0.0, 0.0]})
    assert calc._calculate_breakeven_price(profile, flows) is None
    assert calc._calculate_breakeven_price(pd.DataFrame({"gas": [1.0]}), flows) is None
