"""
Performance database for storing test execution metrics.
"""

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from worldenergydata.analysis.small_operator_screen.screen import _integer, _text

# Preserve the existing connection budget, also asserted by
# tests/unit/ci/test_performance_tracker_concurrency.py::test_explicit_database_has_busy_timeout.
_CONNECTION_TIMEOUT = 30.0
# Reuse the contention polling interval from that file's WRITER rendezvous.
# This is a scheduling policy, not a SQLite correctness threshold.
_CONNECTION_RETRY_INTERVAL = 0.01


def _utc_timestamp(value: datetime) -> str:
    """Naive inputs are local wall times. Store fixed-width UTC for SQLite."""
    utc = value.astimezone(timezone.utc).replace(tzinfo=None)
    return utc.isoformat(timespec="microseconds")


def _cutoff(days: int) -> str:
    return _utc_timestamp(datetime.now(timezone.utc) - timedelta(days=days))


def _is_setup_contention(error: sqlite3.OperationalError) -> bool:
    """Recognize SQLite contention without hiding other operational failures."""
    code = getattr(error, "sqlite_errorcode", None)
    if code is not None:
        # SQLite Result and Error Codes (2026), sections 2 and 5:
        # https://www.sqlite.org/rescode.html
        # Primary codes occupy eight bits; BUSY=5 and LOCKED=6.
        return (code & 0xFF) in (5, 6)
    # Python sqlite3 docs (3.11), Error.sqlite_errorcode: added in 3.11.
    # On older Python versions accept only SQLite's specific lock messages.
    return str(error) in (
        "database is locked",
        "database table is locked",
        "database schema is locked",
    )


