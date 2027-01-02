"""Main DataScheduler: job registration, loop, start/stop, status, manual trigger."""

import logging
import time
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import Dict, Optional

from worldenergydata.common.paths import is_link
from worldenergydata.scheduler.alerting import AlertSender
from worldenergydata.scheduler.config import (
    SchedulerConfig,
    describe_schedule,
    load_config,
    validate_config,
)
from worldenergydata.scheduler.jobs.base import (
    AbstractJob,
    JobResult,
    write_success_manifest,
)
from worldenergydata.scheduler.monitor import JobLogger, RetryManager, StatusReporter
from worldenergydata.scheduler.output import snapshot_outputs
from worldenergydata.scheduler.status_enricher import enrich_status

logger = logging.getLogger(__name__)


class DataScheduler:
    """Persistent data collection scheduler using the `schedule` library.

    Responsibilities:
    - Register job adapters.
    - Start/stop a blocking run loop.
    - Provide per-job status (last_run, next_run, last_result).
    - Allow manual one-off job triggers.
    """

    def __init__(self, config_path: str) -> None:
        self._config: SchedulerConfig = load_config(config_path)
        validate_config(self._config)
        config_dir = Path(config_path).resolve().parent
        self._repo_root = (
            config_dir.parent.parent
            if config_dir.name == "scheduler" and config_dir.parent.name == "config"
            else config_dir
        )
        self._jobs: Dict[str, AbstractJob] = {}
        self._job_state: Dict[str, dict] = {}
        self._running: bool = False

        mon = self._config.monitoring
        self._job_logger = JobLogger(
            log_dir=mon.get("log_dir", "logs/scheduler/"),
            retention_days=mon.get("log_retention_days", 30),
        )
        self._retry_manager = RetryManager(
            max_retries=max(mon.get("retry_max", 3), 1),
            backoff_seconds=mon.get("retry_backoff_seconds", 60),
        )
        self._status_reporter = StatusReporter(
            status_file=mon.get("status_file", "logs/scheduler/status.json"),
            webhook_url=mon.get("webhook_url"),
        )
        self._alert_sender = AlertSender(
            smtp_host=mon.get("smtp_host"),
            smtp_user=mon.get("smtp_user"),
            smtp_pass=mon.get("smtp_pass"),
            smtp_port=mon.get("smtp_port", 587),
            recipients=mon.get("alert_recipients", []),
        )

    def register_job(self, job: AbstractJob) -> None:
        """Register a job adapter.

        Args:
            job: An AbstractJob subclass instance.

        Raises:
            ValueError: If a job with the same name is already registered.
        """
        if job.name in self._jobs:
            raise ValueError(
                f"Job '{job.name}' is already registered. Use a unique name per job."
            )
        self._jobs[job.name] = job
        self._job_state[job.name] = {
            "last_run": None,
            "last_result": None,
            "next_run": self._compute_next_run(job.name),
        }
        logger.info("Registered job: %s", job.name)

    def _compute_next_run(self, job_name: str) -> Optional[str]:
        """Estimate next run time based on job config interval."""
        job_cfg = self._config.get_job_config(job_name)
        if job_cfg is None:
            return None
        return f"next {describe_schedule(job_cfg)}"

    def _is_job_enabled(self, job_name: str) -> bool:
        """Return True if the job is enabled in config."""
        job_cfg = self._config.get_job_config(job_name)
        if job_cfg is None:
            return True
        return job_cfg.get("enabled", True)

    def run_once(self, job_name: str) -> JobResult:
        """Manually trigger a single job execution.

        Args:
            job_name: A string naming a registered job.

        Returns:
            JobResult from the execution.

        Raises:
            ValueError: If the job is not registered.
        """
        if not isinstance(job_name, str) or job_name not in self._jobs:
            raise ValueError(
                f"Job '{job_name}' is not registered. "
                f"Available jobs: {list(self._jobs.keys())}"
            )

        job = self._jobs[job_name]

        if not self._is_job_enabled(job_name):
            logger.info("Job '%s' is disabled; skipping.", job_name)
            now = datetime.now()
            skipped = JobResult(
                job_name=job_name,
                start_time=now,
                end_time=now,
                status="skipped",
                records_updated=0,
                error_msg=None,
            )
            self._record_result(job_name, skipped)
            return skipped

        job_cfg = dict(self._config.get_job_config(job_name) or {})
        job_cfg["_scheduler_repo_root"] = str(self._repo_root)
        output_dir = job.resolve_output_dir(job_cfg)
        job_cfg["output_dir"] = str(output_dir)

        def _run() -> JobResult:
            # Reject roots the snapshot cannot use before an adapter can
            # replace payloads or advance freshness, including on retries.
            if is_link(output_dir) or is_link(output_dir / "runs"):
                now = datetime.now()
                return JobResult(
                    job_name,
                    now,
                    now,
                    "failure",
                    0,
                    "Output and runs directories must not be symlinks or junctions",
                    retryable=False,
                )
            return job.run(config=job_cfg)

        result = self._retry_manager.run_with_retry(_run)
        if result.status == "success":
            try:
                snapshot = snapshot_outputs(output_dir)
                interval = job_cfg.get("interval", "weekly")
                # Advance live health only after the retained run is complete.
                write_success_manifest(job.name, snapshot, result, interval)
                write_success_manifest(job.name, output_dir, result, interval)
            except (OSError, ValueError) as exc:
                result.status = "failure"
                result.error_msg = f"Output snapshot failed: {exc}"
                result.retryable = False
        self._record_result(job_name, result)
        self._job_logger.log_result(result)
        # Trigger alerting and enriched status write
        self._status_reporter.check_and_alert([result], self._alert_sender)
        logger.info(
            "Job '%s' finished with status=%s records=%d",
            job_name,
            result.status,
            result.records_updated,
        )
        return result

    def _record_result(self, job_name: str, result: JobResult) -> None:
        """Update in-memory state with job result."""
        self._job_state[job_name]["last_run"] = result.start_time.isoformat()
        self._job_state[job_name]["last_result"] = result.status

    def status(self) -> dict:
        """Return per-job status summary enriched with staleness details.

        Returns:
            Dict with 'jobs', 'staleness', and 'alerts' keys.
        """
        jobs_status = {}
        for name, state in self._job_state.items():
            jobs_status[name] = {
                "last_run": state["last_run"],
                "last_result": state["last_result"],
                "next_run": state["next_run"],
            }
        base = {"jobs": jobs_status}
        return enrich_status(base)

    @cached_property
    def _schedule(self):
        """Only the persistent loop needs the schedule runtime."""
        import schedule

        return schedule.Scheduler()

    def _run_on_day(self, name: str, day: int) -> None:
        if datetime.now().day == day:
            self.run_once(name)

    def _schedule_jobs(self) -> None:
        """Register enabled jobs with the schedule library."""
        enabled_jobs = {j["name"] for j in self._config.get_enabled_jobs()}

        for job_name, job in self._jobs.items():
            if job_name not in enabled_jobs:
                logger.info("Job '%s' is disabled; not scheduling.", job_name)
                continue

            job_cfg = self._config.get_job_config(job_name) or {}
            interval = job_cfg.get("interval", "daily")
            run_time = job_cfg.get("time", "00:00")

            if interval == "daily":
                self._schedule.every().day.at(run_time).do(self.run_once, job_name)
            elif interval == "weekly":
                # schedule.at() requires a specific weekday or a day interval.
                self._schedule.every(7).days.at(run_time).do(self.run_once, job_name)
            elif interval == "monthly" and "day" in job_cfg:
                # A 30-day timer drifts across calendar release dates.
                self._schedule.every().day.at(run_time).do(
                    self._run_on_day, job_name, job_cfg["day"]
                )
            elif interval == "monthly":
                self._schedule.every(30).days.at(run_time).do(self.run_once, job_name)
            else:
                logger.warning(
                    "Unknown interval '%s' for job '%s'; defaulting to daily.",
                    interval,
                    job_name,
                )
                self._schedule.every().day.at(run_time).do(self.run_once, job_name)

            logger.info(
                "Scheduled job '%s' with interval='%s' at '%s'.",
                job_name,
                interval,
                run_time,
            )

    def start(self, tick_interval: float = 1.0) -> None:
        """Start the blocking scheduler loop.

        Registers all jobs with the schedule library and then runs
        schedule.run_pending() every tick_interval seconds until stop() is
        called.

        Args:
            tick_interval: Seconds between schedule ticks (default 1.0).
        """
        logger.info("DataScheduler starting.")
        self._schedule_jobs()
        self._running = True
        try:
            while self._running:
                self._schedule.run_pending()
                time.sleep(tick_interval)
        finally:
            self._running = False
            logger.info("DataScheduler stopped.")

    def stop(self) -> None:
        """Signal the scheduler loop to stop after the current tick."""
        logger.info("DataScheduler stop requested.")
        self._running = False
