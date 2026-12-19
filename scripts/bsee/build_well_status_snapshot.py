#!/usr/bin/env python3
"""Write the bundled snapshot for the bsee_well_status MCP tool.

Reads a retained BSEE borehole archive (5010delimit.zip), checks it against the
committed source manifest, and writes ``well_status.csv`` (selected source cells,
values unchanged) and ``well_status.json`` (sha256, row count, source address,
retrieval date and terms). No network access.

    uv run python scripts/bsee/build_well_status_snapshot.py \
        --archive "$BSEE_BOREHOLE_RAW_DIR/5010delimit.zip" \
        --output-dir data/modules/bsee/well_status
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
from typing import Any

from worldenergydata.bsee.borehole_status import (
    LAYOUT_URL,
    SNAPSHOT_COLUMNS,
    STATUS_URL,
    WELL_STATUS_TOOL,
    write_well_status_snapshot,
)
from worldenergydata.bsee.borehole_status_fetch import load_archive

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "data/modules/bsee/borehole_status/source_manifest.json"
LICENCE = (
    "US Government work (BSEE, US Department of the Interior); "
    "17 U.S.C. 105. BSEE terms: "
)


def source_record(archive: Path, manifest_path: Path) -> dict[str, Any]:
    """Match the archive digest to its entry in the committed source manifest."""
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        if entry["file"] == "5010delimit.zip" and entry["sha256"] == digest:
            return {
                "dataset": "BSEE Borehole raw data (5010.txt)",
                "address": entry["source_url"],
                "retrieved_utc": entry["retrieved_at_utc"],
                "archive_sha256": digest,
                "licence": LICENCE + entry["terms"],
                "terms_url": entry["terms_url"],
                "layout_url": LAYOUT_URL,
                "status_definitions_url": STATUS_URL,
            }
    raise ValueError(
        f"{archive.name} sha256 {digest} is not in {manifest_path.name}; "
        "record the retrieval with scripts/bsee/fetch_borehole_status.py first"
    )


def build(archive: Path, manifest: Path, output_dir: Path) -> dict[str, Any]:
    rows = load_archive(archive)
    stream = io.StringIO()
    count = write_well_status_snapshot(rows, stream)
    raw = stream.getvalue().encode("utf-8")
    sidecar = {
        "tool": WELL_STATUS_TOOL,
        "csv": "well_status.csv",
        "csv_sha256": hashlib.sha256(raw).hexdigest(),
        "rows": count,
        "columns": list(SNAPSHOT_COLUMNS),
        "transformation": (
            "Selected source cells of every 5010.txt row, whitespace trimmed, "
            "sorted by API number. No values modified."
        ),
        "source": source_record(archive, manifest),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "well_status.csv").write_bytes(raw)
    with (output_dir / "well_status.json").open(
        "w", encoding="utf-8", newline="\n"
    ) as f:
        f.write(json.dumps(sidecar, indent=2, sort_keys=True) + "\n")
    return sidecar


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    sidecar = build(args.archive, args.manifest, args.output_dir)
    print(f"{sidecar['rows']} rows, sha256 {sidecar['csv_sha256']}")


if __name__ == "__main__":
    main()
