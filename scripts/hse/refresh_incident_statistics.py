#!/usr/bin/env python3
"""Refresh BSEE's yearly offshore incident totals.

Reads the statistics page and every linked yearly workbook, and writes one table
with BSEE's published total and the recount side by side. The raw files stay in
--raw-dir, outside the repository. A link that serves something other than a
workbook is recorded as unavailable; any other surprise stops the run before
anything is written.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

from worldenergydata.hse.incident_statistics import (
    CATEGORIES,
    COUNTED,
    LISTING_URL,
    ListedPeriod,
    count_workbook,
    parse_listing,
)
from worldenergydata.hse.monthly_refresh_fetch import (
    CitizenFetcher,
    FetchError,
    check_content,
    url_filename,
)

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data/modules/hse/incident_statistics"
USER_AGENT = (
    "worldenergydata-hse-refresh/1 (+https://github.com/vamseeachanta/worldenergydata)"
)
COLUMNS = (
    "year,period_type,period_start,period_end,category,published_count,"
    "recounted_count,note,source_url,workbook_url,retrieved_at_utc"
).split(",")


def build_rows(
    listed: list[ListedPeriod], recounts: dict[str, dict[str, int]], retrieved: str
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for item in listed:
        recount = recounts.get(item.workbook_url or "")
        for category in CATEGORIES.values():
            counted = recount[category] if recount and category in COUNTED else ""
            rows.append(
                {
                    "year": item.period.year,
                    "period_type": item.period.kind,
                    "period_start": item.period.start.isoformat(),
                    "period_end": item.period.end.isoformat(),
                    "category": category,
                    "published_count": item.counts[category],
                    "recounted_count": counted,
                    "note": item.notes[category],
                    "source_url": LISTING_URL,
                    "workbook_url": item.workbook_url if recount else "",
                    "retrieved_at_utc": retrieved,
                }
            )
    return rows


def refresh(raw_dir: Path, output: Path, fetcher: CitizenFetcher) -> dict:
    """Fetch into an empty folder, check everything, then write both outputs."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    if any(raw_dir.iterdir()):
        raise FileExistsError("use a new or empty raw folder")
    retrieved = datetime.now(timezone.utc).isoformat(timespec="seconds")
    page = fetcher.fetch(LISTING_URL).content
    check_content(page, "html")
    (raw_dir / "page.html").write_bytes(page)
    listed = parse_listing(page.decode("utf-8"))
    files = [{"url": LISTING_URL, "status": "read", **_digest(page)}]
    recounts: dict[str, dict[str, int]] = {}
    for item in listed:
        url = item.workbook_url
        if not url:
            continue
        content = fetcher.fetch(url).content
        record: dict[str, object] = {"url": url, **_digest(content)}
        try:
            check_content(content, "xlsx")
        except ValueError as error:
            files.append({**record, "status": "unavailable", "reason": str(error)})
            continue
        name = url_filename(url, "xlsx")
        (raw_dir / name).write_bytes(content)
        recounts[url] = count_workbook(content, item.period)
        record["incidents"] = recounts[url]["incidents"]
        files.append({**record, "status": "read"})
    rows = build_rows(listed, recounts, retrieved)
    table = io.StringIO(newline="")
    writer = csv.DictWriter(table, COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    content = table.getvalue().encode("utf-8")
    manifest = {
        "schema_version": 1,
        "retrieved_at_utc": retrieved,
        "licence": "US federal government work; no explicit licence statement found",
        "files": files,
        "output": {"path": "annual_counts.csv", "rows": len(rows), **_digest(content)},
        "differences": [
            {key: row[key] for key in COLUMNS[:2] + COLUMNS[4:7]}
            for row in rows
            if row["recounted_count"] not in ("", row["published_count"])
        ],
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "annual_counts.csv").write_bytes(content)
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def _digest(content: bytes) -> dict[str, object]:
    return {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    if args.raw_dir.resolve().is_relative_to(ROOT):
        parser.error("--raw-dir must be outside the repository")
    try:
        with httpx.Client(timeout=300) as client:
            manifest = refresh(
                args.raw_dir, args.output, CitizenFetcher(client, USER_AGENT)
            )
    except (FetchError, OSError, ValueError) as error:
        print(f"incident statistics refresh failed: {error}", file=sys.stderr)
        return 1
    print(json.dumps({k: manifest[k] for k in ("output", "differences")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
