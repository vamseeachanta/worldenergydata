"""UK Continental Shelf (UKCS) data refresh job."""

import logging
from datetime import datetime
from pathlib import Path

from pandas.api.types import is_integer

from worldenergydata.common.data_resolver import get_module_data_safe
from worldenergydata.scheduler.jobs.base import (
    AbstractJob,
    JobResult,
    write_refresh_metadata,
)
from worldenergydata.scheduler.output import validate_output_dir
from worldenergydata.scheduler.parquet_output import write_parquet
from worldenergydata.ukcs.production.field_production import UKCSFieldProductionLoader
from worldenergydata.ukcs.production.nsta_client import NSTAClient

logger = logging.getLogger(__name__)

_DEFAULT_OUTPUT_DIR = get_module_data_safe("ukcs")
_DEFAULT_DATASET = "monthly"


class UkcsRefreshJob(AbstractJob):
    """Refresh one NSTA UKCS production dataset into raw and normalized snapshots."""

    name = "ukcs_refresh"
    default_output_dir = _DEFAULT_OUTPUT_DIR

    def run(self, config: dict) -> JobResult:
        """Download one NSTA year from a job dictionary.

        Accept a nonblank output path, a dataset identifier, positive
        Python/NumPy integer year and optional trial limit, a boolean
        force_refresh flag and optional HTTP(S) URL templates.
        """
        if not isinstance(config, dict):
            raise ValueError("expected a scheduler job configuration")
        start = datetime.now()
        if "output_dir" not in config:
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="skipped",
                records_updated=0,
                error_msg="UKCS live refresh requires an explicit output_dir",
            )

        try:
            validate_output_dir(config["output_dir"])
            output_dir = Path(config["output_dir"])
            year = config.get("year", start.year)
            dataset = config.get("dataset", _DEFAULT_DATASET)
            max_records = config.get("max_records")
            force_refresh = config.get("force_refresh", False)
            if not is_integer(year) or year <= 0:
                raise ValueError("year must be a positive integer")
            if "max_records" in config and (
                not is_integer(max_records) or max_records <= 0
            ):
                raise ValueError("max_records must be a positive integer")
            if not isinstance(dataset, str) or not dataset.isidentifier():
                raise ValueError("expected an NSTA dataset identifier")
            if type(force_refresh) is not bool:
                raise ValueError("force_refresh must be a boolean")
            for key in ("base_url", "download_url"):
                if key in config:
                    url = config[key]
                    if (
                        not isinstance(url, str)
                        or not url.startswith(("https://", "http://"))
                        or not url.split("://", 1)[1].split("/")[0]
                        or any(c.isspace() or c == "\0" for c in url)
                    ):
                        raise ValueError("expected an HTTP(S) URL template")
        except ValueError as exc:
            return JobResult(
                self.name,
                start,
                datetime.now(),
                "failure",
                0,
                str(exc),
                retryable=False,
            )

        try:
            # Old caches have no coverage evidence. Always fetch an unrestricted
            # year afresh and keep trial downloads out of the ordinary cache.
            cache = output_dir / "raw"
            if max_records is not None:
                cache = cache / "trials"
            client_kwargs = {"cache_dir": str(cache)}
            download_url = config.get("download_url") or config.get("base_url")
            if download_url:
                client_kwargs["base_url"] = str(download_url)
            client = NSTAClient(**client_kwargs)
            raw_df = client.download(
                year=year,
                dataset=dataset,
                force_refresh=max_records is None or force_refresh,
                max_records=max_records,
            )
            if max_records is not None:
                raw_df = raw_df.head(max_records)
            normalized = UKCSFieldProductionLoader().load(raw_df)
            if normalized.empty:
                raise ValueError(f"No UKCS production rows for {year}")
            if not normalized["year"].eq(year).all():
                raise ValueError(f"UKCS response contains years other than {year}")
            raw_records = len(raw_df)
            raw_dir = output_dir / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            raw_df.to_parquet(
                raw_dir / f"nsta_production_{year}_{dataset}.parquet",
                engine="pyarrow",
                index=False,
                compression="snappy",
            )

            name = f"ukcs_production_{year}_{dataset}.parquet"
            if max_records is None:
                # This evidence travels with the table across year boundaries.
                normalized.attrs["unrestricted_table"] = {name: len(normalized)}
            write_parquet(normalized, output_dir, name)
            write_refresh_metadata("ukcs", output_dir, raw_records)
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="success",
                row_limit_applied=max_records is not None,
                table_rows={name: len(normalized)},
                records_updated=raw_records,
                error_msg=None,
            )
        except Exception as exc:
            logger.warning("UKCS refresh failed: %s", exc)
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="failure",
                records_updated=0,
                error_msg=str(exc),
            )
