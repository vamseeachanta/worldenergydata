"""Well detail results through the source file and the installed dashboard."""

import numpy as np
import pandas as pd
import pytest

from src.worldenergydata.modules.well_production_dashboard import (
    well_detail_views as source,
)
from worldenergydata.well_production_dashboard import well_detail_views as dashboard


@pytest.fixture(params=[source, dashboard], ids=["source", "dashboard"])
def views(request):
    return request.param


def test_unavailable_verification_has_no_invented_checks(views):
    details = views.WellDetailView().get_verification_details("W-7", "V-9")
    assert not details["validation_rules"]
    assert not details["quality_checks"]
    assert not details["audit_trail"]
    assert details["status"] == "unavailable"


@pytest.mark.parametrize("indexed", [False, True])
def test_latest_verification_by_date(views, indexed):
    rows = pd.DataFrame(
        {
            "date": pd.to_datetime(["2025-02-28", "2025-01-31"]),
            "status": ["failed", "verified"],
            "quality_score": [0.2, 0.98],
        }
    )
    if indexed:
        rows = rows.set_index("date")
    current = views.WellDetailView().create_verification_section(rows)["current_status"]
    assert current["status"] == "failed"
    assert current["quality_score"] == 0.2
    assert current["timestamp"].startswith("2025-02-28")


def test_mcf_revenue():
    revenue = source.EconomicMetricsCalculator().calculate_revenue(
        np.array([0]), np.array([70]), np.array([1000]), np.array([3])
    )
    assert revenue[0] == 3000


def test_forecast_continues_after_history(views):
    analyzer = views.DeclineCurveAnalyzer()
    params = analyzer.fit_exponential_decline(
        np.array([1000, 900, 810]), pd.date_range("2025-01-31", periods=3, freq="ME")
    )
    assert analyzer.forecast_production(params, 2) == pytest.approx([729, 656.1])


def test_hyperbolic_parameters_and_forecast(views):
    analyzer = views.DeclineCurveAnalyzer()
    months = np.arange(13)
    rates = 1000 / (1 + 0.08 * months) ** 1.25
    fit = analyzer.fit_hyperbolic_decline(rates, months)
    assert fit["b_factor"] == pytest.approx(0.8)
    assert fit["decline_rate"] == pytest.approx(1.2)
    assert fit["r_squared"] == pytest.approx(1.0)
    assert analyzer.forecast_production(fit, 1, "hyperbolic")[0] == pytest.approx(
        1000 / (1 + 0.08 * 13) ** 1.25
    )


def test_hyperbolic_residuals(views):
    months = np.arange(6)
    rates = np.array([1000, 900, 850, 790, 710, 700])
    fit = views.DeclineCurveAnalyzer().fit_hyperbolic_decline(rates, months)
    b = fit["b_factor"]
    fitted = fit["initial_production"] / (
        1 + b * fit["decline_rate"] * months / 12
    ) ** (1 / b)
    expected = 1 - sum((rates - fitted) ** 2) / sum((rates - rates.mean()) ** 2)
    assert fit["r_squared"] == pytest.approx(expected)


def _economics(flows):
    rows = pd.DataFrame({"revenue": flows, "opex": 0})
    return source.WellDetailView(
        source.WellDetailConfig(chart_types=[])
    ).create_economic_section(rows, None)


def test_monthly_npv():
    flows = [-100] + [0] * 11 + [110]
    assert _economics(flows)["npv"]["value"] == pytest.approx(0)
    assert source.EconomicMetricsCalculator().calculate_npv(
        np.array(flows)
    ) == pytest.approx(0)


def test_only_nonnegative_irr():
    irr = source.EconomicMetricsCalculator().calculate_irr(np.array([-100, 230, -120]))
    assert irr == pytest.approx(0.50)


def test_recovered_and_unrecovered_payback():
    assert _economics([-100, 100])["payback_period"]["value"] == 1
    assert _economics([-100, 50, 100])["payback_period"]["value"] == 1.5
    short = _economics([-100, 50])["payback_period"]
    assert short["status"] == "not_reached"
    assert "not reached" in short["formatted"].lower()
