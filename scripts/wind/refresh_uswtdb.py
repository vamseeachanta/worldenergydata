#!/usr/bin/env python3
"""Refresh the retained U.S. Wind Turbine Database CSV archive.

Downloads the current release (or reads --archive), checks every record with the
offline loader, then writes the archive and a source record together. A file that
fails a check, or a release older than the retained one, changes nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path

from worldenergydata.wind.uswtdb import load_uswtdb_archive, release_key

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from scripts.reusable import dataset_refresh  # noqa: E402

URL = "https://energy.usgs.gov/uswtdb/assets/data/uswtdbCSV.zip"
WIND = ROOT / "data/modules/wind"
ARCHIVE = "uswtdbCSV.zip"
RECORD = "uswtdb_source.json"


def download(url: str = URL) -> bytes:
    return dataset_refresh.download(url, "energy.usgs.gov", timeout=120)


def refresh(content: bytes, wind: Path, retrieved_utc: str) -> dict[str, object]:
    data = load_uswtdb_archive(content)
    retained = wind / ARCHIVE
    if retained.exists():
        held = load_uswtdb_archive(retained.read_bytes())
        if release_key(data.release) < release_key(held.release):
            raise ValueError(f"{data.release} is older than retained {held.release}")
    source = dataset_refresh.receipt(content, retrieved_utc)
    record: dict[str, object] = {
        "source_url": URL,
        "release": data.release,
        "retrieved_utc": source["retrieved_utc"],
        "archive_sha256": source["sha256"],
        "archive_size_bytes": source["size_bytes"],
        "csv_sha256": data.source_sha256,
        "turbine_count": len(data.turbines),
    }
    staged = wind / (ARCHIVE + ".new")
    staged.write_bytes(content)
    staged.replace(retained)
    (wind / RECORD).write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="use this file, no download")
    parser.add_argument("--wind-dir", type=Path, default=WIND)
    args = parser.parse_args(argv)
    try:
        content = args.archive.read_bytes() if args.archive else download()
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        record = refresh(content, args.wind_dir, now)
    except (OSError, ValueError, HTTPException) as error:
        print(f"USWTDB refresh failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
