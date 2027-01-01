"""Local-only C-NLOER cache (#819). https://www.cnloer.ca/information/statistics/"""

from contextlib import closing
from datetime import datetime, timezone
from http import client
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from worldenergydata.canada.production import cnloer_loader as cnloer
from worldenergydata.common.artifact_snapshot import ArtifactSnapshot, publish_artifacts
from worldenergydata.common.input_snapshot import freeze_inputs
from worldenergydata.common.paths import is_link
from worldenergydata.scheduler.jobs.base import AbstractJob, JobResult
from worldenergydata.scheduler.output import validate_output_dir
from worldenergydata.scheduler.parquet_output import write_parquet

_HOST = "www.cnloer.ca"
_MAX_BYTES = 8 * 1024**2  # Local memory budget per field report.


class CanadaOffshoreRefreshJob(AbstractJob):
    name = "canada_offshore_refresh"
    default_output_dir = Path("data/modules/canada_offshore")

    def run(self, config: dict) -> JobResult:
        """Refresh one year in a dedicated local cache, rolling back failed replacements.

        Accept a dict with a nonblank output_dir (str or Path) and an optional
        Python or NumPy integer year from 1000 through 9999 (default UTC year).
        The directory, ignore file and annual cache files cannot be symlinks
        or junctions.
        """
        start = datetime.now()
        step = "cache configuration"
        try:
            if not isinstance(config, dict):
                raise TypeError("expected scheduler configuration")
            year = config.get("year", datetime.now(timezone.utc).year)
            if not pd.api.types.is_integer(year) or not 1000 <= int(year) <= 9999:
                raise ValueError("expected a four-digit year")
            year = int(year)
            validate_output_dir(config.get("output_dir"))
            output = Path(config["output_dir"])
            ignore = output / ".gitignore"
            if is_link(output) or is_link(ignore):
                raise ValueError("linked cache or ignore file")
            output.mkdir(parents=True, exist_ok=True)
            if not any(output.iterdir()):
                with ignore.open("x") as guard:
                    guard.write("*\n")
            if ignore.read_text(encoding="ascii") != "*\n":
                raise ValueError("unsafe cache ignore rules")

            reports = {
                f"{year}{code}pro.pdf": field
                for code, field in cnloer.FIELD_CODES.items()
            }
            table_name = f"{year}.parquet"
            targets = {name: output / name for name in (*reports, table_name)}
            if any(is_link(path) for path in targets.values()):
                raise ValueError("linked cache file")

            frames = []
            with TemporaryDirectory(dir=output) as work:
                stage = Path(work)
                for name, field in reports.items():
                    pdf = stage / name
                    path = f"/wp-content/uploads/{pdf.name}"
                    step = f"download {pdf.name}"
                    with closing(client.HTTPSConnection(_HOST, timeout=30)) as conn:
                        conn.request("GET", path)
                        with closing(conn.getresponse()) as response:
                            if response.status != 200:
                                raise ValueError("unexpected HTTP status")
                            size = response.length
                            data = response.read(_MAX_BYTES + 1)
                    if size is not None and len(data) != size:
                        raise ValueError("incomplete report")
                    if len(data) > _MAX_BYTES or not data.startswith(b"%PDF-"):
                        raise ValueError("invalid PDF response")
                    pdf.write_bytes(data)
                    step = f"parse {pdf.name}"
                    frame = cnloer.CnloerProductionLoader(
                        field_name=field, path=pdf, report_year=year
                    ).load()
                    frame["source_url"] = f"https://{_HOST}{path}"
                    frame["retrieved_at"] = datetime.now(timezone.utc)
                    frames.append(frame)

                step = "save annual cache"
                table = pd.concat(frames, ignore_index=True)
                write_parquet(table, stage, table_name)
                # The staged files are already in their final format.
                with freeze_inputs({name: stage / name for name in targets}) as files:
                    snapshot = ArtifactSnapshot(
                        inputs=files,
                        bytes=files.bytes,
                        sha256=files.sha256,
                        size=files.size,
                    )
            publish_artifacts(snapshot, targets)
            return JobResult(
                self.name, start, datetime.now(), "success", len(table), None
            )
        except Exception as exc:
            error = f"C-NLOER {step} failed ({type(exc).__name__})"
            retry = isinstance(exc, OSError)
            return JobResult(
                self.name, start, datetime.now(), "failure", 0, error, retry
            )
