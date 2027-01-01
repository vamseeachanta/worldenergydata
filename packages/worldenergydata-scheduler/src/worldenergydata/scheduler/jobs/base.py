"""Base classes for scheduler jobs: JobResult dataclass and AbstractJob interface."""

import json
import logging
import shutil
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from pandas.api.types import is_integer

from worldenergydata.scheduler.output import (
    MANIFEST_STAGING_MARKER,
    MANIFEST_STAGING_PREFIX,
    current_output_files,
    validate_output_dir,
)

logger = logging.getLogger(__name__)

INTERVAL_THRESHOLDS = {
    "daily": timedelta(hours=24),
    "weekly": timedelta(days=7),
    "monthly": timedelta(days=30),
}

INTERVAL_DAYS = {
    "daily": 1,
    "weekly": 7,
    "monthly": 30,
}


@dataclass
class JobResult:
    """Result of a single job execution.

    Attributes:
        retryable: Whether the scheduler retry layer may re-run the job
            after a non-success result. Jobs set this to False for
            deterministic failures (e.g. a stale upstream URL serving
            HTML) that cannot succeed on immediate retry (issue #460).
            True preserves retries for transient or unclassified failures.
            Ignored when status is "success" or "skipped"; both are terminal.
    """

    job_name: str
    start_time: datetime
    end_time: datetime
    status: str  # "success", "failure", "skipped"
    records_updated: int
    error_msg: Optional[str]
    retryable: bool = True
    # None means that this adapter supplied no evidence about trial limits.
    row_limit_applied: Optional[bool] = None
    # Files completed by this run. Incremental updates can be zero even
    # when the converted tables contain many records.
    table_rows: Optional[dict[str, int]] = None


class AbstractJob(ABC):
    """Abstract base class for all data collection jobs."""

    # Readiness contract: placeholders must opt out and remain disabled in
    # shipped scheduler configuration (issue #458, acceptance criteria).
    implemented: bool = True
    name: str
    default_output_dir: Path

    def resolve_output_dir(self, config: dict) -> Path:
        """Return the shared scheduler destination without creating it."""
        from worldenergydata.scheduler.output import resolve_output_dir

        return resolve_output_dir(self.name, config)

    @abstractmethod
    def run(self, config: dict) -> JobResult:
        """Execute the job and return a result.

        Args:
            config: Job-specific configuration dictionary.

        Returns:
            JobResult with execution details.
        """

    def is_due(self, last_run: Optional[datetime], interval: str) -> bool:
        """Determine whether the job should run based on last execution time.

        Args:
            last_run: Timestamp of the last successful run, or None if never run.
            interval: Scheduling interval string ("daily", "weekly", "monthly").

        Returns:
            True if the job is due to run, False otherwise.
        """
        if last_run is None:
            return True

        threshold = INTERVAL_THRESHOLDS.get(interval)
        if threshold is None:
            logger.warning(
                "Unknown interval '%s' for job '%s'; treating as due.",
                interval,
                self.name,
            )
            return True

        elapsed = datetime.now() - last_run
        return elapsed >= threshold


def write_refresh_metadata(
    module_name: str,
    output_dir: Path,
    records_updated: int,
) -> None:
    """Write a ``_metadata.json`` file after a successful refresh.

    This provides a lightweight signal for the CLI ``status`` command and
    any downstream freshness dashboards.

    Args:
        module_name: Logical module identifier (e.g. ``"bsee"``).
        output_dir: Module data directory where ``_metadata.json`` is written.
        records_updated: Total records written during this refresh.
    """
    try:
        files = [
            p
            for p in current_output_files(output_dir)
            if p.name not in {"_metadata.json", "manifest.json"}
        ]
        file_count = len(files)
        total_size = sum(p.stat().st_size for p in files)
        metadata = {
            "module": module_name,
            "last_refresh": datetime.now(tz=timezone.utc).isoformat(),
            "record_count": records_updated,
            "file_count": file_count,
            "total_size_bytes": total_size,
            "source_url": "",
            "format": "parquet",
            "files": [],
        }
        meta_path = output_dir / "_metadata.json"
        meta_path.write_text(json.dumps(metadata, indent=2) + "\n")
        logger.info("Wrote %s", meta_path)
    except Exception as exc:
        logger.warning("Failed to write _metadata.json for %s: %s", module_name, exc)


def write_success_manifest(
    job_name: str,
    output_dir: Path,
    result: JobResult,
    interval: str,
) -> None:
    """Publish a JobResult for its scheduler identifier, output Path and interval.

    Counts are Python or NumPy integers. Updates may be zero. Each
    completed table needs a bare Parquet filename and a positive count.
    """
    validate_output_dir(output_dir)
    if not isinstance(output_dir, Path) or not isinstance(result, JobResult):
        raise ValueError("expected an output Path and JobResult")
    if (
        not isinstance(job_name, str)
        or not job_name.isidentifier()
        or job_name != result.job_name
    ):
        raise ValueError("job_name must match the result")
    if not isinstance(interval, str) or interval not in INTERVAL_DAYS:
        raise ValueError("invalid refresh interval")
    if result.status != "success":
        return

    if not is_integer(result.records_updated) or result.records_updated < 0:
        raise ValueError("expected a nonnegative update count")
    manifest = {
        "job_name": job_name,
        "status": result.status,
        "last_success_ts": result.end_time.astimezone(timezone.utc).isoformat(),
        "refresh_interval_days": INTERVAL_DAYS.get(interval, 7),
        "records_updated": int(result.records_updated),
        "start_time": result.start_time.astimezone(timezone.utc).isoformat(),
        "end_time": result.end_time.astimezone(timezone.utc).isoformat(),
        "error_msg": result.error_msg,
    }
    if result.row_limit_applied is not None:
        if type(result.row_limit_applied) is not bool:
            raise ValueError("expected a boolean trial flag")
        manifest["row_limit_applied"] = result.row_limit_applied
    if result.table_rows is not None:
        if not isinstance(result.table_rows, dict):
            raise ValueError("expected completed table counts")
        counts = {}
        for name, count in result.table_rows.items():
            if (
                not isinstance(name, str)
                or not name.removesuffix(".parquet").isidentifier()
                or not name.endswith(".parquet")
                or not is_integer(count)
                or count <= 0
            ):
                raise ValueError("expected a Parquet filename and positive row count")
            counts[name] = int(count)
        manifest["table_rows"] = counts
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"
    # Stage on the destination volume so a short write cannot truncate the
    # previous health record. Let the scheduler record any publication error.
    work = Path(tempfile.mkdtemp(dir=output_dir, prefix=MANIFEST_STAGING_PREFIX))
    try:
        (work / MANIFEST_STAGING_MARKER).touch()
        staged = work / "manifest.json"
        staged.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        staged.replace(manifest_path)
    finally:
        _remove_staging(work, manifest_path)
    logger.info("Wrote %s", manifest_path)


def _remove_staging(work: Path, manifest_path: Path) -> None:
    """Remove the staging folder; a leftover never changes the run result.

    Once the manifest is replaced, live health already reports the new run,
    so a cleanup error here is logged rather than raised (#271). Errors
    before the replacement still propagate from the caller's ``try``.
    """
    try:
        shutil.rmtree(work)
    except OSError as exc:
        logger.warning(
            "Could not remove manifest staging folder %s beside %s: %s",
            work.name,
            manifest_path,
            exc,
        )
