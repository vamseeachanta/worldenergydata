"""Decline EUR identities that failed on main (PRO-97, worldenergydata #2502).

qi is a monthly volume and decline_rate is per year, as in
calculate_fitted_values; here D = 0.6 / 12 = 0.05 per month.
"""

import math

import pytest

from worldenergydata.modules.well_production_dashboard.well_detail_views import (
    DeclineCurveAnalyzer as ModuleAnalyzer,
)
from worldenergydata.well_production_dashboard.views_decline import (
    DeclineCurveAnalyzer as PackageAnalyzer,
)

PARAMS = {"initial_production": 1000.0, "decline_rate": 0.6, "b_factor": 0.5}


@pytest.mark.parametrize("analyzer", [ModuleAnalyzer, PackageAnalyzer])
def test_exponential_eur_is_the_rate_integral(analyzer):
    a = analyzer()
    # (qi - q_lim) / D: 1000 / 0.05 = 20,000; (1000 - 100) / 0.05 = 18,000.
    # Main returned 222,041,644 for the first (365**2 / 12 times too large).
    assert a.calculate_eur(PARAMS, economic_limit=0.0) == pytest.approx(20_000.0)
    assert a.calculate_eur(PARAMS, economic_limit=100.0) == pytest.approx(18_000.0)
    # The integral of the fitted monthly rates approaches the same value.
    rates = a.calculate_fitted_values(PARAMS, 2000)
    assert rates.sum() == pytest.approx(20_000.0, rel=0.03)


@pytest.mark.parametrize("analyzer", [ModuleAnalyzer, PackageAnalyzer])
def test_eur_is_never_negative(analyzer):
    a = analyzer()
    # qi = 50 below the limit of 100: nothing to recover. Main: -11,102,083.
    low = {**PARAMS, "initial_production": 50.0}
    assert a.calculate_eur(low, economic_limit=100.0) == 0.0


@pytest.mark.parametrize("analyzer", [ModuleAnalyzer, PackageAnalyzer])
def test_hyperbolic_eur_to_the_limit(analyzer):
    a = analyzer()
    # qi**b / ((1-b) D) * (qi**(1-b) - q**(1-b)) with b = 0.5, q = 100:
    # 31.6228 / 0.025 * (31.6228 - 10) = 27,350.89.
    assert a.calculate_eur(PARAMS, 100.0, "hyperbolic") == pytest.approx(
        27_350.889, rel=1e-6
    )
    # b = 1: qi / D * ln(qi / q) = 20,000 * ln(10) = 46,051.70.
    harmonic = {**PARAMS, "b_factor": 1.0}
    assert a.calculate_eur(harmonic, 100.0, "hyperbolic") == pytest.approx(
        20_000 * math.log(10)
    )
    # b = 1.5 has no finite EUR without a limit; main returned -4.44e8.
    with pytest.raises(ValueError, match="no finite EUR"):
        a.calculate_eur({**PARAMS, "b_factor": 1.5}, 0.0, "hyperbolic")
