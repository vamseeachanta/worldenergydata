#!/usr/bin/env python3
"""Write the bundled snapshot for the ``eia_weekly_series`` MCP tool.

Reads EIA bulk files already downloaded to ``--raw-dir`` (``PET.zip``,
``NG.zip`` and ``manifest.txt`` from https://www.eia.gov/opendata/bulk/), keeps
the documented weekly series of ``worldenergydata.eia.weekly_mcp.SERIES`` and
writes, offline and deterministic:

* ``eia_petroleum_weekly.csv`` and ``eia_gas_storage_weekly.csv``:
  ``series,week_ending,value`` rows, sorted; blank value for a withheld one.
* ``eia_weekly_series.json``: sidecar with SHA-256 of each CSV, each bulk
  file's address, SHA-256 and EIA release date (manifest ``last_updated``), the
  retrieval time, and each series' name, unit and coverage.

Optionally ``--fixture PATH`` regenerates the parity fixture
(``tests/fixtures/mcp/eia_weekly_series.json``) from the real tool.

Usage::

    curl -o RAW/PET.zip https://www.eia.gov/opendata/bulk/PET.zip
    curl -o RAW/NG.zip https://www.eia.gov/opendata/bulk/NG.zip
    curl -o RAW/manifest.txt https://www.eia.gov/opendata/bulk/manifest.txt
    uv run python scripts/mcp/build_eia_weekly_snapshot.py --raw-dir RAW \\
        --retrieved-at 2026-12-19T06:24:00+00:00 --fixture tests/fixtures/mcp/eia_weekly_series.json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
from datetime import date, datetime
from pathlib import Path
from typing import Sequence

from worldenergydata.eia.bulk import BULK_BASE_URL, BULK_FEEDS, weekly_feed_records
from worldenergydata.eia.weekly_mcp import (
    CSV_HEADER,
    CSV_NAMES,
    LICENCE,
    LICENCE_URL,
    MANIFEST_URL,
    McpInputError,
    SERIES,
    SIDECAR_NAME,
    SNAPSHOT_DIR,
    TOOL_NAME,
    TOOL_VERSION,
    mcp_tool,
    sha256_bytes,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_CASES = [
    {
        "feed": "petroleum_weekly",
        "series": "WCESTUS1",
        "start_date": "2026-11-01",
        "end_date": "2026-12-11",
    },
    {
        "feed": "gas_storage_weekly",
        "series": "NW2_EPG0_SWO_R48_BCF",
        "start_date": "2026-11-01",
        "end_date": "2026-12-11",
    },
]
REFUSED_CASES = [
    (
        {
            "feed": "petroleum_weekly",
            "series": "WNOTASERIES",
            "start_date": "2026-11-01",
            "end_date": "2026-12-11",
        },
        "series",
    ),
    (
        {
            "feed": "gas_storage_weekly",
            "series": "NW2_EPG0_SWO_R48_BCF",
            "start_date": "2009-01-02",
            "end_date": "2010-02-05",
        },
        "start_date",
    ),
    (
        {
            "feed": "petroleum_weekly",
            "series": "WCESTUS1",
            "start_date": "2026-11-01",
            "end_date": "2099-01-01",
        },
        "end_date",
    ),
]


def _dump(value: object) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _value(value: object) -> str:
    """Shortest exact text: integral values without a trailing ".0"."""
    if value is None:
        return ""
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


def _csv_bytes(rows: list[tuple[str, str, str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_HEADER)
    writer.writerows(sorted(rows))
    return buffer.getvalue().encode("utf-8")


def build_snapshot(
    raw_dir: Path, output_dir: Path, retrieved_at: str
) -> tuple[Path, ...]:
    """Write the per-feed CSVs and the JSON sidecar; return their paths."""
    datetime.fromisoformat(retrieved_at)  # refuse a malformed timestamp early
    manifest = json.loads((raw_dir / "manifest.txt").read_text(encoding="utf-8"))
    output_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    total = 0
    feeds: dict[str, dict] = {}
    series_meta: list[dict] = []
    for feed, wanted in SERIES.items():
        dataset, category = BULK_FEEDS[feed]
        path = raw_dir / f"{dataset}.zip"
        entry = manifest["dataset"][dataset]
        feeds[feed] = dict(
            dataset=dataset,
            category=category,
            url=f"{BULK_BASE_URL}/{dataset}.zip",
            release_date=entry["last_updated"],
            sha256=sha256_bytes(path.read_bytes()),
            size_bytes=path.stat().st_size,
        )
        rows: list[tuple[str, str, str]] = []
        by_series: dict[str, list[dict]] = {}
        for record in weekly_feed_records(path, category):
            if record["series"] in wanted:
                by_series.setdefault(record["series"], []).append(record)
        missing = sorted(set(wanted) - by_series.keys())
        if missing:
            raise ValueError(f"{dataset}.zip lacks documented series {missing}")
        for series in wanted:
            records = by_series[series]
            names = {r["series-description"] for r in records}
            units = {r["units"] for r in records}
            if len(names) != 1 or len(units) != 1:
                raise ValueError(f"{series}: expected one name and one unit")
            periods = [r["period"] for r in records]
            if len(set(periods)) != len(periods):
                raise ValueError(f"{series}: repeated week-ending dates")
            series_meta.append(
                dict(
                    series=series,
                    feed=feed,
                    bulk_series_id=f"{dataset}.{series}.W",
                    name=names.pop(),
                    units=units.pop(),
                    first_week=min(periods),
                    last_week=max(periods),
                    rows=len(records),
                    null_values=sum(r["value"] is None for r in records),
                )
            )
            rows.extend((series, r["period"], _value(r["value"])) for r in records)
        content = _csv_bytes(rows)
        csv_path = output_dir / CSV_NAMES[feed]
        csv_path.write_bytes(content)
        paths.append(csv_path)
        total += len(rows)
        feeds[feed].update(
            csv=CSV_NAMES[feed], csv_sha256=sha256_bytes(content), rows=len(rows)
        )
    sidecar = dict(
        schema="eia_weekly_series_snapshot.v1",
        tool=TOOL_NAME,
        tool_version=TOOL_VERSION,
        rows=total,
        retrieved_at_utc=retrieved_at,
        manifest=MANIFEST_URL,
        feeds=feeds,
        series=series_meta,
        licence=LICENCE,
        licence_url=LICENCE_URL,
    )
    sidecar_path = output_dir / SIDECAR_NAME
    sidecar_path.write_text(_dump(sidecar), encoding="utf-8", newline="\n")
    return (*paths, sidecar_path)


def build_fixture(data_dir: Path, fixture: Path) -> Path:
    """Write the parity fixture from the real tool on the snapshot."""
    sidecar = json.loads((data_dir / SIDECAR_NAME).read_text(encoding="utf-8"))
    today = date.fromisoformat(sidecar["retrieved_at_utc"][:10])
    refused = []
    for payload, field in REFUSED_CASES:
        try:
            mcp_tool(dict(payload), data_dir=data_dir, today=today)
        except McpInputError as exc:
            if exc.field != field:
                raise
            refused.append(dict(input=payload, field=field, message=str(exc)))
        else:
            raise ValueError(f"fixture case was not refused: {payload}")
    payload = dict(
        tool=TOOL_NAME,
        today=today.isoformat(),
        volatile_fields=["snapshot_age_days"],
        note=(
            "snapshot_age_days depends on the call date; the expected outputs "
            "use 'today' above."
        ),
        cases=[
            dict(
                input=case,
                expected_output=mcp_tool(dict(case), data_dir=data_dir, today=today),
            )
            for case in FIXTURE_CASES
        ],
        refused=refused,
    )
    fixture.parent.mkdir(parents=True, exist_ok=True)
    fixture.write_text(_dump(payload), encoding="utf-8", newline="\n")
    return fixture


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument(
        "--retrieved-at",
        required=True,
        help="UTC time the bulk files were downloaded, ISO 8601",
    )
    parser.add_argument("--output-dir", type=Path, default=ROOT / SNAPSHOT_DIR)
    parser.add_argument("--fixture", type=Path, help="also regenerate the parity fixture")
    args = parser.parse_args(argv)
    for path in build_snapshot(args.raw_dir, args.output_dir, args.retrieved_at):
        print(path)
    if args.fixture is not None:
        print(build_fixture(args.output_dir, args.fixture))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
