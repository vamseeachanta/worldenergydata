"""Performance analysis through SQLite, Click and the dashboard."""

import json
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest
from click.testing import CliRunner

from worldenergydata.testing.performance import (
    PerformanceAnalyzer,
    PerformanceDashboard,
    PerformanceDatabase,
    PerformanceReporter,
)
from worldenergydata.testing.performance import TestExecutionRecord as Execution
from worldenergydata.testing.performance.cli import cli


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return PerformanceDatabase()


def record(db, duration, days=1, name="A", status="passed"):
    db.record_execution(
        Execution(
            name, "module", duration, status, datetime.now() - timedelta(days=days)
        )
    )


def test_trends_weight_each_execution_in_both_windows(db):
    record(db, 9, 9)
    for _ in range(9):
        record(db, 1, 8)
    analyzer = PerformanceAnalyzer(db)
    assert analyzer.analyze_trends()["avg_test_duration"] == pytest.approx(1.8)
    for day in range(1, 7):
        record(db, 2, day)
    for _ in range(6):
        record(db, 6, 7)
    trends = analyzer.analyze_trends()
    assert trends["historical_avg_duration"] == pytest.approx(1.8)
    assert trends["recent_avg_duration"] == pytest.approx(4)
    assert trends["avg_test_duration"] == pytest.approx(66 / 22)


def test_skips_do_not_reverse_a_slowdown(db):
    record(db, 8, 8)
    for day in range(2, 8):
        record(db, 12, day)
    record(db, 2)
    for _ in range(9):
        record(db, 0.01, status="skipped")
    analyzer = PerformanceAnalyzer(db)
    trends = analyzer.analyze_trends()
    assert trends["total_tests_run"] == 17
    assert trends["recent_avg_duration"] == pytest.approx(74 / 7)
    assert trends["recent_performance_change"] == pytest.approx(100 * 18 / 56)
    assert trends["avg_test_duration"] == 82 / 8
    record(db, 90, 8, status="skipped")
    assert analyzer.analyze_trends()["historical_avg_duration"] == 8
    daily = db.get_performance_trends()
    assert daily.iloc[0].avg_duration == 2
    assert daily.iloc[0].success_rate == 10
    assert daily.iloc[-1].max_duration == 8


def test_skip_only_windows_have_no_timing(db):
    for day in range(1, 9):
        record(db, 0.01, day, status="skipped")
    analyzer = PerformanceAnalyzer(db)
    assert analyzer.analyze_trends()["status"] == "no_data"
    record(db, 8, 8)
    trends = analyzer.analyze_trends()
    assert trends["historical_avg_duration"] == 8
    assert trends["recent_avg_duration"] is None
    assert trends["recent_performance_change"] is None
    record(db, 2, 1)
    assert analyzer.analyze_trends()["duration_trend_rate"] == pytest.approx(-6 / 7)
    assert analyzer.analyze_trends(7)["avg_test_duration"] == 2


def test_skip_only_baseline_has_no_comparison(db):
    record(db, 0.01, 8, status="skipped")
    for day in range(1, 8):
        record(db, 3, day)
    report = PerformanceReporter(db)
    trends = report.generate_json_report(10)["trends"]
    assert trends["historical_avg_duration"] is None
    assert trends["recent_performance_change"] is None
    assert "Recent performance change: N/A" in report.generate_text_report(10)
    assert ">N/A<" in report.generate_html_report(10)


def test_trend_and_chart_input_domains(db):
    analyzer = PerformanceAnalyzer(db)
    reporter = PerformanceReporter(db)
    dashboard = PerformanceDashboard(db)
    for bad in (
        True,
        np.bool_(True),
        np.int32(1),
        np.ma.masked,
        np.nan,
        np.inf,
        None,
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        datetime(2026, 1, 1),
        timedelta(days=1),
        1j,
        " ",
    ):
        with pytest.raises(ValueError, match="test_name"):
            dashboard.create_regression_chart(bad)
        for method in (
            analyzer.analyze_trends,
            db.get_performance_trends,
            reporter.generate_text_report,
            reporter.generate_html_report,
        ):
            with pytest.raises((TypeError, ValueError), match="days"):
                method(bad)
    for bad in (0, -1, 1.5, "7"):
        with pytest.raises((TypeError, ValueError), match="days"):
            analyzer.analyze_trends(bad)
    assert analyzer.analyze_trends(7.0)["status"] == "no_data"


