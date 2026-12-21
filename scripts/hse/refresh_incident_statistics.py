#!/usr/bin/env python3
"""Refresh BSEE's yearly offshore incident totals.

Keep published totals and recounts side by side. Write charts from published
totals only. Raw files stay in --raw-dir, outside the repository. A link that
serves something other than a workbook is recorded as unavailable. A failed
row check writes diagnostics only.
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
    inspect_workbook,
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
CHART_COLUMNS = (
    "year,period_type,period_start,period_end,partial_year,category,"
    "published_count,unit,note,source_url,retrieved_at_utc"
).split(",")
QUALITY_COLUMNS = (
    "year,period_type,key_basis,defect,count,example_source_row_id,rule,"
    "source_url,retrieved_at_utc"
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


def chart_values(rows: list[dict]) -> dict[str, list[dict]]:
    """Keep short periods separate and never substitute a workbook recount."""
    charts = {"incidents-by-type": [], "injuries": [], "fatalities": []}
    for row in sorted(rows, key=lambda r: r["period_start"]):
        category = row["category"]
        people = category in ("injuries", "fatalities")
        retrieved = datetime.fromisoformat(row["retrieved_at_utc"]).date().isoformat()
        point = {field: row[field] for field in CHART_COLUMNS if field in row}
        point["unit"] = "people" if people else "incidents"
        point["partial_year"] = (
            row["period_type"] == "fourth_quarter" or row["period_end"] > retrieved
        )
        charts[category if people else "incidents-by-type"].append(point)
    return charts


def _csv(columns: list[str], rows: list[dict]) -> bytes:
    table = io.StringIO(newline="")
    writer = csv.DictWriter(table, columns, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                key: str(value).lower() if isinstance(value, bool) else value
                for key, value in row.items()
            }
        )
    return table.getvalue().encode("utf-8")


def _json(payload: dict) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _quality_files(reviews: list[dict], defects: list[dict]) -> dict[str, bytes]:
    status = "pass" if reviews else "not established"
    if any(row["rule"] == "flagged" for row in defects):
        status = "failed"
    return {
        "incident-quality.csv": _csv(QUALITY_COLUMNS, defects),
        "incident-quality.json": _json(
            {
                "status": status,
                "example_source_row_id": "one-based worksheet row on the first sheet",
                "rule_meaning": {
                    "kept": "the row remains in the recount",
                    "flagged": "the refresh stops before emitting counts or charts",
                },
                "workbooks": reviews,
                "defects": defects,
            }
        ),
    }


def _chart_files(rows: list[dict]) -> dict[str, bytes]:
    files = {}
    for name, values in chart_values(rows).items():
        files[f"{name}.csv"] = _csv(CHART_COLUMNS, values)
        files[f"{name}.json"] = _json(
            {
                "exposure_denominator": "not established",
                "limitations": [
                    "Categories overlap. Do not sum them to estimate distinct incidents.",
                    "Compare complete years on the same reporting basis only.",
                    "Published counts may change after investigation.",
                ],
                "values": values,
            }
        )
    return files


def refresh(raw_dir: Path, output: Path, fetcher: CitizenFetcher) -> dict:
    """Fetch into an empty folder and qualify all inputs before writing charts."""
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
    reviews = []
    defects = []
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
        review = inspect_workbook(content, item.period)
        source = {
            "year": item.period.year,
            "period_type": item.period.kind,
            "source_url": url,
            "retrieved_at_utc": retrieved,
            "key_basis": review.key_basis,
        }
        reviews.append(
            {**source, "row_count": review.row_count, "sha256": record["sha256"]}
        )
        defects.extend({**source, **row} for row in review.defects)
        if review.counts is None:
            # Keep a previous, manifest-bound snapshot intact on a failed refresh.
            destination = (
                output / "failed" if (output / "manifest.json").exists() else output
            )
            destination.mkdir(parents=True, exist_ok=True)
            for path, data in _quality_files(reviews, defects).items():
                (destination / path).write_bytes(data)
        recounts[url] = review.checked_counts()
        record["incidents"] = recounts[url]["incidents"]
        files.append({**record, "status": "read"})
    rows = build_rows(listed, recounts, retrieved)
    content = _csv(COLUMNS, rows)
    exports = {**_chart_files(rows), **_quality_files(reviews, defects)}
    manifest = {
        "schema_version": 1,
        "retrieved_at_utc": retrieved,
        "licence": "US federal government work; no explicit licence statement found",
        "files": files,
        "output": {"path": "annual_counts.csv", "rows": len(rows), **_digest(content)},
        "exports": [{"path": path, **_digest(data)} for path, data in exports.items()],
        "differences": [
            {key: row[key] for key in COLUMNS[:2] + COLUMNS[4:7]}
            for row in rows
            if row["recounted_count"] not in ("", row["published_count"])
        ],
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "annual_counts.csv").write_bytes(content)
    for path, data in exports.items():
        (output / path).write_bytes(data)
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
