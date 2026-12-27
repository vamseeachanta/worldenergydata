"""Regression cases for persisted performance metrics and pytest sessions."""

import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from worldenergydata.testing.performance import (
    PerformanceDatabase,
    PerformanceReporter,
)
from worldenergydata.testing.performance import TestExecutionRecord as Record
from worldenergydata.testing.performance import TestPerformanceTracker as Tracker

pytest_plugins = ["pytester"]


@pytest.fixture
def db(tmp_path):
    return PerformanceDatabase(tmp_path / "metrics.db")


def record(db, duration=2, status="passed", age=0, module="a.py", name="test_run"):
    timestamp = datetime.now() - timedelta(hours=age)
    db.record_execution(Record(name, module, duration, status, timestamp))


@pytest.mark.parametrize("days", [-1, True, False])
def test_invalid_retention_preserves_history(db, days):
    record(db, age=72)
    record(db, age=1 / 6)
    with pytest.raises(ValueError):
        db.cleanup_old_records(days)
    assert len(db.get_test_history("test_run")) == 2


@pytest.mark.skipif(
    not hasattr(time, "tzset"), reason="requires POSIX timezone control"
)
def test_local_history_uses_utc_cutoffs(db, monkeypatch):
    try:
        with monkeypatch.context() as patch:
            patch.setenv("TZ", "UTC+6")
            time.tzset()
            record(db, age=20)
            db.record_execution(
                Record(
                    "older",
                    "b.py",
                    1,
                    "passed",
                    datetime.now(timezone.utc) - timedelta(hours=25),
                )
            )
            assert db.get_slowest_tests(time_window=1)["test_name"].tolist() == [
                "test_run"
            ]
            assert db.get_performance_trends(1)["total_tests"].sum() == 1
            db.cleanup_old_records(1)
            assert len(db.get_test_history("test_run")) == 1
            assert db.get_test_history("older").empty
    finally:
        time.tzset()


def test_latest_status_by_time(db):
    record(db, status="failed")
    record(db, age=1)
    stats = db.get_test_statistics().iloc[0]
    assert stats.last_run_status == "failed"
    assert stats.last_run_timestamp == db.get_test_history("test_run").iloc[0].timestamp


def test_module_statistics(db):
    record(db, duration=100)
    for _ in range(3):
        record(db, module="b.py")
    stats = db.get_test_statistics()
    assert stats.avg_duration.tolist() == [100, 2]
    assert stats.module.tolist() == ["a.py", "b.py"]
    assert stats.total_runs.tolist() == [1, 3]
    assert len(db.get_test_history("test_run", module="b.py")) == 3
    assert db.detect_performance_regression("test_run", module="b.py") is None
    with pytest.raises(ValueError, match="module"):
        db.detect_performance_regression("test_run")


def test_upgrade_legacy_statistics(db):
    record(db, duration=100)
    record(db, module="b.py")
    with db._get_connection() as conn:
        conn.execute("DROP TABLE test_statistics")
        conn.execute(
            "CREATE TABLE test_statistics(test_name TEXT UNIQUE, total_runs INTEGER)"
        )
        conn.execute("INSERT INTO test_statistics VALUES ('test_run', 2)")
        conn.execute("UPDATE test_executions SET timestamp='2026-01-01T05:00:00+05:00'")
        conn.commit()
    for _ in range(2):
        reopened = PerformanceDatabase(db.db_path)
        stats = reopened.get_test_statistics()
        assert stats.total_runs.tolist() == [1, 1]
        assert stats.avg_duration.tolist() == [100, 2]
        assert (stats.last_run_timestamp == datetime(2026, 1, 1)).all()


def test_cleanup_rebuilds_statistics(db):
    record(db, duration=20, age=2400)
    record(db, name="expired", age=2400)
    record(db, status="failed")
    db.cleanup_old_records(90)
    stats = db.get_test_statistics()
    assert stats.total_runs.tolist() == [1]
    assert stats.avg_duration.tolist() == [2]
    record(db, status="failed")
    stats = db.get_test_statistics().iloc[0]
    assert (stats.total_runs, stats.total_failures, stats.success_rate) == (2, 2, 0)


def test_statistics_period(db):
    record(db, duration=20, age=720)
    record(db, status="failed")
    stats = PerformanceReporter(db).generate_json_report(7)["statistics"]
    assert stats == dict(
        total_unique_tests=1,
        total_executions=1,
        overall_success_rate=0,
        total_duration=2,
    )


