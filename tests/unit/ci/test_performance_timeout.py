"""A slow performance write must run outside the test timeout alarm."""

import os
import sqlite3
from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.slow
def test_slow_tracker_write_outlives_test_timeout(pytester, monkeypatch):
    """A 1.2 s write exceeds a 1 s alarm but retains the passing call record."""
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "PYTEST_ADDOPTS"):
        monkeypatch.delenv(key, raising=False)
    source_paths = [str(REPO_ROOT / "src")]
    source_paths.extend(str(path) for path in (REPO_ROOT / "packages").glob("*/src"))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(source_paths))
    pytester.makeini("[pytest]\n")
    pytester.makeconftest(
        (REPO_ROOT / "tests/conftest.py").read_text()
        + """
import time

_original_end_test = TestPerformanceTracker.end_test

def _slow_end_test(self, *args, **kwargs):
    time.sleep(1.2)
    return _original_end_test(self, *args, **kwargs)

TestPerformanceTracker.end_test = _slow_end_test
"""
    )
    pytester.makepyfile(
        """
import pytest

@pytest.mark.timeout(1)
def test_sample():
    assert True
"""
    )
    database = pytester.path / "performance.db"
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    result = pytester.runpytest_subprocess(
        "-q",
        "-p",
        "no:cacheprovider",
        "-p",
        "pytest_timeout",
        f"--performance-db-path={database}",
        timeout=60,
    )
    result.assert_outcomes(passed=1)
    assert result.ret == 0
    assert "INTERNALERROR" not in result.stdout.str() + result.stderr.str()
    with sqlite3.connect(database) as connection:
        rows = connection.execute(
            "SELECT test_name, status FROM test_executions"
        ).fetchall()
    assert rows == [("test_sample", "passed")]


@pytest.mark.slow
def test_slow_tracker_setup_runs_outside_test_timeout(pytester, monkeypatch):
    """Opening the tracker database must not count against a 1 s test alarm.

    On a slow runner disk the first ``PRAGMA journal_mode = WAL`` can exceed one
    second. The tracker is built before any test protocol, so a short
    ``@pytest.mark.timeout`` never covers its construction.
    """
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "PYTEST_ADDOPTS"):
        monkeypatch.delenv(key, raising=False)
    source_paths = [str(REPO_ROOT / "src")]
    source_paths.extend(str(path) for path in (REPO_ROOT / "packages").glob("*/src"))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(source_paths))
    pytester.makeini("[pytest]\n")
    pytester.makeconftest(
        (REPO_ROOT / "tests/conftest.py").read_text()
        + """
import time

_original_init = TestPerformanceTracker.__init__

def _slow_init(self, *args, **kwargs):
    time.sleep(1.2)
    return _original_init(self, *args, **kwargs)

TestPerformanceTracker.__init__ = _slow_init
"""
    )
    pytester.makepyfile(
        """
import pytest

@pytest.mark.timeout(1)
def test_sample():
    assert True
"""
    )
    database = pytester.path / "performance.db"
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    result = pytester.runpytest_subprocess(
        "-q",
        "-p",
        "no:cacheprovider",
        "-p",
        "pytest_timeout",
        f"--performance-db-path={database}",
        timeout=60,
    )
    result.assert_outcomes(passed=1)
    assert result.ret == 0
    with sqlite3.connect(database) as connection:
        rows = connection.execute(
            "SELECT test_name, status FROM test_executions"
        ).fetchall()
    assert rows == [("test_sample", "passed")]
