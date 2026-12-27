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


def _status(views, dates, statuses=("verified", "failed"), scores=(0.98, 0.2)):
    rows = pd.DataFrame(
        {"date": dates, "status": list(statuses), "quality_score": list(scores)}
    )
    return views.WellDetailView().create_verification_section(rows)["current_status"]


@pytest.mark.parametrize(
    "dates",
    [
        ["2025-02-28", "2025-02-28"],
        ["2025-02-28T05:00:00+05:00", "2025-02-28T00:00:00Z"],
        pd.to_datetime(["2025-02-28", "2025-02-28"]),
    ],
    ids=["same-day", "same-instant-two-zones", "datetime"],
)
def test_tied_latest_records_read_conservatively(views, dates):
    """A failure at the latest instant is not hidden by a pass at that instant."""
    current = _status(views, dates)
    assert current["status"] == "failed"
    assert current["quality_score"] == 0.2


def test_tied_scores_take_lowest_of_worst_status(views):
    current = _status(
        views,
        ["2025-02-28"] * 3,
        ("failed", "verified", "failed"),
        (0.4, 0.99, 0.3),
    )
    assert (current["status"], current["quality_score"]) == ("failed", 0.3)


@pytest.mark.parametrize("missing", [None, np.nan, pd.NaT])
def test_undated_record_makes_status_indeterminate(views, missing):
    current = _status(views, ["2025-01-31", missing])
    assert current["status"] == "indeterminate"
    assert current["color"] != "green"
    assert current["quality_score"] is None


def test_undated_record_with_datetime_index_is_indeterminate(views):
    rows = pd.DataFrame(
        {"status": ["verified", "failed"], "quality_score": [0.98, 0.2]},
        index=pd.DatetimeIndex(["2025-01-31", pd.NaT]),
    )
    current = views.WellDetailView().create_verification_section(rows)
    assert current["current_status"]["status"] == "indeterminate"


@pytest.mark.parametrize(
    "bad",
    [
        "12:30",
        "2025-02",
        "28/02/2025",
        "2025-02-30",
        "not a date",
        True,
        np.bool_(True),
        np.int32(20250228),
        1.5,
        1 + 2j,
        np.timedelta64(1, "D"),
        pd.Timedelta(days=1),
        np.ma.masked,
    ],
    ids=repr,
)
def test_incomplete_or_wrong_dates_are_refused(views, bad):
    with pytest.raises(ValueError):
        _status(views, [bad, "2025-02-28"])


def test_all_undated_stays_pending(views):
    assert _status(views, [None, np.nan])["status"] == "pending"


def test_forecast_counts_missing_calendar_months(views):
    """1000 * 0.9**t observed Jan-May and Jul 2025; August is month 7."""
    analyzer = views.DeclineCurveAnalyzer()
    dates = pd.to_datetime(
        [
            "2025-01-31",
            "2025-02-28",
            "2025-03-31",
            "2025-04-30",
            "2025-05-31",
            "2025-07-31",
        ]
    )
    rates = np.array([1000, 900, 810, 729, 656.1, 531.441])
    params = analyzer.fit_exponential_decline(rates, dates)
    assert params["last_month"] == 6
    assert analyzer.forecast_production(params, 1)[0] == pytest.approx(1000 * 0.9**7)
    same = analyzer.fit_exponential_decline(rates, np.array([0, 1, 2, 3, 4, 6]))
    assert analyzer.forecast_production(same, 1)[0] == pytest.approx(478.2969, abs=1e-4)


def test_forecast_months_accept_numpy_integers(views):
    analyzer = views.DeclineCurveAnalyzer()
    params = analyzer.fit_exponential_decline(
        np.array([1000, 900, 810]), np.array([0, 1, 2], dtype=np.int32)
    )
    assert analyzer.forecast_production(params, 1)[0] == pytest.approx(729)


@pytest.mark.parametrize(
    "dates",
    [
        pd.to_datetime(["2025-01-31", "2025-01-15", "2025-02-28"]),
        pd.to_datetime(["2025-02-28", "2025-01-31", "2025-03-31"]),
        pd.DatetimeIndex(["2025-01-31", pd.NaT, "2025-03-31"]),
        np.array([0, np.nan, 2]),
        np.array([True, False, True]),
        np.array([1, 2, 3], dtype="timedelta64[D]"),
        np.array([0, 1, 2], dtype=complex),
        np.array(["0", "1", "2"]),
        np.ma.masked_array([0, 1, 2], mask=[0, 1, 0]),
    ],
    ids=[
        "two-in-january",
        "out-of-order",
        "NaT",
        "NaN",
        "bool",
        "timedelta",
        "complex",
        "text",
        "masked",
    ],
)
def test_decline_time_refuses_irregular_or_wrong_input(views, dates):
    with pytest.raises(ValueError):
        views.DeclineCurveAnalyzer().fit_exponential_decline(
            np.array([1000.0, 900.0, 810.0]), dates
        )
