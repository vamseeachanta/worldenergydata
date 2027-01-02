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
def test_tied_latest_failure_supersedes_pass(views, dates):
    """The last row wins even when the two timestamps have different offsets."""
    current = _status(views, dates)
    assert current["status"] == "failed"
    assert current["quality_score"] == 0.2


@pytest.mark.parametrize("indexed", [False, True])
def test_last_tied_verification_supplies_status_and_score(views, indexed):
    rows = pd.DataFrame(
        {
            "date": pd.to_datetime(["2025-02-28"] * 3 + ["2025-01-31"]),
            "status": ["failed", "verified", "verified", "pending"],
            "quality_score": [0.2, 0.8, 0.98, 0.5],
        }
    )
    if indexed:
        rows = rows.set_index("date")
    current = views.WellDetailView().create_verification_section(rows)["current_status"]
    assert (current["status"], current["quality_score"]) == ("verified", 0.98)


@pytest.mark.parametrize("last_score", [0.3, 0.5, None])
def test_tied_failures_use_the_last_score(views, last_score):
    current = _status(
        views,
        ["2025-02-28"] * 3,
        ("failed", "verified", "failed"),
        (0.4, 0.99, last_score),
    )
    assert (current["status"], current["quality_score"]) == ("failed", last_score)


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


def test_type_curve_uses_observation_months(views):
    dates = pd.to_datetime(["2025-01-31", "2025-03-31", "2025-05-31"])
    chart = views.DeclineCurveAnalyzer().create_type_curve(
        np.array([1000, 810, 656.1]), dates, "Well"
    )
    assert chart["data"]["fitted_curve"] == pytest.approx([1, 0.9**2, 0.9**4])
    actual, fitted = chart["figure"].data
    for trace in (actual, fitted):
        assert list(trace.x) == [0, 2, 4]
        assert list(trace.y) == pytest.approx([1, 0.81, 0.6561])


@pytest.mark.parametrize("section", [False, True])
def test_date_only_forecast_starts_after_july(views, section):
    dates = pd.date_range("2025-01-31", periods=7, freq="ME").delete(5).date
    oil = 1000 * 0.9 ** np.array([0, 1, 2, 3, 4, 6])
    if section:
        rows = pd.DataFrame({"date": dates, "oil": oil})
        chart = views.WellDetailView().create_production_section(rows, pd.DataFrame())[
            "decline_curve"
        ]
    else:
        chart = views.DeclineCurveAnalyzer().create_decline_curve_chart(
            oil, dates, "Well"
        )
    forecast = chart["figure"].data[-1]
    assert pd.Timestamp(forecast.x[0]) == pd.Timestamp("2025-08-31")
    assert forecast.y[0] == pytest.approx(478.2969)


@pytest.mark.parametrize("indexed", [False, True])
def test_decline_preserves_local_reporting_month(views, indexed):
    dates = pd.DatetimeIndex(
        ["2025-01-01", "2025-02-01", "2025-03-02"], tz="Asia/Kolkata"
    )
    rows = pd.DataFrame(
        {"date": dates, "oil": np.array([1000, 900, 810], dtype=np.int32)}
    )
    if indexed:
        rows = rows.set_index("date")
    chart = views.WellDetailView().create_production_section(rows, pd.DataFrame())[
        "decline_curve"
    ]
    assert chart["data"]["forecast"][0] == pytest.approx(729)
    assert chart["parameters"]["last_month"] == 2
    assert pd.Timestamp(chart["figure"].data[-1].x[0]) == pd.Timestamp(
        "2025-04-30", tz=dates.tz
    )


def test_numeric_forecast_stays_in_elapsed_months(views):
    chart = views.DeclineCurveAnalyzer().create_decline_curve_chart(
        np.array([1000, 810, 656.1]), np.array([0, 2, 4], dtype=np.int32), "Well"
    )
    assert list(chart["figure"].data[-1].x) == list(range(5, 17))
    assert chart["data"]["forecast"][0] == pytest.approx(1000 * 0.9**5)


def test_hyperbolic_plateau_has_usable_recovery(views):
    analyzer = views.DeclineCurveAnalyzer()
    fit = analyzer.fit_hyperbolic_decline(
        np.array([1000, 900, 900, 900], dtype=np.int32), np.arange(4)
    )
    recovery = analyzer.calculate_eur(fit, 100, "hyperbolic")
    qi, decline, b = (
        fit["initial_production"],
        fit["decline_rate"] / 12,
        fit["b_factor"],
    )
    assert 0 < decline <= 2 and 0 <= b <= 3
    assert 0 < recovery < np.inf
    expected = qi / decline * (1 - (100 / qi) ** (1 - b)) / (1 - b)
    assert recovery == pytest.approx(expected)


