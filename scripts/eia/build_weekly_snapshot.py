#!/usr/bin/env python3
"""Write the bundled snapshot for the eia_weekly_series MCP tool. No API key.

Reads EIA's PET and NG bulk files with ``weekly_feed_records`` and writes one CSV
per feed plus ``_metadata.json`` (addresses, release and retrieval dates, digests,
row counts) to data/modules/eia/weekly. Stops, leaving the old snapshot in
place, if a listed series is missing, renamed, in another unit or has ended.

    uv run python scripts/eia/build_weekly_snapshot.py --raw-dir <folder outside the checkout>
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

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


def _sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def released_at(path: Path, feed: str) -> str:
    """Latest ``last_updated`` time EIA gives for the listed series."""
    prefix = BULK_FEEDS[feed][0]
    wanted = {f"{prefix}.{series}.W" for series in SERIES[feed]}
    return max(
        e["last_updated"] for e in read_bulk(path) if e.get("series_id") in wanted
    )


def build(raw_dir: Path, output: Path, retrieved: dict[str, str]) -> dict[str, Any]:
    """Build the snapshot from ``raw_dir``; ``retrieved`` maps dataset to UTC time."""
    tables, feeds = {}, {}
    for feed, (dataset, category) in BULK_FEEDS.items():
        path = raw_dir / f"{dataset}.zip"
        raw = snapshot_table(weekly_feed_records(path, category), feed)
        lines = raw.decode("utf-8").splitlines()
        tables[f"{feed}.csv"] = raw
        feeds[feed] = {
            "csv": f"{feed}.csv",
            "csv_sha256": hashlib.sha256(raw).hexdigest(),
            "rows": len(lines) - 1,
            "series": len(SERIES[feed]),
            "values": sum(c != "" for row in lines[1:] for c in row.split(",")[1:]),
            "first_week_ending": lines[1].split(",")[0],
            "last_week_ending": lines[-1].split(",")[0],
            "source_url": f"{BULK_BASE_URL}/{dataset}.zip",
            "source_sha256": _sha(path),
            "source_size_bytes": path.stat().st_size,
            "released_at": released_at(path, feed),
            "retrieved_at_utc": retrieved[dataset],
        }
    sidecar = {
        "module": "eia",
        "tool": "eia_weekly_series",
        "source_authority": "U.S. Energy Information Administration",
        "licence": LICENCE,
        "licence_url": LICENCE_URL,
        "transformation": (
            "Selected series, one column each; values unchanged. A blank cell means "
            "that EIA lists no value for that week."
        ),
        "feeds": feeds,
        "refresh_command": "python scripts/eia/build_weekly_snapshot.py --raw-dir DIR",
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, raw in tables.items():
        (output / name).write_bytes(raw)
    (output / SIDECAR).write_text(
        json.dumps(sidecar, indent=2) + "\n", encoding="utf-8"
    )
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
