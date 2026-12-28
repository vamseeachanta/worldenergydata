"""
Test performance tracker using pytest hooks.
"""

import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import psutil
import pytest

from worldenergydata.common.logging import get_logger

from .database import PerformanceDatabase, TestExecutionRecord

logger = get_logger(__name__)


class TestPerformanceTracker:
    """Track test performance metrics during execution."""

    def __init__(self, db_path: Optional[Path] = None):
        """
        Initialize performance tracker.

        Args:
            db_path: Path to performance database
        """
        self.db = PerformanceDatabase(db_path)
        self.test_start_times: Dict[str, float] = {}
        self.test_memory_start: Dict[str, float] = {}
        self._reports = {}
        self._total = self._passed = self._failed = 0
        self._duration = 0.0
        self.process = psutil.Process()

    def start_test(self, nodeid: str):
        """
        Record test start metrics.

        Args:
            nodeid: Test node ID
        """
        self.test_start_times[nodeid] = time.perf_counter()

        # Record resource usage at start
        try:
            self.test_memory_start[nodeid] = (
                self.process.memory_info().rss / 1024 / 1024
            )  # MB
            self.process.cpu_percent()  # Prime the interval measurement.
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    def record_phase(self, report: pytest.TestReport):
        """Keep one outcome per test, giving fixture failures precedence."""
        previous = self._reports.get(report.nodeid)
        if previous and previous[0].failed:
            return
        if report.when == "call" or report.failed or report.skipped:
            self._reports[report.nodeid] = (report, time.perf_counter())

    def finish_test(self, nodeid: str):
        """Write after teardown, once any test timeout has been disarmed."""
        result = self._reports.pop(nodeid, None)
        if result:
            self.end_test(nodeid, *result)

    def end_test(
        self,
        nodeid: str,
        report: pytest.TestReport,
        end_time: Optional[float] = None,
    ):
        """
        Record test end metrics and save to database.

        Args:
            nodeid: Test node ID
            report: Pytest test report
            end_time: time.perf_counter() value when the test ended; defaults
                to now (callers that record later pass the original end time)
        """
        if nodeid not in self.test_start_times:
            return

        # Calculate duration
        if end_time is None:
            end_time = time.perf_counter()
        start_time = self.test_start_times[nodeid]
        if not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            for value in (start_time, end_time)
        ):
            raise ValueError("Expected finite numeric performance timestamps")
        duration = end_time - start_time
        if not math.isfinite(duration) or duration < 0:
            raise ValueError("Duration must be finite and nonnegative")

        # Calculate resource usage
        memory_usage = None
        cpu_usage = None

        try:
            current_memory = self.process.memory_info().rss / 1024 / 1024
            memory_usage = current_memory - self.test_memory_start.get(
                nodeid, current_memory
            )
            cpu_usage = self.process.cpu_percent()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

        # Determine test status
        if report.passed:
            status = "passed"
        elif report.failed:
            status = "failed"
        elif report.skipped:
            status = "skipped"
        else:
            status = "unknown"

        # Extract test name and module
        parts = nodeid.split("::")
        if len(parts) >= 2:
            module = parts[0]
            test_name = "::".join(parts[1:])
        else:
            module = nodeid
            test_name = nodeid

        # Get error message if failed
        error_message = None
        if report.failed and report.longrepr:
            error_message = str(report.longrepr)[:500]  # Limit error message length

        # Determine test size based on duration
        if duration < 0.1:
            test_size = "small"
        elif duration < 1.0:
            test_size = "medium"
        else:
            test_size = "large"

        # Create execution record
        record = TestExecutionRecord(
            test_name=test_name,
            module=module,
            duration=duration,
            status=status,
            timestamp=datetime.now(timezone.utc),
            memory_usage=memory_usage,
            cpu_usage=cpu_usage,
            error_message=error_message,
            test_size=test_size,
            tags=list(getattr(report, "keywords", ())) or None,
        )

        # Save to database
        self.db.record_execution(record)
        self._total += 1
        self._duration += duration
        self._passed += status == "passed"
        self._failed += status == "failed"

        # Clean up
        self.test_start_times.pop(nodeid, None)
        self.test_memory_start.pop(nodeid, None)

    def get_session_summary(self) -> Dict[str, Any]:
        """
        Get summary of the current test session.

        Returns:
            Dictionary with session metrics
        """
        return {
            "total_tests": self._total,
            "total_duration": self._duration,
            "avg_duration": self._duration / self._total if self._total else 0,
            "passed_tests": self._passed,
            "failed_tests": self._failed,
            "success_rate": 100 * self._passed / self._total if self._total else 0,
        }


# Pytest plugin implementation
class PytestPerformancePlugin:
    """Pytest plugin for performance tracking."""

    def __init__(self, tracker: Optional[TestPerformanceTracker] = None):
        """
        Initialize plugin.

        Args:
            tracker: Performance tracker instance
        """
        self.tracker = tracker or TestPerformanceTracker()

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_setup(self, item):
        """Called before test setup."""
        self.tracker.start_test(item.nodeid)

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        """Called to create test report."""
        outcome = yield
        self.tracker.record_phase(outcome.get_result())

    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item, nextitem):
        yield
        self.tracker.finish_test(item.nodeid)

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session, exitstatus):
        """Called after test session finishes."""
        summary = self.tracker.get_session_summary()

        logger.info("\n" + "=" * 60)
        logger.info("Test Performance Summary")
        logger.info("=" * 60)
        logger.info(f"Total Tests: {summary['total_tests']}")
        logger.info(f"Total Duration: {summary['total_duration']:.2f}s")
        logger.info(f"Average Duration: {summary['avg_duration']:.3f}s")
        logger.info(f"Success Rate: {summary['success_rate']:.1f}%")
        logger.info("=" * 60)


def pytest_configure(config):
    """Register the plugin."""
    config.pluginmanager.register(PytestPerformancePlugin(), "performance_tracker")