@dataclass
class TestExecutionRecord:
    """Record of a single test execution."""

    test_name: str
    module: str
    duration: float
    status: str  # passed, failed, skipped
    timestamp: datetime
    memory_usage: Optional[float] = None
    cpu_usage: Optional[float] = None
    error_message: Optional[str] = None
    test_size: Optional[str] = None  # small, medium, large
    tags: Optional[List[str]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for storage."""
        data = asdict(self)
        data["timestamp"] = _utc_timestamp(self.timestamp)
        if self.tags:
            data["tags"] = json.dumps(self.tags)
        return data


class PerformanceDatabase:
    """SQLite database for test performance metrics."""

    _session = None  # (thread id, connection) while session() is open

    def __init__(self, db_path: Optional[Path] = None):
        """
        Initialize performance database.

        Args:
            db_path: Path to SQLite database file
        """
        if db_path is None:
            db_path = Path(".test_performance.db")

        self.db_path = db_path
        self._init_database()

    def _init_database(self):
        """Initialize database schema."""
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS test_executions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    test_name TEXT NOT NULL,
                    module TEXT NOT NULL,
                    duration REAL NOT NULL,
                    status TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    memory_usage REAL,
                    cpu_usage REAL,
                    error_message TEXT,
                    test_size TEXT,
                    tags TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """
            )

            # Create indexes for common queries
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_test_name
                ON test_executions(test_name)
            """
            )

            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_timestamp
                ON test_executions(timestamp)
            """
            )

            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_module
                ON test_executions(module)
            """
            )

            # Serialize the one-time migration against other pytest workers.
            conn.execute("BEGIN IMMEDIATE")
            columns = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(test_statistics)")
            }
            legacy = columns and "module" not in columns
            if legacy:
                # Older trackers stored local wall time without an offset.
                conn.create_function(
                    "to_utc",
                    1,
                    lambda value: _utc_timestamp(datetime.fromisoformat(value)),
                )
                conn.execute("UPDATE test_executions SET timestamp = to_utc(timestamp)")
                conn.execute("DROP TABLE test_statistics")

            conn.execute(
                """CREATE INDEX IF NOT EXISTS idx_execution_history
                   ON test_executions(test_name, module, timestamp)"""
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS test_statistics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    test_name TEXT NOT NULL,
                    module TEXT NOT NULL,
                    total_runs INTEGER DEFAULT 0,
                    total_passes INTEGER DEFAULT 0,
                    total_failures INTEGER DEFAULT 0,
                    avg_duration REAL,
                    min_duration REAL,
                    max_duration REAL,
                    std_duration REAL,
                    last_run_timestamp TEXT,
                    last_run_status TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(module, test_name)
                )
            """
            )

            if legacy:
                for module, name in conn.execute(
                    "SELECT DISTINCT module, test_name FROM test_executions"
                ):
                    self._refresh_statistics(conn, module, name)

            # Create performance trends table
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS performance_trends (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    total_tests INTEGER,
                    total_duration REAL,
                    avg_duration REAL,
                    passed_tests INTEGER,
                    failed_tests INTEGER,
                    skipped_tests INTEGER,
                    slowest_test TEXT,
                    slowest_duration REAL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(date)
                )
            """
            )

            conn.commit()

    @contextmanager
    def _get_connection(self):
        """Retry connection/WAL setup within one budget, never replaying a body.

        SQLite may return BUSY without invoking its busy handler:
        https://www.sqlite.org/c3ref/busy_handler.html (2026).
        Failed connections are closed before waiting so they retain no locks.
        """
        deadline = time.monotonic() + _CONNECTION_TIMEOUT
        timeout = _CONNECTION_TIMEOUT
        while True:
            conn = None
            try:
                conn = sqlite3.connect(str(self.db_path), timeout=timeout)
                conn.row_factory = sqlite3.Row
                # SQLite returns the effective mode if WAL is unsupported.
                conn.execute("PRAGMA journal_mode = WAL").fetchone()
                # One commit per test per worker; under the default FULL each
                # is an fsync. WAL + NORMAL syncs at checkpoints and stays
                # corruption-safe: https://www.sqlite.org/pragma.html (2026).
                conn.execute("PRAGMA synchronous = NORMAL")
                # Keep the original write budget after a shortened setup wait.
                # SQLite PRAGMA busy_timeout (2026) uses milliseconds, whereas
                # Python sqlite3.connect (3.11) uses seconds: 1000 ms per s.
                # https://www.sqlite.org/pragma.html#pragma_busy_timeout
                conn.execute(f"PRAGMA busy_timeout = {int(_CONNECTION_TIMEOUT * 1000)}")
            except BaseException as error:
                if conn is not None:
                    conn.close()
                if not isinstance(error, sqlite3.OperationalError):
                    raise
                if not _is_setup_contention(error):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                time.sleep(min(_CONNECTION_RETRY_INTERVAL, remaining))
                timeout = deadline - time.monotonic()
                if timeout <= 0:
                    raise
            else:
                break
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def session(self):
        """Keep one connection open for record_execution calls in this thread.

        Opening a connection and setting its pragmas takes longer than writing
        a record, and a test session writes one record per test. Every record
        is still committed before record_execution returns.
        """
        with self._get_connection() as conn:
            previous = self._session
            self._session = (threading.get_ident(), conn)
            try:
                yield
            finally:
                self._session = previous

    @contextmanager
    def _write_connection(self):
        """The session connection in its own thread; otherwise a new connection."""
        if self._session is None or self._session[0] != threading.get_ident():
            with self._get_connection() as conn:
                yield conn
            return
        conn = self._session[1]
        try:
            yield conn
        except BaseException:
            conn.rollback()  # a closed connection would drop the partial write too
            raise

    def record_execution(self, record: TestExecutionRecord):
        """
        Record a test execution.

        Args:
            record: Test execution record
        """
        with self._write_connection() as conn:
            data = record.to_dict()

            conn.execute(
                """
                INSERT INTO test_executions (
                    test_name, module, duration, status, timestamp,
                    memory_usage, cpu_usage, error_message, test_size, tags
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    data["test_name"],
                    data["module"],
                    data["duration"],
                    data["status"],
                    data["timestamp"],
                    data.get("memory_usage"),
                    data.get("cpu_usage"),
                    data.get("error_message"),
                    data.get("test_size"),
                    data.get("tags"),
                ),
            )

            # Update statistics
            self._update_statistics(conn, record)

            conn.commit()

    def _update_statistics(self, conn: sqlite3.Connection, record: TestExecutionRecord):
        self._refresh_statistics(conn, record.module, record.test_name)

    def _refresh_statistics(self, conn: sqlite3.Connection, module: str, name: str):
        """Derive all fields from the same retained history, including backfills."""
        key = (module, name)
        latest = conn.execute(
            """
            SELECT timestamp, status FROM test_executions
            WHERE module = ? AND test_name = ?
            ORDER BY timestamp DESC, id DESC LIMIT 1
            """,
            key,
        ).fetchone()
        if latest is None:
            conn.execute(
                "DELETE FROM test_statistics WHERE module = ? AND test_name = ?", key
            )
            return

        stats = conn.execute(
            """
            SELECT COUNT(*), SUM(status = 'passed'), SUM(status = 'failed'),
                   AVG(elapsed), MIN(elapsed), MAX(elapsed),
                   AVG(elapsed * elapsed) - AVG(elapsed) * AVG(elapsed) AS variance
            FROM (
                SELECT status, CASE WHEN status != 'skipped' THEN duration END AS elapsed
                FROM test_executions WHERE module = ? AND test_name = ?
            )
            """,
            key,
        ).fetchone()
        std = max(stats["variance"] or 0.0, 0.0) ** 0.5
        conn.execute(
            """
            INSERT OR REPLACE INTO test_statistics (
                id, module, test_name, total_runs, total_passes, total_failures,
                avg_duration, min_duration, max_duration, std_duration,
                last_run_timestamp, last_run_status
            ) VALUES (
                (SELECT id FROM test_statistics WHERE module = ? AND test_name = ?),
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (*key, *key, *stats[:-1], std, *latest),
        )

    def get_report_statistics(self, days: int) -> Dict[str, Any]:
        """Count distinct tests and weight the overview by individual executions."""
        with self._get_connection() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total_unique_tests, SUM(runs) AS total_executions,
                       100.0 * SUM(passes) / SUM(runs) AS overall_success_rate,
                       SUM(elapsed) AS total_duration
                FROM (
                    SELECT COUNT(*) AS runs, SUM(status = 'passed') AS passes,
                           SUM(duration) AS elapsed
                    FROM test_executions WHERE timestamp > ?
                    GROUP BY module, test_name
                )
                """,
                (_cutoff(days),),
            ).fetchone()
            return dict(row) if row["total_unique_tests"] else {}

    def get_test_history(
        self, test_name: str, limit: int = 100, *, module: Optional[str] = None
    ) -> pd.DataFrame:
        """
        Get execution history for a test.

        Args:
            test_name: Name of the test
            limit: Maximum number of records to return
            module: Restrict history to this module if provided

        Returns:
            DataFrame with test execution history
        """
        with self._get_connection() as conn:
            query = """
                SELECT * FROM test_executions
                WHERE test_name = ? AND (? IS NULL OR module = ?)
                ORDER BY timestamp DESC, id DESC
                LIMIT ?
            """

            df = pd.read_sql_query(
                query, conn, params=(test_name, module, module, limit)
            )

            if not df.empty:
                df["timestamp"] = pd.to_datetime(df["timestamp"], format="ISO8601")

            return df

    def get_regression_samples(
        self, test_name: str, cutoff: datetime, limit: int = 50, *, module: str
    ) -> tuple[pd.Series, pd.Series]:
        """Return measured durations at/before and after a datetime cutoff.

        Names are nonblank strings. Naive datetimes are local, aware ones
        represent an instant. Each limit is a nonnegative Python integer
        or integral float, as for get_measured_history.
        """
        _text(test_name, "test_name")
        _text(module, "module")
        limit = _integer(limit, "limit", 0)
        if not isinstance(cutoff, datetime) or pd.isna(cutoff):
            raise ValueError("cutoff must be a valid datetime")
        boundary = _utc_timestamp(cutoff)
        with self._get_connection() as conn:
            samples = []
            for comparison in ("<=", ">"):
                query = f"""
                    SELECT duration FROM test_executions
                    WHERE test_name = ? AND module = ? AND status != 'skipped'
                      AND timestamp {comparison} ?
                    ORDER BY timestamp DESC, id DESC
                    LIMIT ?
                """
                params = (test_name, module, boundary, limit)
                samples.append(
                    pd.read_sql_query(query, conn, params=params)["duration"]
                )
            return samples[0], samples[1]

    def get_measured_history(
        self, test_name: str, module: str, limit: int = 100
    ) -> pd.DataFrame:
        """Latest executions with a measured duration, newest first.

        Skipped executions carry only setup time, so they are left out before
        ``limit`` is applied. Accepted: ``test_name`` and ``module`` nonempty
        text, ``limit`` a nonnegative Python ``int`` (or integral ``float``).
        Refused: booleans (NumPy included), NumPy integers, ``np.timedelta64``,
        NaN, infinity, None, masked, datetime, timedelta, complex and text
        limits, and blank or non-text names.
        """
        _text(test_name, "test_name")
        _text(module, "module")
        limit = _integer(limit, "limit", 0)
        with self._get_connection() as conn:
            df = pd.read_sql_query(
                """
                SELECT * FROM test_executions
                WHERE test_name = ? AND module = ? AND status != 'skipped'
                ORDER BY timestamp DESC, id DESC
                LIMIT ?
                """,
                conn,
                params=(test_name, module, limit),
            )
            if not df.empty:
                df["timestamp"] = pd.to_datetime(df["timestamp"], format="ISO8601")
            return df

    def get_slowest_tests(
        self, limit: int = 10, time_window: Optional[int] = None
    ) -> pd.DataFrame:
        """
        Get slowest tests.

        Args:
            limit: Number of tests to return
            time_window: Time window in days (None for all time)

        Returns:
            DataFrame with slowest tests
        """
        with self._get_connection() as conn:
            if time_window is not None:
                query = """
                    SELECT
                        test_name,
                        module,
                        AVG(duration) as avg_duration,
                        MAX(duration) as max_duration,
                        COUNT(*) as execution_count
                    FROM test_executions
                    WHERE timestamp > ?
                        AND status != 'skipped'
                    GROUP BY test_name, module
                    ORDER BY avg_duration DESC
                    LIMIT ?
                """
                params = (_cutoff(time_window), limit)
            else:
                query = """
                    SELECT
                        test_name,
                        module,
                        AVG(duration) as avg_duration,
                        MAX(duration) as max_duration,
                        COUNT(*) as execution_count
                    FROM test_executions
                    WHERE status != 'skipped'
                    GROUP BY test_name, module
                    ORDER BY avg_duration DESC
                    LIMIT ?
                """
                params = (limit,)

            return pd.read_sql_query(query, conn, params=params)

    def get_performance_trends(self, days: int = 30) -> pd.DataFrame:
        """
        Get performance trends over time.

        Args:
            days: Positive Python integer or integral float.

        Returns:
            Daily counts include skips. Durations measure non-skipped runs only.
        """
        days = _integer(days, "days")
        with self._get_connection() as conn:
            query = """
                SELECT
                    DATE(timestamp) as date,
                    COUNT(*) as total_tests,
                    SUM(elapsed) as total_duration,
                    AVG(elapsed) as avg_duration,
                    SUM(CASE WHEN status = 'passed' THEN 1 ELSE 0 END) as passed_tests,
                    SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed_tests,
                    SUM(CASE WHEN status = 'skipped' THEN 1 ELSE 0 END) as skipped_tests,
                    MAX(elapsed) as max_duration
                FROM (
                    SELECT timestamp, status,
                           CASE WHEN status != 'skipped' THEN duration END AS elapsed
                    FROM test_executions WHERE timestamp > ?
                )
                GROUP BY DATE(timestamp)
                ORDER BY date DESC
            """

            df = pd.read_sql_query(query, conn, params=(_cutoff(days),))

            if not df.empty:
                df["date"] = pd.to_datetime(df["date"])
                df["success_rate"] = df["passed_tests"] / df["total_tests"] * 100

            return df

    def get_test_statistics(self) -> pd.DataFrame:
        """
        Get overall test statistics.

        Returns:
            DataFrame with test statistics
        """
        with self._get_connection() as conn:
            query = """
                SELECT * FROM test_statistics
                ORDER BY avg_duration DESC
            """

            df = pd.read_sql_query(query, conn)

            if not df.empty:
                df["success_rate"] = (
                    df["total_passes"] / df["total_runs"] * 100
                ).round(2)
                df["last_run_timestamp"] = pd.to_datetime(
                    df["last_run_timestamp"], format="ISO8601"
                )

            return df

    def detect_performance_regression(
        self, test_name: str, threshold: float = 1.5, *, module: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Detect if a test has regressed in performance.

        Args:
            test_name: Name of the test
            module: Required when multiple modules share the name
            threshold: Multiplier for standard deviation (default 1.5)

        Returns:
            Regression details if detected, None otherwise
        """
        with self._get_connection() as conn:
            # Compare the latest execution against prior history only. The
            # aggregate statistics table includes the latest run, which dilutes
            # large regressions and can hide exactly the slowdown being tested.
            rows = conn.execute(
                """
                SELECT duration, timestamp, module
                FROM test_executions
                WHERE test_name = ? AND status != 'skipped'
                  AND (? IS NULL OR module = ?)
                ORDER BY timestamp DESC, id DESC
            """,
                (test_name, module, module),
            ).fetchall()

            if len({row["module"] for row in rows}) > 1:
                raise ValueError("Specify module for an ambiguous test name")
            if len(rows) < 3:
                return None

            recent = rows[0]
            historical_durations = [row["duration"] for row in rows[1:]]
            avg_duration = float(np.mean(historical_durations))
            std_duration = float(np.std(historical_durations, ddof=1))

            # A zero-variance history is still useful: any latest duration above
            # the mean by the configured multiplier is a regression when the
            # threshold is effectively the historical mean.
            upper_bound = avg_duration + (threshold * std_duration)

            if recent["duration"] > upper_bound:
                return {
                    "test_name": test_name,
                    "current_duration": recent["duration"],
                    "avg_duration": avg_duration,
                    "std_duration": std_duration,
                    "threshold": upper_bound,
                    "regression_factor": (
                        recent["duration"] / avg_duration if avg_duration else None
                    ),
                    "timestamp": recent["timestamp"],
                }

            return None

    def cleanup_old_records(self, days: int = 90):
        """
        Clean up old test execution records.

        Args:
            days: Number of days of history to keep
        """
        if isinstance(days, bool) or not isinstance(days, int) or days < 0:
            raise ValueError("Retention must be a nonnegative integer number of days")
        cutoff = _cutoff(days)
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            affected = conn.execute(
                "SELECT DISTINCT module, test_name FROM test_executions WHERE timestamp < ?",
                (cutoff,),
            ).fetchall()
            conn.execute("DELETE FROM test_executions WHERE timestamp < ?", (cutoff,))
            for module, name in affected:
                self._refresh_statistics(conn, module, name)

            conn.commit()

            # Vacuum to reclaim space
            conn.execute("VACUUM")
