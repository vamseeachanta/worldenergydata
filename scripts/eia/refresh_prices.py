#!/usr/bin/env python3
"""Refresh the committed EIA crude oil price tables. No API key is needed.

Writes data/wti-monthly.csv with its provenance note, and the U.S. crude oil
first purchase price table under data/modules/oil_price. The WTI file comes from
its public mirror and is written only if every month equals EIA's own series.
Raw downloads stay in --raw-dir, outside the checkout.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from worldenergydata.eia.bulk import BULK_BASE_URL, download_bulk, iso_period, read_bulk
from worldenergydata.lower_tertiary import wti_prices

ROOT = Path(__file__).resolve().parents[2]
WTI = ROOT / "data/wti-monthly.csv"
WTI_NOTE = ROOT / "data/wti-monthly.PROVENANCE.md"
PRICE_DIR = ROOT / "data/modules/oil_price"
PRICE_TABLE = PRICE_DIR / "us_crude_oil_first_purchase_price.csv"
WTI_SERIES = "PET.RWTC.M"
PRICE_SERIES = {"annual": "PET.F000000__3.A", "monthly": "PET.F000000__3.M"}
# First month the note compares; the workbook supplies every earlier month.
COMPARE_FROM = "2025-07"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def read_series(path: Path, wanted: set[str]) -> dict[str, dict[str, Any]]:
    found = {
        entry["series_id"]: entry
        for entry in read_bulk(path)
        if entry.get("series_id") in wanted
    }
    if found.keys() != wanted:
        raise ValueError(f"EIA bulk file lacks {sorted(wanted - found.keys())}")
    for series_id, entry in found.items():
        if entry.get("units") != "Dollars per Barrel" or not entry.get("data"):
            raise ValueError(f"Unexpected units or empty data for {series_id}")
    return found


def price_rows(series: dict[str, dict[str, Any]]) -> list[tuple[str, str, str]]:
    rows = []
    for frequency, series_id in PRICE_SERIES.items():
        for period, value in sorted(series[series_id]["data"]):
            rows.append((frequency, iso_period(period), f"{float(value):.2f}"))
    return rows


def mirror_months(content: bytes) -> dict[str, float]:
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
    return {row["Date"][:7]: float(row["Price"]) for row in reader}


def compare_wti(mirror: dict[str, float], eia: dict[str, float]) -> list[str]:
    """Refuse a mirror that differs from EIA in any month or lacks one.

    The bulk file prints a few old months with one decimal (August 2021 is 67.7
    there and 67.73 in EIA's own workbook, read 2026-12-18). Such a month passes
    only before COMPARE_FROM and only if the mirror rounds to EIA's figure; the
    months are returned so that the note can list them.
    """
    if mirror.keys() != eia.keys():
        months = sorted(mirror.keys() ^ eia.keys())
        raise ValueError(f"WTI mirror and EIA cover different months: {months[:6]}")
    differing = [m for m in sorted(mirror) if abs(mirror[m] - eia[m]) > 0.005]
    rounded = [
        m
        for m in differing
        if m < COMPARE_FROM
        and eia[m] == round(eia[m], 1)
        and abs(mirror[m] - eia[m]) <= 0.05 + 1e-9
    ]
    refused = [m for m in differing if m not in rounded]
    if refused:
        raise ValueError(f"WTI mirror differs from EIA in {refused[:6]}")
    return rounded


def wti_metadata(
    previous: dict[str, Any],
    mirror: bytes,
    committed: bytes,
    eia: dict[str, float],
    evidence: dict[str, Any],
) -> dict[str, Any]:
    """Update the retrieval evidence; terms keep their own retrieval dates."""
    months = {m: eia[m] for m in sorted(eia) if m >= COMPARE_FROM}
    rows = list(csv.reader(io.StringIO(mirror.decode("utf-8"), newline="")))
    parsed = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
    snapshot = {
        "retrieved_at_utc": evidence["mirror_retrieved_at_utc"],
        "sha256": _sha(mirror),
        "size_bytes": len(mirror),
        "status": 200,
        "url": wti_prices.EIA_GITHUB_CSV_URL,
    }
    updated = {
        key: value
        for key, value in previous.items()
        # These describe the earlier download only.
        if key not in {"eia_listing", "pinned_commit_verification", "upstream_commit"}
    }
    updated.update(
        mirror_snapshot=snapshot,
        live_fetcher_evidence=dict(snapshot),
        eia_observations_usd_per_barrel=months,
        comparison_criterion=(
            "Price agreement to the cent for every month from "
            f"{min(eia)} through {max(eia)}, except months that the EIA bulk "
            "file prints with one decimal"
        ),
        months_rounded_in_eia_bulk_file=evidence["rounded_months"],
        eia_download={
            "retention": "Local research evidence only; not committed",
            "retrieved_at_utc": evidence["eia_retrieved_at_utc"],
            "series_id": WTI_SERIES,
            "series_last_updated": evidence["series_last_updated"],
            "sha256": evidence["eia_sha256"],
            "size_bytes": evidence["eia_size_bytes"],
            "status": 200,
            "url": f"{BULK_BASE_URL}/PET.zip",
        },
        line_ending_normalisation={
            "cr_bytes_removed": len(mirror) - len(committed),
            "retrieved_parsed_values_sha256": _sha(parsed.encode("utf-8")),
        },
    )
    return updated


def note_metadata(note: str) -> dict[str, Any]:
    metadata: dict[str, Any] = json.loads(
        note.split("```json\n", 1)[1].split("\n```", 1)[0]
    )
    return metadata


def price_metadata(rows: list[tuple[str, str, str]], evidence: dict[str, Any]) -> dict:
    latest = {f: max(p for g, p, _ in rows if g == f) for f in PRICE_SERIES}
    return {
        "module": "oil_price",
        "last_refresh": evidence["eia_retrieved_at_utc"][:10],
        "record_count": len(rows),
        "source_authority": "U.S. Energy Information Administration",
        "source_url": f"{BULK_BASE_URL}/PET.zip",
        "source_sha256": evidence["eia_sha256"],
        "source_size_bytes": evidence["eia_size_bytes"],
        "retrieved_at_utc": evidence["eia_retrieved_at_utc"],
        "series": PRICE_SERIES,
        "latest_period": latest,
        "units": "USD per barrel, nominal",
        "format": "csv",
        "files": [PRICE_TABLE.name],
        "sha256": _sha(table_bytes(rows)),
        "historical_files": {
            "F000000__3a.xls": "EIA workbook kept as received; annual, to 2024",
            "F000000__3m.xls": "Edited copy used by archived code; to January 2025",
        },
        "refresh_command": "python scripts/eia/refresh_prices.py --raw-dir DIR",
    }


def table_bytes(rows: list[tuple[str, str, str]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("frequency", "period", "usd_per_bbl"))
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def refresh(raw_dir: Path) -> dict[str, Any]:
    if raw_dir.resolve().is_relative_to(ROOT):
        raise ValueError("Choose a raw directory outside the checkout")
    raw_dir.mkdir(parents=True, exist_ok=True)
    archive = download_bulk("PET", raw_dir)
    content = archive.read_bytes()
    evidence = {
        "eia_retrieved_at_utc": _now(),
        "eia_sha256": _sha(content),
        "eia_size_bytes": len(content),
    }
    series = read_series(archive, {WTI_SERIES, *PRICE_SERIES.values()})
    evidence["series_last_updated"] = series[WTI_SERIES].get("last_updated")
    eia = {iso_period(p): float(v) for p, v in series[WTI_SERIES]["data"]}

    mirror = wti_prices._download_wti_csv()
    evidence["mirror_retrieved_at_utc"] = _now()
    (raw_dir / "wti-monthly.csv").write_bytes(mirror)
    evidence["rounded_months"] = compare_wti(mirror_months(mirror), eia)
    committed = mirror.replace(b"\r\n", b"\n")
    previous = note_metadata(WTI_NOTE.read_text(encoding="utf-8"))
    metadata = wti_metadata(previous, mirror, committed, eia, evidence)
    note = wti_prices.emit_wti_provenance(committed, metadata)
    rows = price_rows(series)
    record = price_metadata(rows, evidence)

    # Nothing is written until both tables have been checked.
    WTI.write_bytes(committed)
    WTI_NOTE.write_bytes(note.encode("utf-8"))
    PRICE_TABLE.write_bytes(table_bytes(rows))
    (PRICE_DIR / "_metadata.json").write_bytes(
        (json.dumps(record, indent=2) + "\n").encode("utf-8")
    )
    return {
        "wti_latest": max(eia),
        "wti_months_rounded_by_eia": evidence["rounded_months"],
        "wti_retrieved_sha256": metadata["mirror_snapshot"]["sha256"],
        "wti_retrieved_size_bytes": len(mirror),
        "first_purchase_latest": record["latest_period"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(refresh(args.raw_dir), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