def test_statistics_weight_executions(db):
    for _ in range(9):
        record(db, status="failed")
    record(db, duration=4, name="other")
    reporter = PerformanceReporter(db)
    stats = reporter.generate_json_report()["statistics"]
    assert stats == dict(
        total_unique_tests=2,
        total_executions=10,
        overall_success_rate=10,
        total_duration=22,
    )
    assert ">10.0%<" in reporter.generate_html_report()


def test_zero_baseline(db):
    for age, duration in enumerate([1, 0, 0]):
        record(db, duration=duration, age=age)
    regression = db.detect_performance_regression("test_run")
    assert regression["threshold"] == 0
    assert regression["regression_factor"] is None


def report(status="passed", keywords=None):
    return pytest.TestReport(
        "a.py::t",
        ("a.py", 1, "t"),
        {"t": 1} if keywords is None else keywords,
        status,
        None,
        "call",
    )


def test_session_isolation(tmp_path):
    path = tmp_path / "shared.db"
    first = Tracker(path)
    first.test_start_times["a.py::t"] = 10
    first.end_test("a.py::t", report(), 12)
    second = Tracker(path)
    second.test_start_times["a.py::t"] = 10
    second.end_test("a.py::t", report("failed"), 11)
    assert second.get_session_summary() == dict(
        total_tests=1,
        total_duration=1,
        avg_duration=1,
        passed_tests=0,
        failed_tests=1,
        success_rate=0,
    )


def test_interval_cpu(tmp_path, monkeypatch):
    tracker = Tracker(tmp_path / "metrics.db")
    monkeypatch.setattr(tracker.process, "cpu_percent", iter([80, 20]).__next__)
    tracker.start_test("a.py::t")
    tracker.end_test("a.py::t", report())
    assert tracker.db.get_test_history("t").iloc[0].cpu_usage == 20


@pytest.mark.parametrize("end", [0, True, float("inf"), float("nan"), "11"])
def test_invalid_end_time(tmp_path, end):
    tracker = Tracker(tmp_path / "metrics.db")
    tracker.test_start_times["a.py::t"] = 10
    with pytest.raises(ValueError):
        tracker.end_test("a.py::t", report(), end)
    assert tracker.db.get_test_history("t").empty
    assert tracker.get_session_summary()["total_tests"] == 0


def test_empty_keywords(tmp_path):
    tracker = Tracker(tmp_path / "metrics.db")
    tracker.start_test("a.py::t")
    tracker.end_test("a.py::t", report(keywords={}))
    row = tracker.db.get_test_history("t").iloc[0]
    assert row.status == "passed"
    assert row.tags is None


@pytest.mark.slow
@pytest.mark.parametrize("repository_hooks", [True, False])
def test_fixture_errors_count_once(pytester, monkeypatch, repository_hooks):
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    pytester.makeini("[pytest]")
    if repository_hooks:
        pytester.makeconftest((Path(__file__).parents[2] / "conftest.py").read_text())
        args = ["--performance-db-path=metrics.db"]
    else:
        pytester.makeconftest(
            """
from worldenergydata.testing.performance.tracker import (
    PytestPerformancePlugin, TestPerformanceTracker,
)

def pytest_configure(config):
    config.pluginmanager.register(PytestPerformancePlugin(TestPerformanceTracker("metrics.db")))
"""
        )
        args = []
    pytester.makepyfile(
        """
import pytest

@pytest.fixture
def setup_error():
    raise RuntimeError("setup")

@pytest.fixture
def teardown_error():
    yield
    raise RuntimeError("teardown")

def test_clean(): pass
def test_teardown(teardown_error): pass
def test_setup(setup_error): pass
"""
    )
    result = pytester.runpytest_subprocess("-q", *args)
    result.assert_outcomes(passed=2, errors=2)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    if repository_hooks:
        result.stdout.fnmatch_lines(["*Success Rate: 33.3%*"])
    with sqlite3.connect(pytester.path / "metrics.db") as conn:
        assert conn.execute(
            "SELECT test_name, status FROM test_executions ORDER BY id"
        ).fetchall() == [
            ("test_clean", "passed"),
            ("test_teardown", "failed"),
            ("test_setup", "failed"),
        ]
