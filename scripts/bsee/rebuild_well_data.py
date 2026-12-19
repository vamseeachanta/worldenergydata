# ABOUTME: Rebuild data/modules/bsee/current/wells/well_data.csv from BSEE's borehole file.
# ABOUTME: One row per well number, BSEE's own columns, plus a manifest with address, date and digest.
"""Rebuild the ``current/wells/well_data.csv`` table from BSEE's borehole file.

Usage::

    uv run python scripts/bsee/rebuild_well_data.py            # download, then rebuild
    uv run python scripts/bsee/rebuild_well_data.py --zip BoreholeRawData.zip

The source is ``mv_boreholes_all.txt`` inside BoreholeRawData.zip, published by
BSEE (US federal government work). With ``--zip`` the retrieval time is the file's modification time. Rows are copied as published: no value is
filled, converted or dropped. The run stops if the file has no rows, if a
well number is empty or repeated, or if an expected column is missing.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SOURCE_URL = "https://www.data.bsee.gov/Well/Files/BoreholeRawData.zip"
MEMBER = "BoreholeRawData/mv_boreholes_all.txt"
KEY = "API_WELL_NUMBER"
REQUIRED = [
    KEY,
    "WELL_NAME",
    "WELL_NAME_SUFFIX",
    "COMPANY_NAME",
    "WELL_SPUD_DATE",
    "BH_TOTAL_MD",
    "WELL_BORE_TVD",
    "BOREHOLE_STAT_DT",
    "BOREHOLE_STAT_CD",
    "WATER_DEPTH",
    "SURF_LATITUDE",
    "SURF_LONGITUDE",
    "BOTM_LATITUDE",
    "BOTM_LONGITUDE",
]
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "data/modules/bsee/current/wells"


def rebuild(payload: bytes) -> tuple[bytes, int, list[str]]:
    """Return the CSV bytes, the row count and the columns of the borehole file."""
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        text = archive.read(MEMBER).decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if header is None:
        raise ValueError("borehole file is empty")
    missing = [name for name in REQUIRED if name not in header]
    if missing:
        raise ValueError(f"borehole file lacks columns: {missing}")
    key = header.index(KEY)
    seen: set[str] = set()
    rows = []
    for row in reader:
        if len(row) != len(header):
            raise ValueError(f"row {len(rows) + 2} has {len(row)} fields")
        well = row[key].strip()
        if not well:
            raise ValueError(f"row {len(rows) + 2} has no well number")
        if well in seen:
            raise ValueError(f"well number {well} appears twice")
        seen.add(well)
        rows.append(row)
    if not rows:
        raise ValueError("borehole file has no rows")
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8"), len(rows), header


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, help="use a downloaded BoreholeRawData.zip")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    if args.zip:
        payload = args.zip.read_bytes()
        stamp = datetime.fromtimestamp(args.zip.stat().st_mtime, timezone.utc)
    else:
        import httpx

        response = httpx.get(SOURCE_URL, timeout=300, follow_redirects=False)
        response.raise_for_status()
        payload = response.content
        stamp = datetime.now(timezone.utc)
    retrieved = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        data, count, header = rebuild(payload)
    except (ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f"rebuild refused: {exc}", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "well_data.csv").write_bytes(data)
    manifest = {
        "table": "well_data.csv",
        "source_url": SOURCE_URL,
        "source_member": MEMBER,
        "retrieved_utc": retrieved,
        "source_zip_sha256": hashlib.sha256(payload).hexdigest(),
        "table_sha256": hashlib.sha256(data).hexdigest(),
        "rows": count,
        "key": KEY,
        "columns": header,
        "licence": "US federal government work",
    }
    (args.out / "well_data.manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"well_data.csv: {count} rows, {len(header)} columns")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
