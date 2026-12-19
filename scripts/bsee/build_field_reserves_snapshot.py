#!/usr/bin/env python3
"""Write the bundled snapshot for the bsee_field_reserves MCP tool.

Reads a retained BOEM ``<vintage> Hist.zip``, checks its sha256 against the
committed FieldReserves manifest, types it with ``load_history``, and writes
``field_reserves_history.csv`` (the typed history columns, values unchanged,
sorted by field and year) and ``field_reserves_history.json`` (sha256, rows,
source address, retrieval date, terms). No network access.

    uv run python scripts/bsee/build_field_reserves_snapshot.py \
        --archive "<cache>/2024 Hist.zip" --output-dir <snapshot directory>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from worldenergydata.bsee.fieldreserves_fetch import FILES, VINTAGE
from worldenergydata.bsee.fieldreserves_loader import (
    FIELD_RESERVES_INPUT_SCHEMA,
    FIELD_RESERVES_TOOL,
    HISTORY_MEMBER,
    SNAPSHOT_COLUMNS,
    SNAPSHOT_CSV,
    SNAPSHOT_SIDECAR,
    load_history,
    write_field_reserves_snapshot,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "data/modules/bsee/fieldreserves/manifest.json"
LICENCE = (
    "US Government work (BOEM, US Department of the Interior); 17 U.S.C. 105. "
    "The source states no licence. Terms: "
)


def source_record(archive: bytes, manifest_path: Path) -> dict[str, Any]:
    digest = hashlib.sha256(archive).hexdigest()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for record in manifest["records"]:
        if record["sha256"] == digest:
            return {
                "dataset": f"BOEM Reserve History for Fields, GOA OCS Region, "
                f"December 31, {VINTAGE}",
                "address": record["source_url"],
                "member": HISTORY_MEMBER,
                "retrieved_utc": record["retrieved_utc"],
                "archive_sha256": digest,
                "licence": LICENCE + manifest["terms_quote"],
                "terms_url": manifest["terms_url"],
            }
    raise ValueError(f"Archive sha256 {digest} is not in {manifest_path.name}")


def build(archive_path: Path, manifest: Path, output_dir: Path) -> dict[str, Any]:
    archive = archive_path.read_bytes()
    source = source_record(archive, manifest)
    history = load_history(archive, retrieved_utc=source["retrieved_utc"])
    pattern = FIELD_RESERVES_INPUT_SCHEMA["properties"]["field"]["pattern"]
    odd = sorted(
        c for c in set(history["FIELD_NAME_CODE"]) if not re.fullmatch(pattern, c)
    )
    if odd:
        raise ValueError(f"Field codes outside the input pattern: {odd[:10]}")
    raw = write_field_reserves_snapshot(history)
    sidecar = {
        "tool": FIELD_RESERVES_TOOL,
        "csv": SNAPSHOT_CSV,
        "csv_sha256": hashlib.sha256(raw).hexdigest(),
        "rows": len(history),
        "fields": int(history["FIELD_NAME_CODE"].nunique()),
        "columns": SNAPSHOT_COLUMNS,
        "archive_file": FILES[1],
        "transformation": "History sheet typed by load_history; values unchanged.",
        "source": source,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / SNAPSHOT_CSV).write_bytes(raw)
    (output_dir / SNAPSHOT_SIDECAR).write_text(
        json.dumps(sidecar, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return sidecar


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    sidecar = build(args.archive, args.manifest, args.output_dir)
    print(f"{sidecar['rows']} rows, {sidecar['fields']} fields")


if __name__ == "__main__":
    main()
