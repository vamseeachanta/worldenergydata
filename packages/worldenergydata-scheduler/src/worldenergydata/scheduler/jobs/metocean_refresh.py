"""Metocean data refresh job using Open-Meteo marine forecasts."""

from __future__ import annotations

import logging
import math
import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from pandas.api.types import is_float, is_integer

from worldenergydata.common.data_resolver import get_module_data_safe
from worldenergydata.common.validation import RequiredRule, validate_coordinates
from worldenergydata.metocean.clients.open_meteo_client import OpenMeteoClient
from worldenergydata.scheduler.jobs.base import (
    AbstractJob,
    JobResult,
    write_refresh_metadata,
)
from worldenergydata.scheduler.output import validate_output_dir
from worldenergydata.scheduler.parquet_output import write_parquet

logger = logging.getLogger(__name__)

_DEFAULT_OUTPUT_DIR = get_module_data_safe("metocean")


class MetoceanRefreshJob(AbstractJob):
    """Refresh bounded Open-Meteo marine forecasts for configured locations."""

    name = "metocean_refresh"
    default_output_dir = _DEFAULT_OUTPUT_DIR

    def run(self, config: dict) -> JobResult:
        """Fetch forecasts or retain an archive below scheduler health metadata.

        Accept a dictionary of forecast locations (nonblank names, finite
        numeric lat/lon in degrees), positive integer days and an optional
        output path. Archive mode takes an archive dict and a root path.
        With output_dir, archive provenance resides in its archive subdirectory.
        Standalone archive calls without output_dir retain the data_root layout.
        """
        if not isinstance(config, dict):
            raise ValueError("expected a scheduler job configuration")
        start = datetime.now()
        if "archive" in config:
            from worldenergydata.metocean.update import update_archive

            if not isinstance(config["archive"], dict):
                raise ValueError("expected an archive configuration")
            if "output_dir" not in config:
                validate_output_dir(config.get("data_root"))
            archive_dir = (
                self.resolve_output_dir(config) / "archive"
                if "output_dir" in config
                else Path(config["data_root"])
            )
            report = update_archive(config["archive"], archive_dir)
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="failure" if report["failures"] else "success",
                records_updated=report.get("records_updated", 0),
                error_msg="Archive resources failed" if report["failures"] else None,
            )
        output = config.get("output_dir", self.default_output_dir)
        validate_output_dir(output)
        output_dir = Path(output)
        locations = config.get("locations", [])
        forecast_days = config.get("forecast_days", 1)
        if not isinstance(locations, list):
            raise ValueError("expected a list of forecast locations")
        if not is_integer(forecast_days) or forecast_days <= 0:
            raise ValueError("forecast_days must be a positive integer")

        if not locations:
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="skipped",
                records_updated=0,
                error_msg="No metocean locations configured",
            )

        outputs = {}
        required = RequiredRule("name")
        for location in locations:
            if not isinstance(location, dict):
                raise ValueError("expected a forecast location")
            name = location.get("name", "location")
            if (
                not isinstance(name, str)
                or not required.validate(name).is_valid
                or "\0" in name
                or not re.search(r"[A-Za-z0-9]", name)
            ):
                raise ValueError("expected a forecast location name")
            coords = location.get("lat"), location.get("lon")
            if (
                not all(
                    (is_float(x) or is_integer(x)) and math.isfinite(x) for x in coords
                )
                or not validate_coordinates(*coords)[0]
            ):
                raise ValueError("expected valid forecast coordinates")
            filename = f"open_meteo_{_safe_slug(name)}.parquet"
            if filename in outputs:
                return JobResult(
                    self.name,
                    start,
                    datetime.now(),
                    "failure",
                    0,
                    f"Duplicate forecast output: {filename}",
                    retryable=False,
                )
            outputs[filename] = location

        client = OpenMeteoClient()
        completed = {}
        failures: list[str] = []
        for filename, location in outputs.items():
            name = location.get("name", "location")
            try:
                rows = self._fetch_location(client, location, int(forecast_days))
                if not rows:
                    failures.append(name)
                    continue
                df = pd.DataFrame(rows)
                write_parquet(df, output_dir, filename)
                completed[filename] = len(rows)
            except Exception as exc:
                logger.warning("Metocean %s fetch failed: %s", name, exc)
                failures.append(name)

        if not completed:
            error_msg = f"All metocean locations failed: {', '.join(failures)}"
            return JobResult(
                job_name=self.name,
                start_time=start,
                end_time=datetime.now(),
                status="failure",
                records_updated=0,
                error_msg=error_msg,
            )

        total_records = sum(completed.values())
        write_refresh_metadata("metocean", output_dir, total_records)
        error_msg = None
        if failures:
            error_msg = f"Partial metocean refresh failures: {', '.join(failures)}"

        return JobResult(
            job_name=self.name,
            start_time=start,
            end_time=datetime.now(),
            status="success",
            records_updated=total_records,
            table_rows=completed,
            error_msg=error_msg,
        )

    def _fetch_location(
        self,
        client: OpenMeteoClient,
        location: dict[str, Any],
        forecast_days: int,
    ) -> list[dict[str, Any]]:
        latitude = float(location["lat"])
        longitude = float(location["lon"])
        location_name = str(location.get("name") or f"{latitude}_{longitude}")
        result = client.fetch_forecast(
            latitude=latitude,
            longitude=longitude,
            forecast_days=forecast_days,
        )
        if result.had_errors or not result.data:
            return []

        rows: list[dict[str, Any]] = []
        for forecast in result.data:
            row = asdict(forecast)
            row["forecast_time"] = row["forecast_time"].isoformat()
            row["location_name"] = location_name
            row["source"] = result.source.value
            row["fetch_time"] = result.fetch_time.isoformat()
            rows.append(row)
        return rows


def _safe_slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", value.strip().lower()).strip("_")
    return slug or "location"
