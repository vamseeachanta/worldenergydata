# ABOUTME: Monthly refresh of the four BOEM raw lease archives behind lease_history (#1927).
# ABOUTME: Validate-before-write fetch into a timestamped run folder with a manifest.

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from worldenergydata.scheduler.jobs.base import AbstractJob, JobResult


class BoemLeaseRefreshJob(AbstractJob):
    """Fetch the BOEM lease-owner, serial-register, LAB and DeepQual archives."""

    name = "boem_lease_refresh"

    def _runner(self) -> Callable[..., dict]:
        """Build the fetcher lazily; tests replace this hook without network IO."""
        from worldenergydata.bsee.boem_lease_fetch import fetch_boem_lease_archives

        return fetch_boem_lease_archives

    def run(self, config: dict) -> JobResult:
        start = datetime.now()
        if not config.get("output_dir"):
            return JobResult(
                self.name,
                start,
                datetime.now(),
                "skipped",
                0,
                "BOEM lease refresh requires an explicit output_dir",
            )
        try:
            manifest = self._runner()(Path(config["output_dir"]))
            rows = sum(
                member["data_rows"]
                for archive in manifest["archives"].values()
                for member in archive["members"].values()
            )
            return JobResult(self.name, start, datetime.now(), "success", rows, None)
        except PermissionError as exc:
            return JobResult(
                self.name,
                start,
                datetime.now(),
                "failure",
                0,
                f"BOEM lease refresh refused: {exc}",
                retryable=False,
            )
        except Exception as exc:
            return JobResult(
                self.name,
                start,
                datetime.now(),
                "failure",
                0,
                f"BOEM lease refresh failed: {exc}",
            )