def test_constant_regression_baselines_in_all_reports(db):
    with db.session():
        for name, baseline in [("zero", 0), ("constant", 1), ("decimal", 0.1)]:
            for _ in range(10):
                record(db, baseline, 10, name)
            for _ in range(50):
                record(db, 4, 1, name)
    runner = CliRunner()
    result = runner.invoke(cli, ["report", "--format", "json"])
    assert result.exit_code == 0
    report = json.loads(result.output)
    json.dumps(report, allow_nan=False)
    alerts = report["regressions"]
    assert [r["regression_factor"] for r in alerts] == [40, 4, None]
    assert all(r["std_deviations"] is None for r in alerts)
    assert all(r["historical_std"] == 0 for r in alerts)
    for args, expected in [
        (["regressions"], "4.00x slower (N/A std devs)"),
        (["report"], "Regression: N/A"),
        (["report", "--format", "html"], "<td>N/A</td>"),
    ]:
        result = runner.invoke(cli, args)
        assert result.exit_code == 0
        assert "zero" in result.output
        assert expected in result.output


def test_busy_test_keeps_its_regression_baseline(db):
    with db.session():
        for duration in [0.9, 1.1] * 5:
            record(db, duration, 10)
        for _ in range(50):
            record(db, 4)
    (regression,) = PerformanceAnalyzer(db).detect_regressions()
    assert regression["historical_runs"] == 10
    assert regression["recent_runs"] == 50
    assert regression["historical_std"] == pytest.approx((0.1 / 9) ** 0.5)
    assert regression["regression_factor"] == pytest.approx(4)
    assert regression["std_deviations"] == pytest.approx(3 / (0.1 / 9) ** 0.5)


def test_parallel_loads_exclude_tests_without_timings(db):
    record(db, 6)
    record(db, 3, name="B")
    record(db, 0, name="S", status="skipped")
    result = PerformanceAnalyzer(db).calculate_parallel_efficiency(2)
    assert result["worker_loads"] == [6, 3]
    assert result["load_balance_ratio"] == 0.5


def test_skipped_only_suite_has_no_schedule(db):
    record(db, 0, status="skipped")
    assert (
        PerformanceAnalyzer(db).calculate_parallel_efficiency()["status"] == "no_data"
    )


@pytest.mark.parametrize("days", ["-1", "0"])
def test_invalid_cleanup_preserves_history(db, days):
    record(db, 2)
    record(db, 8, 10)
    result = CliRunner().invoke(cli, ["cleanup", "--days", days])
    assert db.get_test_history("A").duration.tolist() == [2, 8]
    assert result.exit_code == 2


@pytest.mark.parametrize(
    "option,value",
    [
        ("--threshold", "-1"),
        ("--threshold", "nan"),
        ("--threshold", "inf"),
        ("--threshold", "-inf"),
        ("--days", "-1"),
        ("--days", "0"),
    ],
)
def test_invalid_settings_cannot_report_a_clean_run(db, option, value):
    for duration in [1, 2, 3] * 3:
        record(db, duration, 10)
    record(db, 10)
    runner = CliRunner()
    assert "5.00x slower" in runner.invoke(cli, ["regressions"]).output
    result = runner.invoke(cli, ["regressions", option, value])
    assert result.exit_code == 2
    assert option in result.output
    assert "No performance regressions" not in result.output


def test_parallel_cli_and_chart_ignore_skips(db):
    record(db, 4)
    record(db, 2, name="B")
    record(db, 0, name="S", status="skipped")
    result = CliRunner().invoke(cli, ["parallel", "--workers", "2"])
    assert result.exit_code == 0
    assert "Load balance ratio: 0.50" in result.output
    chart = PerformanceDashboard(db).create_parallelization_chart(2)
    assert list(next(trace.y for trace in chart.data if trace.name == "Time")) == [6, 4]


def test_skipped_only_dashboard(db, tmp_path):
    record(db, 0, status="skipped")
    path = tmp_path / "dashboard.html"
    PerformanceDashboard(db).generate_dashboard(path)
    assert "No timing data" in path.read_text()


def test_moving_average_uses_previous_runs(db):
    for day, duration in enumerate([9, 5, 4, 3, 2, 1], start=1):
        record(db, duration, day)
    chart = PerformanceDashboard(db).create_regression_chart("A")
    moving = chart.data[1]
    assert list(moving.x) == sorted(moving.x)
    assert list(moving.y[-2:]) == [4.5, 7]


