"""PRO-160: dashboard payback without an investment, and the row period from the dates.

Hand reasoning (synthetic numbers, no source data):

Payback (the rule of #2523: back at zero or above, after being below zero)
    Field summary, revenue [50, 50], opex 0, capex 0: the cumulative is never
        below zero, so the payback is not applicable. Main returned month 1.
    Field summary, revenue [10, 10, 10], capex 100: never reached (inf).
    Well view, flows [50, 10]: not applicable. Main returned 0 periods.
    Well view, flows [-100, 60, 40]: cumulative -100, -40, 0. Payback in period
        1 + 40 / 40 = 2.0. Main (strictly above zero) returned inf.

Row period
    Five quarterly rows, 2024-01-01 .. 2025-01-01, net flow [-100, 30, 30, 30, 30].
    10 % a year as a quarterly rate: flow k is divided by 1.1 ** (k / 4).
    NPV = -100 + 30 * (1.1**-0.25 + 1.1**-0.5 + 1.1**-0.75 + 1.1**-1) = 13.101.
    Main took the rows as months: -100 + 30 * sum(1.1 ** (-k / 12)), k = 1..4 = 17.645.
    Monthly rows with one three-month gap are mixed periods and are refused.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from worldenergydata.well_production_dashboard.field_aggregation import (
    FieldEconomicSummary,
)
from worldenergydata.well_production_dashboard.views_financial import (
    EconomicMetricsCalculator,
    row_period,
)
from worldenergydata.well_production_dashboard.views_main import WellDetailView
from worldenergydata.well_production_dashboard.views_utils import WellDetailConfig
from worldenergydata.well_production_dashboard.well_production import (
    WellProductionDashboard,
)

QUARTERS = pd.to_datetime(
    ["2024-01-01", "2024-04-01", "2024-07-01", "2024-10-01", "2025-01-01"]
)
QUARTERLY_NPV = -100 + 30 * sum(1.1 ** (-k / 4) for k in range(1, 5))


def test_field_summary_without_investment_is_not_applicable():
    summary = FieldEconomicSummary().generate_summary(
        {
            "revenue": pd.Series([50.0, 50.0]),
            "opex": pd.Series([0.0, 0.0]),
            "capex": 0.0,
        }
    )
    assert summary["payback_period"] is None
    assert summary["payback_status"] == "not_applicable"
    assert "no investment" in summary["payback_note"]


def test_field_summary_never_reached_is_inf():
    economics = FieldEconomicSummary()
    revenue, opex = pd.Series([10.0, 10.0, 10.0]), pd.Series([0.0, 0.0, 0.0])
    assert math.isinf(economics.calculate_payback_period(revenue, opex, 100.0))
    assert economics.payback_status(revenue, opex, 100.0)[0] == "not_reached"


def test_well_view_payback_rule():
    calculator = EconomicMetricsCalculator()
    assert calculator.calculate_payback_period([50.0, 10.0]) is None
    assert calculator.payback_status([50.0, 10.0])[0] == "not_applicable"
    assert calculator.calculate_payback_period([-100.0, 60.0, 40.0]) == pytest.approx(
        2.0
    )


def test_well_view_section_says_not_applicable():
    econ = pd.DataFrame({"revenue": [50.0, 10.0], "opex": [0.0, 0.0]})
    section = WellDetailView(WellDetailConfig(chart_types=[])).create_economic_section(
        econ, None
    )
    assert section["payback_period"]["status"] == "not_applicable"
    assert section["payback_period"]["formatted"].startswith("not applicable")
    assert section["row_period"] == "month (assumed: no dates)"


def test_row_period_from_dates():
    assert row_period(QUARTERS) == "quarter"
    assert row_period(pd.date_range("2024-01-01", periods=4, freq="MS")) == "month"
    assert (
        row_period(pd.to_datetime(["2020-06-30", "2021-06-30", "2022-06-30"])) == "year"
    )


@pytest.mark.parametrize(
    "dates",
    [
        ["2024-01-01", "2024-02-01", "2024-05-01"],  # a three-month gap
        ["2024-01-01", "2024-01-01", "2024-02-01"],  # a repeated month
        ["2024-01-01", "not a date", "2024-03-01"],
        ["2024-01-01"],
    ],
)
def test_mixed_or_unreadable_periods_are_refused(dates):
    with pytest.raises(ValueError, match="row period"):
        row_period(dates)


def test_well_dashboard_takes_the_period_from_the_dates():
    dashboard = WellProductionDashboard()
    dashboard.well_data = pd.DataFrame(
        {
            "well_id": ["W1"] * 5,
            "date": QUARTERS,
            "oil_production": [1.0] * 5,
            "revenue": [0.0, 30.0, 30.0, 30.0, 30.0],
            "opex": [100.0, 0.0, 0.0, 0.0, 0.0],
        }
    )
    metrics = dashboard.create_economic_metrics("W1")
    assert metrics["npv"] == pytest.approx(QUARTERLY_NPV)
    assert metrics["npv"] == pytest.approx(13.101, abs=5e-4)
    assert "quarterly rows" in metrics["npv_basis"]
    assert metrics["row_period"] == "quarter (from the dates)"


def test_well_dashboard_refuses_mixed_periods():
    dashboard = WellProductionDashboard()
    dashboard.well_data = pd.DataFrame(
        {
            "well_id": ["W1"] * 3,
            "date": pd.to_datetime(["2024-01-01", "2024-02-01", "2024-05-01"]),
            "oil_production": [1.0] * 3,
            "revenue": [0.0, 60.0, 60.0],
            "opex": [100.0, 0.0, 0.0],
        }
    )
    with pytest.raises(ValueError, match="not one period apart"):
        dashboard.create_economic_metrics("W1")


def test_well_view_takes_the_period_from_the_dates():
    econ = pd.DataFrame(
        {
            "date": QUARTERS,
            "revenue": [0.0, 30.0, 30.0, 30.0, 30.0],
            "opex": [100.0, 0, 0, 0, 0],
        }
    )
    section = WellDetailView(WellDetailConfig(chart_types=[])).create_economic_section(
        econ, None
    )
    assert section["npv"]["value"] == pytest.approx(QUARTERLY_NPV)
    assert section["npv"]["row_period"] == "quarter"
    assert "a quarter" in section["irr"]["formatted"]


US_DATES = ["12/01/2023", "01/01/2024", "02/01/2024"]  # in calendar order as rows


def test_text_dates_keep_calendar_order_in_both_dashboards():
    """Codex note on #2524: sorting the raw strings put 12/01/2023 last.

    Net flow [-100, 60, 60] monthly at 10 % a year, m = 1.1 ** (1 / 12) - 1:
    NPV = -100 + 60 / (1 + m) + 60 / (1 + m) ** 2 > 0, and the payback is reached.
    """
    expected = -100 + 60 * 1.1 ** (-1 / 12) + 60 * 1.1 ** (-2 / 12)
    econ = pd.DataFrame(
        {"date": US_DATES, "revenue": [0.0, 60.0, 60.0], "opex": [100.0, 0, 0]}
    )
    section = WellDetailView(WellDetailConfig(chart_types=[])).create_economic_section(
        econ, None
    )
    assert section["npv"]["value"] == pytest.approx(expected)
    assert section["payback_period"]["status"] == "reached"

    dashboard = WellProductionDashboard()
    dashboard.well_data = econ.assign(well_id="W1", oil_production=1.0)
    assert dashboard.create_economic_metrics("W1")["npv"] == pytest.approx(expected)
