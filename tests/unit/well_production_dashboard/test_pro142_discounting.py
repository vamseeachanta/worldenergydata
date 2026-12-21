"""PRO-142 rule 1: monthly rows are discounted at the monthly equivalent of the yearly rate.

Hand calculation shared by every test below (synthetic numbers, no source data):
    13 monthly rows, t = 0 .. 12. Cash flow -100 at t = 0, +121 at t = 12, 0 otherwise.
    Yearly rate r = 10 %; monthly equivalent m = (1 + 0.10) ** (1 / 12) - 1 = 0.797 414 %.
    Discount factor at t = 12: (1 + m) ** 12 = 1.10, so 121 / 1.10 = 110.
    NPV = -100 + 110 = 10.
    Main discounted every row at 10 % (10 % a month):
    121 / 1.1 ** 12 = 121 / 3.138 428 = 38.554, NPV = -100 + 38.554 = -61.446.
"""

from __future__ import annotations

import pandas as pd
import pytest

from worldenergydata.well_production_dashboard.field_aggregation import (
    FieldEconomicSummary,
)
from worldenergydata.well_production_dashboard.views_main import WellDetailView
from worldenergydata.well_production_dashboard.views_utils import WellDetailConfig
from worldenergydata.well_production_dashboard.well_production import (
    WellProductionDashboard,
)

REVENUE = [0.0] * 12 + [121.0]
CAPEX = [100.0] + [0.0] * 12


def test_well_detail_npv_uses_monthly_equivalent_and_states_rate():
    econ = pd.DataFrame({"revenue": REVENUE, "opex": [0.0] * 13, "capex": CAPEX})
    view = WellDetailView(WellDetailConfig(chart_types=[]))
    section = view.create_economic_section(econ, None)
    assert section["npv"]["value"] == pytest.approx(10.0)
    # The rate and its period are stated beside the result.
    assert "10.0 % a year" in section["npv"]["formatted"]
    assert "0.797 % a month" in section["npv"]["formatted"]
    assert section["npv"]["discount_rate_annual"] == pytest.approx(0.10)
    assert section["npv"]["row_period"] == "month"


def test_well_dashboard_metrics_npv_uses_monthly_equivalent():
    dates = pd.date_range("2024-01-01", periods=13, freq="MS")
    data = pd.DataFrame(
        {
            "well_id": ["W1"] * 13,
            "date": dates,
            "oil_production": [1.0] * 13,
            "revenue": REVENUE,
            "opex": CAPEX,  # -100 at t = 0 carried in opex: same net flow
        }
    )
    dashboard = WellProductionDashboard()
    dashboard.well_data = data
    metrics = dashboard.create_economic_metrics("W1")
    assert metrics["npv"] == pytest.approx(10.0)
    assert metrics["npv_basis"].startswith("10.0 % a year")


def test_field_summary_npv_uses_monthly_equivalent():
    summary = FieldEconomicSummary().generate_summary(
        {
            "revenue": pd.Series(REVENUE),
            "opex": pd.Series([0.0] * 13),
            "capex": 100.0,
        }
    )
    assert summary["npv"] == pytest.approx(10.0)
