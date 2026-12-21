"""Input-sweep corrections (PRO-74, worldenergydata #2500): Brazil PSA.

max(0.0, NaN) is 0.0, so a missing revenue or cost oil reported zero profit oil.
"""

import math

import pytest

from worldenergydata.brazil_anp.analysis.field_economics import (
    PSARegime,
    calculate_psa_government_take,
)


def test_psa_hand_case():
    # Royalties 15 % of 100 = 15; profit oil 100 - 15 - 30 = 55; government 50 %.
    result = calculate_psa_government_take(100.0, 30.0, 0.5)
    assert result["royalties"] == pytest.approx(15.0)
    assert result["profit_oil"] == pytest.approx(55.0)
    assert result["government_profit_oil"] == pytest.approx(27.5)


@pytest.mark.parametrize(
    "args, name",
    [
        ((100.0, math.nan, 0.5), "cost_oil"),  # main: profit_oil = 0.0
        ((math.nan, 30.0, 0.5), "gross_revenue"),  # main: profit_oil = 0.0
        ((-100.0, 30.0, 0.5), "gross_revenue"),  # main: royalties = -15
        ((100.0, -30.0, 0.5), "cost_oil"),
        ((100.0, 30.0, 1.5), "profit_oil_gov_share"),
        ((100.0, 30.0, math.nan), "profit_oil_gov_share"),
    ],
)
def test_psa_refuses_bad_input(args, name):
    with pytest.raises(ValueError, match=name):
        calculate_psa_government_take(*args)


def test_psa_regime_refuses_missing_opex():
    # On main: profit oil 0, net income 0, government take = royalties 15.
    with pytest.raises(ValueError, match="opex"):
        PSARegime().calculate(100.0, math.nan, 10.0)
