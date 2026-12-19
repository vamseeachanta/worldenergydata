#!/usr/bin/env python3
"""Build the BSEE safety alert index from every page of BSEE's listing.

Fetches the listing pages into --raw-dir (an empty folder outside the checkout),
or reads the pages of an earlier run with --stored, then writes the index and its
manifest. robots.txt is honoured and requests are paced. Alert pages are not
opened. Any surprise in the listing stops the run before anything is written.

    uv run python scripts/hse/build_safety_alert_index.py --raw-dir DIR
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

from worldenergydata.hse.monthly_refresh_fetch import CitizenFetcher, FetchError
from worldenergydata.safety_analysis.equipment.safety_alerts import (
    LISTING_URL,
    build_index,
    counts,
    last_page,
    write_index,
)

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data/modules/hse/safety_alerts"
USER_AGENT = (
    "worldenergydata-hse-refresh/1 (+https://github.com/vamseeachanta/worldenergydata)"
)
MANIFEST = "pages.json"


def fetch_pages(raw_dir: Path, fetcher: CitizenFetcher) -> None:
    """Store every listing page with its address, retrieval time and digest."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    if any(raw_dir.iterdir()):
        raise FileExistsError("use a new or empty raw folder")
    records, number, last = [], 0, 0
    while number <= last:
        url = f"{LISTING_URL}?page={number}" if number else LISTING_URL
        content = fetcher.fetch(url).content
        if number == 0:
            last = last_page(content.decode("utf-8"))
        name = f"page-{number:03d}.html"
        (raw_dir / name).write_bytes(content)
        records.append(
            {
                "url": url,
                "file": name,
                "retrieved_utc": datetime.now(timezone.utc).isoformat(
                    timespec="seconds"
                ),
                "sha256": hashlib.sha256(content).hexdigest(),
                "bytes": len(content),
            }
        )
        number += 1
    (raw_dir / MANIFEST).write_text(json.dumps(records, indent=2) + "\n")


def build(raw_dir: Path, output: Path) -> dict:
    """Read the stored pages, check their digests, and write index and manifest."""
    records = json.loads((raw_dir / MANIFEST).read_text(encoding="utf-8"))
    pages = []
    for record in records:
        content = (raw_dir / record["file"]).read_bytes()
        if hashlib.sha256(content).hexdigest() != record["sha256"]:
            raise ValueError(f"{record['file']} differs from {MANIFEST}")
        pages.append(content.decode("utf-8"))
    alerts = build_index(pages, records[-1]["retrieved_utc"])
    output.mkdir(parents=True, exist_ok=True)
    index = output / "safety_alert_index.csv"
    write_index(alerts, index)
    manifest = {
        "schema_version": 1,
        "source": LISTING_URL,
        "publisher": "US Bureau of Safety and Environmental Enforcement (BSEE)",
        "licence": "US federal government work; no explicit licence statement found",
        "retrieved_utc": records[-1]["retrieved_utc"],
        "rows": len(alerts),
        "repeats": sum(bool(a.repeat_of) for a in alerts),
        "titles_withheld": sum(bool(a.title_withheld) for a in alerts),
        "index_sha256": hashlib.sha256(index.read_bytes()).hexdigest(),
        "counts": counts(alerts),
        "pages": [
            {k: r[k] for k in ("url", "retrieved_utc", "sha256", "bytes")}
            for r in records
        ],
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    parser.add_argument(
        "--stored", action="store_true", help="read pages already in --raw-dir"
    )
    args = parser.parse_args()
    try:
        if not args.stored:
            with httpx.Client(timeout=120) as client:
                fetch_pages(args.raw_dir, CitizenFetcher(client, USER_AGENT))
        manifest = build(args.raw_dir, args.output_dir)
    except (FetchError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(manifest["counts"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
