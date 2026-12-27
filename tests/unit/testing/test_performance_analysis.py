"""Performance analysis through SQLite, Click and the dashboard."""

from datetime import datetime, timedelta

import pytest
from click.testing import CliRunner

from worldenergydata.testing.performance import (
    PerformanceAnalyzer,
    PerformanceDashboard,
    PerformanceDatabase,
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


def test_busy_test_keeps_its_regression_baseline(db):
    for duration in [0.9, 1.1] * 5:
        record(db, duration, 10)
    for _ in range(50):
        record(db, 4)
    (regression,) = PerformanceAnalyzer(db).detect_regressions()
    assert regression["historical_runs"] == 10
    assert regression["recent_runs"] == 50
    assert regression["historical_std"] == pytest.approx((0.1 / 9) ** 0.5)
    assert regression["regression_factor"] == pytest.approx(4)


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