@pytest.mark.parametrize(
    "statuses", [["verified", None], [None, None], ["verified", "unknown"]]
)
def test_categorical_status_defaults_to_pending(views, statuses):
    rows = pd.DataFrame(
        {"date": ["2025-01-31", "2025-02-28"], "status": pd.Categorical(statuses)}
    )
    current = views.WellDetailView().create_verification_section(rows)["current_status"]
    assert current["status"] == "pending"
    assert current["quality_score"] is None


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.inf,
        np.timedelta64(1, "ns"),
        pd.Timedelta(days=1),
        np.datetime64("2025-01-01"),
        pd.Timestamp("2025-01-01"),
        1 + 2j,
        "bad",
    ],
    ids=repr,
)
def test_decline_refuses_invalid_measurements_and_labels(bad):
    analyzer = dashboard.DeclineCurveAnalyzer()
    dates = np.arange(4)
    rates = np.array([1000, 900, bad, 729], dtype=object)
    for fit in (analyzer.fit_exponential_decline, analyzer.fit_hyperbolic_decline):
        with pytest.raises(ValueError, match="production"):
            fit(rates, dates)
    for chart in (analyzer.create_decline_curve_chart, analyzer.create_type_curve):
        with pytest.raises(ValueError, match="production"):
            chart(rates, dates, "Well")
        with pytest.raises(ValueError, match="well_name"):
            chart(
                np.array([1000, 900, 810, 729]),
                dates,
                bad if not isinstance(bad, str) else " ",
            )


def test_decline_refuses_masked_or_missing_rates():
    analyzer = dashboard.DeclineCurveAnalyzer()
    rates = np.ma.array([1000, 900, 810, 729], mask=[0, 1, 0, 0])
    for fit in (analyzer.fit_exponential_decline, analyzer.fit_hyperbolic_decline):
        with pytest.raises(ValueError, match="production"):
            fit(rates, np.arange(4))
    rows = pd.DataFrame({"oil": pd.Series([pd.NA] * 4, dtype="Float64")})
    with pytest.raises(ValueError, match="production"):
        dashboard.WellDetailView().create_production_section(rows, pd.DataFrame())


def test_decline_requires_paired_observations():
    analyzer = dashboard.DeclineCurveAnalyzer()
    for fit in (analyzer.fit_exponential_decline, analyzer.fit_hyperbolic_decline):
        with pytest.raises(ValueError, match="production"):
            fit(np.array([1000, 900, 810]), np.arange(4))
    with pytest.raises(ValueError, match="positive"):
        analyzer.create_type_curve(np.zeros(3), np.arange(3), "Well")


def test_verification_rejects_non_numeric_quality():
    for score in [
        True,
        np.bool_(True),
        np.ma.masked,
        np.timedelta64(1, "ns"),
        pd.Timestamp("2025-01-01"),
        1 + 2j,
        np.inf,
        "bad",
    ]:
        with pytest.raises(ValueError, match="quality_score"):
            _status(dashboard, ["2025-01-31", "2025-02-28"], scores=[0.5, score])


def test_missing_production_vector_is_not_zero_production():
    analyzer = dashboard.DeclineCurveAnalyzer()
    for fit in (analyzer.fit_exponential_decline, analyzer.fit_hyperbolic_decline):
        with pytest.raises(ValueError, match="production"):
            fit(None, np.arange(4))


def test_categorical_pending_summary_agrees_with_badge():
    rows = pd.DataFrame(
        {
            "date": ["2025-01-31", "2025-02-28", "2025-02-28"],
            "status": pd.Categorical(["unrecognized", "verified", None]),
            "quality_score": [0.4, 0.9, 0.3],
        }
    )
    result = dashboard.WellDetailView().create_verification_section(rows)
    assert result["current_status"]["quality_score"] == 0.3
    assert result["summary"]["pending"] == 2
    assert list(rows.status.cat.categories) == ["unrecognized", "verified"]


def test_partial_date_column_prevents_pass_even_with_dated_index():
    rows = pd.DataFrame(
        {"date": ["2025-01-31", None], "status": ["verified", "failed"]},
        index=pd.DatetimeIndex(["2025-01-31", "2025-02-28"]),
    )
    badge = dashboard.WellDetailView().create_verification_section(rows)[
        "current_status"
    ]
    assert badge["status"] == "indeterminate"
    assert badge["quality_score"] is None


@pytest.mark.parametrize(
    "bad",
    [
        "2025-3-1",
        "2025-03-01T1:2:3",
        np.datetime64("2025-03"),
        np.datetime64("2026"),
        np.timedelta64("NaT"),
        complex(np.nan, 0),
    ],
    ids=repr,
)
def test_verification_refuses_ambiguous_or_malformed_instants(bad):
    rows = pd.DataFrame(
        {
            "date": pd.Series([bad, "2025-02-28"], dtype=object),
            "status": ["verified", "failed"],
        }
    )
    with pytest.raises(ValueError, match="date"):
        dashboard.WellDetailView().create_verification_section(rows)


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        np.ma.masked,
        np.nan,
        None,
        np.inf,
        np.timedelta64(1, "D"),
        pd.Timedelta(days=1),
        np.datetime64("2025-01-01"),
        pd.Timestamp("2025-01-01"),
        1 + 2j,
        "bad",
    ],
    ids=repr,
)
def test_forecast_rejects_invalid_inputs_before_arithmetic(bad):
    forecast = dashboard.DeclineCurveAnalyzer().forecast_production
    params = {"initial_production": 1000, "decline_rate": 1.2}
    for name in ("last_month", "initial_production", "decline_rate", "b_factor"):
        with pytest.raises(ValueError, match=name):
            forecast({**params, name: bad}, 1, "hyperbolic")
    with pytest.raises(ValueError, match="periods"):
        forecast(params, bad)
    with pytest.raises(ValueError, match="decline_type"):
        forecast(params, 1, bad)
    with pytest.raises(ValueError, match="params"):
        forecast(bad, 1)


