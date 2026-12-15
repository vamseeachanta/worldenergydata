#!/usr/bin/env python3
"""Refresh deepwater BSEE costs monthly or verify the committed snapshot offline."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import BadZipFile

from worldenergydata.bsee.analysis.abex import (
    DEEPWATER_M,
    PERCENTILES,
    SOURCES,
    observations,
)
from worldenergydata.decommissioning.abex import comparison_report

ROOT = Path(__file__).resolve().parents[2]
TABLE = ROOT / "data/modules/cost/curated/abex_observations.csv"
MANIFEST = TABLE.with_suffix(".manifest.json")
REPORT = ROOT / "reports/cost/abex_comparison.md"
CURRENCIES = {"GoM": "USD", "UKCS": "GBP", "NCS": "NOK", "Australia": "AUD"}
ASSET_CLASSES = {"well", "platform", "pipeline", "subsea", "floating host"}

COLUMNS = (
    "ASSET_OR_LEASE",
    "FIELD",
    "REGION",
    "ASSET_CLASS",
    "SCOPE",
    "WATER_DEPTH_M",
    "ASSET_COUNT",
    "STRUCTURE_TYPE",
    "PIPELINE_KM",
    "UNIT",
    "CURRENCY",
    "ESTIMATE_USD_MM",
    "ESTIMATE_LOCAL_MM",
    "DETERMINISTIC_USD_MM",
    "PERCENTILE",
    "PRICE_BASIS",
    "BASIS_YEAR",
    "SOURCE_TITLE",
    "SOURCE_URL",
    "TABLE_REFERENCE",
    "ACCESSED_DATE",
)


def read_table():
    with TABLE.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ValueError("Unexpected ABEX header")
        return list(reader)


def _csv_bytes(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def _validate_bsee(row, value, retrieved, line):
    km = row["PIPELINE_KM"]
    if (
        row["UNIT"] != "lease total"
        or row["SOURCE_URL"] != SOURCES["decomcost"]
        or row["ACCESSED_DATE"] != retrieved.isoformat()
        or int(row["WATER_DEPTH_M"]) <= DEEPWATER_M
        or int(row["ASSET_COUNT"]) < 1
        or value <= int(row["ASSET_COUNT"]) / 1_000_000
        or (km and not 0 < float(km) < math.inf)
        or not 0 <= float(row["DETERMINISTIC_USD_MM"]) <= value
        or row["PERCENTILE"] not in PERCENTILES
    ):
        raise ValueError(f"Invalid BSEE record on line {line}")


def validate(rows, retrieved):
    """Require traceable costs, consistent units and complete ordered BSEE bands."""
    required = (
        "ASSET_OR_LEASE",
        "SCOPE",
        "UNIT",
        "PRICE_BASIS",
        "SOURCE_TITLE",
        "SOURCE_URL",
        "TABLE_REFERENCE",
        "ACCESSED_DATE",
    )
    bands = {}
    seen = set()
    for i, r in enumerate(rows, 2):
        if None in r or None in r.values() or not all(r[k].strip() for k in required):
            raise ValueError(f"Missing data or citation on line {i}")
        if (
            not r["SOURCE_URL"].startswith("https://")
            or date.fromisoformat(r["ACCESSED_DATE"]) > retrieved
        ):
            raise ValueError(f"Invalid provenance on line {i}")
        basin_wide = not r["ASSET_CLASS"] and r["UNIT"] == "basin total"
        if not basin_wide and r["ASSET_CLASS"] not in ASSET_CLASSES:
            raise ValueError(f"Invalid asset class on line {i}")
        if r["PRICE_BASIS"] == "undisclosed":
            if r["BASIS_YEAR"]:
                raise ValueError(f"Unexpected basis year on line {i}")
        elif r["PRICE_BASIS"] not in {"real", "nominal"} or not re.fullmatch(
            r"\d{4}", r["BASIS_YEAR"]
        ):
            raise ValueError(f"Invalid price basis on line {i}")
        if r["CURRENCY"] != CURRENCIES.get(r["REGION"]):
            raise ValueError(f"Invalid currency on line {i}")
        usd = r["REGION"] == "GoM"
        value = float(r["ESTIMATE_USD_MM"] if usd else r["ESTIMATE_LOCAL_MM"])
        if (
            not math.isfinite(value)
            or value <= 0
            or (r["ESTIMATE_LOCAL_MM"] if usd else r["ESTIMATE_USD_MM"])
        ):
            raise ValueError(f"Invalid amount on line {i}")
        key = (r["REGION"], r["ASSET_OR_LEASE"], r["ASSET_CLASS"], r["SCOPE"])
        p = r["PERCENTILE"]
        if (key, p) in seen:
            raise ValueError(f"Duplicate observation on line {i}")
        seen.add((key, p))
        if usd:
            _validate_bsee(r, value, retrieved, i)
            bands.setdefault(key, {})[p] = value
    if not bands or any(
        set(b) != set(PERCENTILES) or not b["P50"] <= b["P70"] <= b["P90"]
        for b in bands.values()
    ):
        raise ValueError("Missing or unordered BSEE percentiles")
    uk = {r["UNIT"] for r in rows if r["REGION"] == "UKCS"}
    if not {"basin total", "per well"} <= uk:
        raise ValueError("Missing UKCS totals or unit benchmarks")


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _manifest(rows, retrieved, sources):
    bsee = [r for r in rows if r["REGION"] == "GoM"]
    return {
        "retrieved_date": retrieved.isoformat(),
        "row_count": len(rows),
        "bsee_row_count": len(bsee),
        "bsee_lease_count": len({r["ASSET_OR_LEASE"] for r in bsee}),
        "sha256": _digest(_csv_bytes(rows)),
        "sources": sources,
    }


def _replace(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        staged.write_bytes(data)
        staged.replace(path)


def _archive(raw_dir, name, digest):
    return raw_dir / f"{name}-{digest}.zip"


def refresh(raw_dir: Path, today: date):
    if raw_dir.resolve().is_relative_to(ROOT):
        raise ValueError("Choose a raw directory outside the checkout")
    manual = [r for r in read_table() if r["REGION"] != "GoM"]
    archives = {}
    sources = {}
    for name, url in SOURCES.items():
        with urlopen(url, timeout=120) as response:
            archives[name] = response.read()
        sources[name] = {"url": url, "sha256": _digest(archives[name])}
    rows = observations(archives, today) + manual
    validate(rows, today)
    report = comparison_report(rows)
    manifest = _manifest(rows, today, sources)

    # No output is touched until all downloads, joins and derived artifacts validate.
    for name, data in archives.items():
        _replace(_archive(raw_dir, name, sources[name]["sha256"]), data)
    _replace(TABLE, _csv_bytes(rows))
    _replace(REPORT, report.encode())
    _replace(MANIFEST, (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
    return manifest


def check(today: date, raw_dir: Path | None = None):
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    retrieved = date.fromisoformat(manifest["retrieved_date"])
    if not 0 <= (today - retrieved).days <= 45:
        raise ValueError("BSEE retrieval is in the future or older than 45 days")
    rows = read_table()
    validate(rows, retrieved)
    sources = manifest["sources"]
    if set(sources) != set(SOURCES) or manifest != _manifest(rows, retrieved, sources):
        raise ValueError("ABEX manifest count or digest mismatch")
    archives = {}
    for name, url in SOURCES.items():
        digest = sources[name]["sha256"]
        if sources[name]["url"] != url or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"Invalid source metadata for {name}")
        if raw_dir:
            archives[name] = _archive(raw_dir, name, digest).read_bytes()
            if _digest(archives[name]) != digest:
                raise ValueError(f"Raw digest mismatch for {name}")
    if raw_dir and observations(archives, retrieved) != [
        r for r in rows if r["REGION"] == "GoM"
    ]:
        raise ValueError("Raw archives do not reproduce held BSEE observations")
    if REPORT.read_text(encoding="utf-8") != comparison_report(rows):
        raise ValueError("Comparison report is out of date")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="verify offline without writing"
    )
    parser.add_argument(
        "--raw-dir", type=Path, help="external ZIP storage, optional with --check"
    )
    args = parser.parse_args(argv)
    if not args.check and not args.raw_dir:
        parser.error("refresh requires --raw-dir outside the checkout")
    try:
        today = date.today()
        result = (
            check(today, args.raw_dir) if args.check else refresh(args.raw_dir, today)
        )
    except (OSError, ValueError, TypeError, KeyError, csv.Error, BadZipFile) as error:
        parser.error(str(error))
    print(
        f"{result['row_count']} observations, {result['bsee_lease_count']} BSEE leases, "
        f"retrieved {result['retrieved_date']}"
    )


if __name__ == "__main__":
    main()
