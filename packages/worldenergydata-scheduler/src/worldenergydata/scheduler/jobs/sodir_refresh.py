"""SODIR (Norwegian Offshore Directorate) data refresh job."""

import logging
from datetime import datetime
from pathlib import Path
from typing import Dict

import pandas as pd

from worldenergydata.common.data_resolver import get_module_data_safe
from worldenergydata.scheduler.jobs.base import (
    AbstractJob,
    JobResult,
    write_refresh_metadata,
)
from worldenergydata.scheduler.output import validate_output_dir
from worldenergydata.sodir.api_client import SodirAPIClient
from worldenergydata.sodir.endpoints import SODIR_ENDPOINTS
from worldenergydata.sodir.errors import SodirAPIError

logger = logging.getLogger(__name__)

# Datasets fetched by the scheduler job — maps endpoint key to output filename
SODIR_DATASETS: Dict[str, str] = {
    "blocks": "sodir_blocks.parquet",
    "wellbores": "sodir_wellbores.parquet",
    "fields": "sodir_fields.parquet",
}

_DEFAULT_OUTPUT_DIR = get_module_data_safe("sodir")
# The service caps one reply at maxRecordCount rows (2000 on layers 1001, 5000
# and 7100 when read on 2026-12-18), so a table needs several pages.
_PAGE_SIZE = 1000
# Stops a reply that always claims more rows; well above the largest layer.
_MAX_PAGES = 200


def _rows_from_response(response: dict) -> list[dict]:
    """Extract tabular rows from current and legacy SODIR responses."""
    if not response:
        return []
    # ArcGIS reports a failed query inside an HTTP 200 reply.
    if "error" in response:
        raise SodirAPIError(f"SODIR query failed: {response['error']}")
    if isinstance(response.get("data"), list):
        return response["data"]
    features = response.get("features")
    if isinstance(features, list):
        return [
            feature.get("attributes", feature)
            for feature in features
            if isinstance(feature, dict)
        ]
    return []


def _fetch_all_rows(client, endpoint: str, max_records: int | None) -> list[dict]:
    """Read every page of one layer, or stop at an explicit ``max_records``.

    Pages are ordered by object ID so that no row is skipped or repeated. The
    service sets ``exceededTransferLimit`` while more rows remain.
    """
    rows: list[dict] = []
    for _ in range(_MAX_PAGES):
        count = _PAGE_SIZE
        if max_records is not None:
            count = min(count, max_records - len(rows))
        response = client.get(
            endpoint,
            params={
                "where": "1=1",
                "outFields": "*",
                "returnGeometry": "false",
                "orderByFields": "OBJECTID ASC",
                "resultOffset": len(rows),
                "resultRecordCount": count,
                "f": "json",
            },
        )
        page = _rows_from_response(response)
        rows.extend(page)
        if max_records is not None and len(rows) >= max_records:
            return rows[:max_records]
        if not (response or {}).get("exceededTransferLimit"):
            return rows
        if not page:
            raise SodirAPIError("SODIR returned an empty page before the last row")
    raise SodirAPIError(f"SODIR did not finish within {_MAX_PAGES} pages")


class SodirRefreshJob(AbstractJob):
    """Refresh SODIR Norwegian Continental Shelf production data.

    Fetches blocks, wellbores, and fields from the SODIR factmaps API
    and writes each complete dataset as a Parquet file.  If one endpoint
    fails the remaining endpoints are still fetched and persisted, and the
    run reports a failure so the old table is not taken for a fresh one.
    """

    name = "sodir_refresh"
    default_output_dir = _DEFAULT_OUTPUT_DIR

    def run(self, config: dict) -> JobResult:
        """Execute SODIR data refresh.

        Args:
            config: Configuration dictionary.  Recognised keys:
                - base_url: SODIR API base URL (default https://factmaps.sodir.no)
                - output_dir: Directory for Parquet output (default data/modules/sodir)
                - max_records: Positive integer row limit per dataset for trials. Without
                  it every row is read.

        Returns:
            JobResult; "success" only when every dataset was written.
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
                error_msg="SODIR live refresh requires an explicit output_dir",
            )

        base_url = config.get("base_url", "https://factmaps.sodir.no")
        validate_output_dir(config["output_dir"])
        if not isinstance(base_url, str) or not base_url.strip() or "\0" in base_url:
            raise ValueError("expected a nonblank base URL")
        output_dir = Path(config["output_dir"])
        total_records = 0
        failures = []
        limit = config.get("max_records")
        if "max_records" in config and (
            not pd.api.types.is_integer(limit) or limit <= 0
        ):
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="failure",
                records_updated=0,
                error_msg="max_records must be positive",
                retryable=False,
            )

        max_records = int(limit) if limit is not None else None
        output_dir.mkdir(parents=True, exist_ok=True)
        client = SodirAPIClient(base_url=base_url)
        for dataset_key, output_file in SODIR_DATASETS.items():
            try:
                endpoint_path = SODIR_ENDPOINTS[dataset_key]["endpoint"]
                rows = _fetch_all_rows(client, endpoint_path, max_records)

                if rows:
                    df = pd.DataFrame(rows)
                    df.to_parquet(
                        output_dir / output_file,
                        engine="pyarrow",
                        index=False,
                        compression="snappy",
                    )
                    total_records += len(rows)
                    logger.info(
                        "SODIR %s: wrote %d records to %s",
                        dataset_key,
                        len(rows),
                        output_file,
                    )
                else:
                    logger.warning("SODIR %s: endpoint returned no data", dataset_key)
                    failures.append(dataset_key)

            except (SodirAPIError, Exception) as exc:
                logger.warning("SODIR %s fetch failed: %s", dataset_key, exc)
                failures.append(dataset_key)

        all_failed = len(failures) == len(SODIR_DATASETS)

        if all_failed:
            error_msg = f"All SODIR endpoints failed: {', '.join(failures)}"
            logger.error(error_msg)
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="failure",
                records_updated=0,
                error_msg=error_msg,
            )

        if failures:
            error_msg = (
                f"Partial SODIR refresh; {len(failures)}/{len(SODIR_DATASETS)} "
                f"endpoints failed: {', '.join(failures)}"
            )
            logger.error(error_msg)
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="failure",
                records_updated=total_records,
                error_msg=error_msg,
            )

        write_refresh_metadata("sodir", output_dir, total_records)
        return JobResult(
            job_name=self.name,
            start_time=start,
            end_time=datetime.now(),
            status="success",
            records_updated=total_records,
            error_msg=None,
            row_limit_applied=max_records is not None,
        )
