#!/usr/bin/env python3
"""Write the bundled snapshot for the bsee_well_status MCP tool.

Reads a retained BSEE borehole archive (5010delimit.zip), checks it against the
committed source manifest, and writes ``well_status.csv`` (selected source cells,
values unchanged) and ``well_status.json`` (sha256, row count, source address,
retrieval date and terms). No network access.

The archive and the manifest are read once, before any parsing
(``freeze_inputs``, issue #1048). The archive digest is matched to the manifest
before the archive is opened, both outputs are rendered from the frozen bytes
into a private stage, the inputs are re-hashed, and only then are the two files
published together. On any failure the previous outputs stay unchanged.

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
from worldenergydata.common.artifact_snapshot import build_artifacts, publish_artifacts

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "data/modules/bsee/borehole_status/source_manifest.json"
LICENCE = (
    "US Government work (BSEE, US Department of the Interior); "
    "17 U.S.C. 105. BSEE terms: "
)


OUTPUTS = ("well_status.csv", "well_status.json")


def source_record(
    digest: str, manifest_raw: bytes, archive_name: str, manifest_name: str
) -> dict[str, Any]:
    """Match the archive digest to its entry in the committed source manifest."""
    manifest = json.loads(manifest_raw.decode("utf-8"))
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
        f"{archive_name} sha256 {digest} is not in {manifest_name}; "
        "record the retrieval with scripts/bsee/fetch_borehole_status.py first"
    )


def build(archive: Path, manifest: Path, output_dir: Path) -> dict[str, Any]:
    inputs = {"archive": Path(archive), "manifest": Path(manifest)}
    result: dict[str, Any] = {}

    def render(frozen, stage) -> None:
        # The digest is checked against the manifest before the archive is opened.
        source = source_record(
            frozen.sha256["archive"],
            frozen.bytes["manifest"],
            Path(archive).name,
            Path(manifest).name,
        )
        rows = load_archive(io.BytesIO(frozen.bytes["archive"]))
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
            "source": source,
        }
        stage.write("well_status.csv", raw)
        stage.write(
            "well_status.json",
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
    print(f"{sidecar['rows']} rows, sha256 {sidecar['csv_sha256']}")


if __name__ == "__main__":
    main()
