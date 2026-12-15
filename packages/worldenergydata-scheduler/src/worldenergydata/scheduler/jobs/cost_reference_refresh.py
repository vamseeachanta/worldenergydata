"""Monthly cost refresh using the checkout that owns the scheduler config."""

from datetime import datetime
from pathlib import Path

from worldenergydata.scheduler.jobs.base import AbstractJob, JobResult


class CostReferenceRefreshJob(AbstractJob):
    name = "cost_reference_refresh"

    def run(self, config: dict) -> JobResult:
        start = datetime.now()
        try:
            from worldenergydata.cost.monthly_refresh import CURATED, run_refresh

            root = Path(config.get("_scheduler_repo_root", Path.cwd()))
            if self.resolve_output_dir(config) != root / CURATED.parent:
                raise ValueError(
                    "cost refresh requires this checkout's data/modules/cost"
                )
            rows = run_refresh(root)
            return JobResult(self.name, start, datetime.now(), "success", rows, None)
        except Exception as error:
            return JobResult(
                self.name,
                start,
                datetime.now(),
                "failure",
                0,
                f"Cost reference refresh failed: {error}",
                retryable=isinstance(error, OSError),
            )
