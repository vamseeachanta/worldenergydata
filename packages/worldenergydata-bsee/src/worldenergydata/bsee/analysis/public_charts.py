"""Read normalized public BSEE tables and issue checked chart pairs."""

import csv
import hashlib
import io
import json
from datetime import date, datetime, timezone
from pathlib import Path

from worldenergydata.hse.public_refresh import _public_origin
from worldenergydata.reporting.chart_bundle import (
    ChartBundle,
    ChartSeries,
    ChartSource,
    validate_chart_bundle,
    write_chart_bundle,
)


def read_tables(folder: Path, *names: str):
    """Verify the bytes being parsed against a refresh-style manifest."""
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    kind = manifest["source_kind"]
    if kind not in ("synthetic", "public"):
        raise ValueError("Invalid source kind")
    entries = manifest["files"]
    tables = {}
    for name in names:
        matches = [entry for entry in entries if entry["file"] == name]
        if len(matches) != 1:
            raise ValueError(f"Expected one manifest entry for {name}")
        entry = matches[0]
        stamp = datetime.fromisoformat(entry["downloaded_at"].replace("Z", "+00:00"))
        if (
            stamp.utcoffset() != timezone.utc.utcoffset(None)
            or stamp > datetime.now(timezone.utc)
            or entry["http_status"] != 200
            or (kind == "public" and not _public_origin(entry["url"]))
        ):
            raise ValueError(f"Invalid provenance for {name}")
        data = (folder / name).read_bytes()
        if (
            len(data) != entry["size_bytes"]
            or hashlib.sha256(data).hexdigest() != entry["sha256"]
        ):
            raise ValueError(f"Input integrity failure for {name}")
        stream = io.StringIO(data.decode("utf-8-sig"), newline="")
        reader = csv.DictReader(stream, strict=True)
        try:
            rows = list(reader)
        except csv.Error as exc:
            raise ValueError(f"Empty or malformed table {name}") from exc
        if (
            not rows
            or len(reader.fieldnames) != len(set(reader.fieldnames))
            or any(None in row or None in row.values() for row in rows)
        ):
            raise ValueError(f"Empty or malformed table {name}")
        date_field = {
            "completions.csv": "completion_date",
            "incs.csv": "incident_date",
            "penalties.csv": "incident_date",
        }.get(name)
        if date_field and any(
            date.fromisoformat(row[date_field]) > stamp.date() for row in rows
        ):
            raise ValueError(f"{date_field} after retrieval of {name}")
        tables[name] = (entry, rows)
    return kind, tables


def chart(entry, kind, name, headline, unit, axis, labels, series):
    """The source date denotes the retrieval vintage, not a publication date."""
    stamp = entry["downloaded_at"]
    return ChartBundle(
        chart_id=name,
        headline=headline,
        quantity=headline,
        unit=unit,
        x_variable=axis,
        x_values=tuple(labels),
        series=tuple(
            ChartSeries(label, tuple(values)) for label, values in series.items()
        ),
        source=ChartSource(
            f"BSEE {kind} snapshot ({entry['file']})", entry["url"], stamp[:10]
        ),
        retrieved_at=stamp,
        input_sha256=entry["sha256"],
        limits=(),
        csv_name=f"{name}.csv",
        missing_values="null",
    )


def publish(output: Path, charts: list[ChartBundle], receipt: dict):
    """A passing QA receipt is written last, after checking every pair."""
    if output.exists() and any(output.iterdir()):
        raise FileExistsError("Use a fresh chart output directory")
    if not charts:
        raise ValueError("No eligible observations")
    files = {}
    for bundle in charts:
        pair = write_chart_bundle(bundle, output / f"{bundle.chart_id}.json")
        validate_chart_bundle(pair[0])
        for path in pair:
            files[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    (output / "manifest.json").write_text(
        json.dumps(files, indent=2) + "\n", encoding="utf-8"
    )
    (output / "qa.json").write_text(
        json.dumps({**receipt, "status": "pass"}, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