def test_forecast_horizon_and_origin_must_be_nonnegative():
    forecast = dashboard.DeclineCurveAnalyzer().forecast_production
    params = {
        "initial_production": np.int32(1000),
        "decline_rate": -12 * np.log(0.9),
        "last_month": np.int32(6),
    }
    assert forecast(params, np.int32(0)).size == 0
    assert forecast(params, np.int32(1)) == pytest.approx([1000 * 0.9**7])
    for periods in (-1, 1.5):
        with pytest.raises(ValueError, match="periods"):
            forecast(params, periods)
    with pytest.raises(ValueError, match="last_month"):
        forecast({**params, "last_month": -1}, 1)


def test_hyperbolic_forecast_counts_gaps_across_new_year():
    analyzer = dashboard.DeclineCurveAnalyzer()
    dates = pd.to_datetime(["2024-10-31", "2024-11-30", "2025-01-31", "2025-04-30"])
    rates = 1000 / (1 + 0.08 * np.array([0, 1, 3, 6])) ** 1.25
    params = analyzer.fit_hyperbolic_decline(rates, dates)
    may = analyzer.forecast_production(params, 1, "hyperbolic")
    assert may == pytest.approx([1000 / (1 + 0.08 * 7) ** 1.25])


@pytest.mark.parametrize("count,monthly", [(6, 0.2), (13, 0.1)])
def test_harmonic_recovery_from_observations(views, count, monthly):
    analyzer = views.DeclineCurveAnalyzer()
    months = np.arange(count, dtype=np.int32)
    fit = analyzer.fit_hyperbolic_decline(1000 / (1 + monthly * months), months)
    assert fit["b_factor"] == pytest.approx(1)
    assert fit["decline_rate"] == pytest.approx(12 * monthly)
    expected = 1000 / monthly * np.log(10)
    assert analyzer.calculate_eur(fit, 100, "hyperbolic") == pytest.approx(
        expected, rel=1e-12
    )
    # Optimizers can round to either side of the harmonic limit.
    for b in (np.nextafter(1.0, 0.0), 1.0, np.nextafter(1.0, 2.0)):
        params = {
            "initial_production": 1000,
            "decline_rate": 12 * monthly,
            "b_factor": b,
        }
        assert analyzer.calculate_eur(params, 100, "hyperbolic") == pytest.approx(
            expected, rel=1e-12
        )


def test_eur_limits_and_numpy_integers():
    eur = dashboard.DeclineCurveAnalyzer().calculate_eur
    params = {"initial_production": np.int32(1000), "decline_rate": np.int32(12)}
    assert eur(params, np.int32(100)) == pytest.approx(900)
    assert eur(params, 0, "hyperbolic") == pytest.approx(2000)
    for b in (np.int32(1), np.int32(2)):
        with pytest.raises(ValueError, match="no finite EUR"):
            eur({**params, "b_factor": b}, 0, "hyperbolic")
    for key in ("initial_production", "decline_rate", "b_factor"):
        with pytest.raises(ValueError, match=key):
            eur({**params, key: -1}, 100, "hyperbolic")
    with pytest.raises(ValueError, match="decline_rate"):
        eur({**params, "decline_rate": 0})
    with pytest.raises(ValueError, match="economic_limit"):
        eur(params, -1)


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.inf,
        np.timedelta64(1, "ns"),
        pd.Timedelta(days=1),
        np.datetime64("2025-01-01"),
        pd.Timestamp("2025-01-01"),
        1 + 2j,
        "bad",
    ],
    ids=repr,
)
def test_eur_refuses_invalid_inputs_before_arithmetic(bad):
    eur = dashboard.DeclineCurveAnalyzer().calculate_eur
    params = {"initial_production": 1000, "decline_rate": 2.4}
    for name in ("initial_production", "decline_rate", "b_factor"):
        with pytest.raises(ValueError, match=name):
            eur({**params, name: bad}, 100, "hyperbolic")
    with pytest.raises(ValueError, match="economic_limit"):
        eur(params, bad)
    with pytest.raises(ValueError, match="decline_type"):
        eur(params, 100, bad)
    with pytest.raises(ValueError, match="params"):
        eur(bad)
