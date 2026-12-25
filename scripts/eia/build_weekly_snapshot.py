#!/usr/bin/env python3
"""Write the bundled snapshot for the eia_weekly_series MCP tool. No API key.

Reads EIA's PET and NG bulk files with ``weekly_feed_records`` and writes one CSV
per feed plus ``_metadata.json`` (addresses, release and retrieval dates, digests,
row counts) to data/modules/eia/weekly. Stops, leaving the old snapshot in
place, if a listed series is missing, renamed, in another unit or has ended, or
if a bulk file changes while the snapshot is built.

    uv run python scripts/eia/build_weekly_snapshot.py --raw-dir <folder outside the checkout>
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from worldenergydata.common.artifact_snapshot import build_artifacts, publish_artifacts
from worldenergydata.eia.bulk import (
    BULK_BASE_URL,
    BULK_FEEDS,
    download_bulk,
    read_bulk,
    weekly_feed_records,
)
from worldenergydata.eia.weekly_series import SERIES, SIDECAR, snapshot_table

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data/modules/eia/weekly"
LICENCE = (
    "US Government public domain. EIA asks that it be named as the source with the "
    "publication date."
)
LICENCE_URL = "https://www.eia.gov/about/copyrights_reuse.php"


def released_at(source: Path | bytes, feed: str) -> str:
    """Latest ``last_updated`` time EIA gives for the listed series."""
    prefix = BULK_FEEDS[feed][0]
    wanted = {f"{prefix}.{series}.W" for series in SERIES[feed]}
    return max(
        e["last_updated"] for e in read_bulk(source) if e.get("series_id") in wanted
    )


def build(raw_dir: Path, output: Path, retrieved: dict[str, str]) -> dict[str, Any]:
    """Build the snapshot from ``raw_dir``; ``retrieved`` maps dataset to UTC time.

    Each bulk file is read once, before any parsing (``build_artifacts``, issue
    #1048); the tables, digests, sizes and release times all come from those
    frozen bytes. The files are re-hashed after rendering, and the CSVs and the
    sidecar are published together only if none changed. On any failure the
    previous snapshot stays as it was.
    """
    inputs = {
        dataset: Path(raw_dir) / f"{dataset}.zip" for dataset, _ in BULK_FEEDS.values()
    }
    outputs = (*(f"{feed}.csv" for feed in BULK_FEEDS), SIDECAR)
    sidecar: dict[str, Any] = {}

    def render(frozen, stage) -> None:
        feeds = {}
        for feed, (dataset, category) in BULK_FEEDS.items():
            data = frozen.bytes[dataset]
            raw = snapshot_table(weekly_feed_records(data, category), feed)
            lines = raw.decode("utf-8").splitlines()
            stage.write(f"{feed}.csv", raw)
            feeds[feed] = {
                "csv": f"{feed}.csv",
                "csv_sha256": hashlib.sha256(raw).hexdigest(),
                "rows": len(lines) - 1,
                "series": len(SERIES[feed]),
                "values": sum(c != "" for row in lines[1:] for c in row.split(",")[1:]),
                "first_week_ending": lines[1].split(",")[0],
                "last_week_ending": lines[-1].split(",")[0],
                "source_url": f"{BULK_BASE_URL}/{dataset}.zip",
                "source_sha256": frozen.sha256[dataset],
                "source_size_bytes": frozen.size[dataset],
                "released_at": released_at(data, feed),
                "retrieved_at_utc": retrieved[dataset],
            }
        sidecar.update(
            {
                "module": "eia",
                "tool": "eia_weekly_series",
                "source_authority": "U.S. Energy Information Administration",
                "licence": LICENCE,
                "licence_url": LICENCE_URL,
                "transformation": (
                    "Selected series, one column each; values unchanged. A blank "
                    "cell means that EIA lists no value for that week."
                ),
                "feeds": feeds,
                "refresh_command": (
                    "python scripts/eia/build_weekly_snapshot.py --raw-dir DIR"
                ),
            }
        )
        stage.write(SIDECAR, (json.dumps(sidecar, indent=2) + "\n").encode("utf-8"))

    snapshot = build_artifacts(inputs, outputs, render)
    output = Path(output)
    publish_artifacts(snapshot, {name: output / name for name in outputs})
    return sidecar


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    args = parser.parse_args()
    args.raw_dir.mkdir(parents=True, exist_ok=True)
    retrieved = {}
    for dataset, _ in BULK_FEEDS.values():
        download_bulk(dataset, args.raw_dir, timeout=600)
        retrieved[dataset] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sidecar = build(args.raw_dir, args.output_dir, retrieved)
    for feed, entry in sidecar["feeds"].items():
        print(
            f"{feed}: {entry['rows']} weeks, {entry['series']} series, "
            f"to {entry['last_week_ending']}"
        )


if __name__ == "__main__":
    main()