def test_moving_average_breaks_timestamp_ties_by_id(db):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for day, durations in enumerate([[1, 2, 3], [4, 5, 9]]):
        stamp = start + timedelta(days=day)
        for duration in durations:
            db.record_execution(Execution("A", "m", duration, "passed", stamp))
    chart = PerformanceDashboard(db).create_regression_chart("A")
    assert list(chart.data[0].y) == [1, 2, 3, 4, 5, 9]
    assert list(chart.data[1].y[-2:]) == [4.5, 7]


def test_empty_chart_has_no_estimates(db):
    chart = PerformanceDashboard(db).create_parallelization_chart(4)
    assert not chart.data
    assert chart.layout.annotations


def test_slowest_respects_days(db):
    record(db, 2)
    record(db, 8, 10)
    result = CliRunner().invoke(cli, ["slowest", "--days", "7"])
    assert result.exit_code == 0
    assert "Avg: 2.000s | Max: 2.000s | Runs: 1" in result.output


def test_skipped_only_analysis_has_no_scores(db):
    record(db, 0, name="S", status="skipped")
    result = CliRunner().invoke(cli, ["analyze", "S"])
    assert result.exit_code == 0
    assert "No valid runs" in result.output
    assert "Total runs: 0" not in result.output
    assert "Average duration" not in result.output
    assert "Stability score" not in result.output


@pytest.mark.parametrize("workers", ["0", "-1"])
def test_parallel_rejects_nonpositive_worker_count(db, workers):
    record(db, 2)
    result = CliRunner().invoke(cli, ["parallel", "--workers", workers])
    assert result.exit_code == 2
    assert "--workers" in result.output


@pytest.mark.skipif(
    not hasattr(time, "tzset"), reason="requires POSIX timezone control"
)
def test_slowest_local_times_at_utc_cutoff(db, monkeypatch):
    now = datetime.now(timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.astimezone().replace(tzinfo=None)

    try:
        with monkeypatch.context() as patch:
            patch.setenv("TZ", "UTC+6")
            time.tzset()
            patch.setattr(
                "worldenergydata.testing.performance.database.datetime", Clock
            )
            for age, duration in [(1, 2), (21, 8), (24, 30)]:
                stamp = (now - timedelta(hours=age)).astimezone().replace(tzinfo=None)
                db.record_execution(Execution("A", "m", duration, "passed", stamp))
            result = CliRunner().invoke(cli, ["slowest", "--days", "1"])
            assert result.exit_code == 0
            assert "Avg: 5.000s | Max: 8.000s | Runs: 2" in result.output
    finally:
        time.tzset()


def test_regression_samples_split_by_module_and_utc_instant(db):
    cutoff = datetime(2025, 1, 1, tzinfo=timezone(timedelta(hours=-6)))
    for name, duration, offset in [("m", 1, 0), ("m", 4, 1), ("other", 99, 0)]:
        stamp = cutoff.astimezone(timezone.utc) + timedelta(microseconds=offset)
        db.record_execution(Execution("A", name, duration, "passed", stamp))
    before, after = db.get_regression_samples("A", cutoff, module="m")
    assert before.tolist() == [1]
    assert after.tolist() == [4]


def test_regression_sample_inputs(db):
    args = dict(test_name="A", module="m", cutoff=datetime.now(), limit=50)
    for field in args:
        for bad in (
            True,
            np.bool_(True),
            np.ma.masked,
            np.int32(1),
            np.timedelta64(1, "D"),
            np.datetime64("2020-01-01"),
            timedelta(1),
            np.nan,
            None,
            1j,
            " ",
            pd.NaT,
        ):
            with pytest.raises((TypeError, ValueError), match=field):
                db.get_regression_samples(**{**args, field: bad})


def test_pytest_summary_shows_zero_baseline(db, monkeypatch, capsys):
    from tests import conftest
    from worldenergydata.testing.performance import TestPerformanceTracker

    for _ in range(9):
        record(db, 0, 10)
    record(db, 4)
    tracker = TestPerformanceTracker(db.db_path)
    monkeypatch.setattr(conftest, "_performance_tracker", tracker)
    monkeypatch.setattr(conftest, "_performance_db_path", db.db_path)
    conftest.pytest_report_performance(None)
    assert "A: N/A" in capsys.readouterr().out
