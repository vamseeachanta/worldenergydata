#!/usr/bin/env python3
"""Write the bundled snapshot for the bsee_field_reserves MCP tool.

Reads a retained BOEM ``<vintage> Hist.zip``, checks its sha256 against the
committed FieldReserves manifest, types it with ``load_history``, and writes
``field_reserves_history.csv`` (the typed history columns, values unchanged,
sorted by field and year) and ``field_reserves_history.json`` (sha256, rows,
source address, retrieval date, terms). No network access.

The archive and the manifest are read once, before any parsing
(``freeze_inputs``, issue #1048). Both outputs are rendered from the frozen
bytes into a private stage, the inputs are re-hashed, and only then are the two
files published together. On any failure the previous outputs stay unchanged.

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
from worldenergydata.common.artifact_snapshot import build_artifacts, publish_artifacts

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "data/modules/bsee/fieldreserves/manifest.json"
LICENCE = (
    "US Government work (BOEM, US Department of the Interior); 17 U.S.C. 105. "
    "The source states no licence. Terms: "
)


OUTPUTS = (SNAPSHOT_CSV, SNAPSHOT_SIDECAR)


def source_record(
    digest: str, manifest_raw: bytes, manifest_name: str
) -> dict[str, Any]:
    manifest = json.loads(manifest_raw.decode("utf-8"))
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
    raise ValueError(f"Archive sha256 {digest} is not in {manifest_name}")


def build(archive_path: Path, manifest: Path, output_dir: Path) -> dict[str, Any]:
    inputs = {"archive": Path(archive_path), "manifest": Path(manifest)}
    result: dict[str, Any] = {}

    def render(frozen, stage) -> None:
        # The digest is checked against the manifest before the archive is parsed.
        source = source_record(
            frozen.sha256["archive"], frozen.bytes["manifest"], Path(manifest).name
        )
        history = load_history(
            frozen.bytes["archive"], retrieved_utc=source["retrieved_utc"]
        )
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
        stage.write(SNAPSHOT_CSV, raw)
        stage.write(
            SNAPSHOT_SIDECAR,
            (json.dumps(sidecar, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )
        result.update(sidecar)

    snapshot = build_artifacts(inputs, OUTPUTS, render)
    output_dir = Path(output_dir)
    publish_artifacts(snapshot, {name: output_dir / name for name in OUTPUTS})
    return result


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
