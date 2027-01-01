"""EIA (US Energy Information Administration) data refresh job.

Wires the scheduler adapter to EIAIngestionSync for incremental JSONL
ingestion, then produces Parquet snapshots of each feed output.
"""

import json
import logging
import os
from datetime import datetime
from pathlib import Path

import pandas as pd

from worldenergydata.common.data_resolver import get_module_data_safe
from worldenergydata.eia.bulk import EIABulkClient
from worldenergydata.eia.client import EIAKeyError
from worldenergydata.eia.ingestion import _FEED_FILENAMES, EIAIngestionSync
from worldenergydata.scheduler.jobs.base import (
    AbstractJob,
    JobResult,
    write_refresh_metadata,
)
from worldenergydata.scheduler.output import completed_snapshot, validate_output_dir
from worldenergydata.scheduler.parquet_output import write_parquet

logger = logging.getLogger(__name__)

_DEFAULT_OUTPUT_DIR = get_module_data_safe("eia")


class EiaUsRefreshJob(AbstractJob):
    """Refresh US EIA energy production and consumption data.

    Uses EIAIngestionSync to fetch incremental JSONL data, then converts
    each JSONL output to a Parquet snapshot via the shared write_parquet
    utility.
    """

    name = "eia_us_refresh"
    default_output_dir = _DEFAULT_OUTPUT_DIR

    def run(self, config: dict) -> JobResult:
        """Execute EIA US data refresh.

        Args:
            config: Job dictionary with an optional nonblank output path (str or Path).
                - "api_key": EIA API key (falls back to EIA_API_KEY env var)
                - "bulk_without_key": When true and no key is set, read the same
                  weekly feeds from EIA's open bulk files instead of skipping
                - "output_dir": Output directory path (defaults to "data/modules/eia")

        Returns:
            JobResult indicating success, failure, or a missing-credential skip.
        """
        if not isinstance(config, dict):
            raise ValueError("expected a scheduler job configuration")
        if "output_dir" in config:
            validate_output_dir(config["output_dir"])
        if (
            "bulk_without_key" in config
            and type(config["bulk_without_key"]) is not bool
        ):
            raise ValueError("bulk_without_key must be a boolean")
        key = config.get("api_key")
        if key is not None and (not isinstance(key, str) or "\0" in key):
            raise ValueError("expected an API key string")
        start = datetime.now()
        try:
            api_key = (key or "").strip() or (
                os.environ.get("EIA_API_KEY") or ""
            ).strip()
            use_bulk = not api_key and config.get("bulk_without_key") is True
            if not api_key and not use_bulk:
                logger.warning("EIA_API_KEY not set; skipping eia_us_refresh")
                return JobResult(
                    job_name=self.name,
                    start_time=start,
                    end_time=datetime.now(),
                    status="skipped",
                    records_updated=0,
                    error_msg="credential_absent",
                    retryable=False,
                )
            output_dir = Path(config.get("output_dir", self.default_output_dir))

            # The sync appends to JSONL and advances its period cursor. Check
            # the committed prefix before either operation. Extra rows from
            # an interrupted conversion may still need to be published.
            receipt = output_dir / "manifest.json"
            if receipt.is_file():
                counts = json.loads(receipt.read_bytes()).get("table_rows", {})
                if counts:
                    snapshot = completed_snapshot(output_dir)
                    if snapshot is None:
                        raise ValueError("Missing previous EIA snapshot")
                    for filename in _FEED_FILENAMES.values():
                        name = Path(filename).with_suffix(".parquet").name
                        if name not in counts:
                            continue
                        with (
                            (snapshot / filename).open("rb") as saved,
                            (output_dir / filename).open("rb") as live,
                        ):
                            while block := saved.read(1024 * 1024):
                                if live.read(len(block)) != block:
                                    raise ValueError(
                                        f"EIA history changed in {filename}"
                                    )

            if use_bulk:
                logger.info("EIA_API_KEY not set; reading the EIA bulk files")
                sync = EIAIngestionSync(output_dir=output_dir, client=EIABulkClient())
            else:
                sync = EIAIngestionSync(api_key=api_key, output_dir=output_dir)
            results = sync.run_all()

            total_records = sum(r.get("records_written", 0) for r in results)

            # Convert JSONL files to Parquet snapshots
            completed = self._write_parquet_snapshots(sync.output_dir)

            logger.info(
                "EIA US data refresh completed: %d records across %d feeds.",
                total_records,
                len(results),
            )
            write_refresh_metadata("eia", output_dir, total_records)
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="success",
                table_rows=completed,
                records_updated=total_records,
                error_msg=None,
            )
        except Exception as exc:
            logger.error("EIA US refresh failed: %s", exc)
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="failure",
                records_updated=0,
                error_msg=str(exc),
                # EIAFeedClient.__init__ defines the missing-credential contract.
                retryable=not isinstance(exc, EIAKeyError),
            )

    def _write_parquet_snapshots(self, output_dir: Path) -> dict[str, int]:
        """Convert the weekly feeds in a local Path. Fail the run on write errors."""
        validate_output_dir(output_dir)
        if not isinstance(output_dir, Path):
            raise ValueError("expected an output Path")
        completed = {}
        for filename in _FEED_FILENAMES.values():
            path = output_dir / filename
            if not path.is_file() or not path.stat().st_size:
                continue
            df = pd.read_json(path, lines=True)
            if len(df):
                name = path.with_suffix(".parquet").name
                write_parquet(df, output_dir, name)
                completed[name] = len(df)
        return completed
