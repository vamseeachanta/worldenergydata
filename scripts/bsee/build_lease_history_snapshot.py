#!/usr/bin/env python3
"""Write the bundled snapshot for the bsee_lease_history MCP tool.

Reads one retrieval run written by ``fetch_boem_lease_archives`` (the four BOEM
archives plus ``manifest.json``), checks each archive against the manifest, and
writes every member the tool reads, bytes unchanged, as ``<Archive>/<member>.txt``
(the layout ``BoemLeaseSource`` reads) with ``lease_history_snapshot.json``:
per-member sha256, size and row count, archive addresses, retrieval date, terms.
The sidecar keeps the platform newline (``os.linesep``), as ``Path.write_text``
wrote it before #2621. No network access.

The retrieval layout identifies every input before parsing. The manifest and
all archives are frozen together (issue #1048). Every archive digest and size
must match the frozen manifest before the first ZIP is opened. Members and the
sidecar are staged, the inputs are re-hashed, and only then is everything
published together. On failure the previous outputs stay unchanged.

    uv run python scripts/bsee/build_lease_history_snapshot.py \
        --run <retrieval run folder> --output-dir <snapshot directory>
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import zipfile
from pathlib import Path
from typing import Any

from worldenergydata.bsee.boem_lease_history import (
    LEASE_HISTORY_TOOL,
    MEMBER_COLUMNS,
    SNAPSHOT_SIDECAR,
    read_member,
)
from worldenergydata.common.artifact_snapshot import build_artifacts, publish_artifacts

LICENCE = (
    "US Government work (BOEM, US Department of the Interior); 17 U.S.C. 105. "
    "Credit: Source: Bureau of Ocean Energy Management (BOEM). See terms_urls."
)


def build(run: Path, output_dir: Path) -> dict[str, Any]:
    run, output_dir = Path(run), Path(output_dir)
    # fetch_boem_lease_archives writes <archive>.zip for each required archive.
    names = sorted({member.split("/", 1)[0] for member in MEMBER_COLUMNS})
    inputs = {"manifest.json": run / "manifest.json"}
    inputs.update({f"archive:{name}": run / f"{name}.zip" for name in names})
    outputs = (*MEMBER_COLUMNS, SNAPSHOT_SIDECAR)
    result: dict[str, Any] = {}

    def render(frozen, stage) -> None:
        manifest = json.loads(frozen.bytes["manifest.json"].decode("utf-8"))
        archives: dict[str, Any] = {}
        for archive in names:
            entry = manifest["archives"][archive]
            key = f"archive:{archive}"
            if entry["file"] != f"{archive}.zip":
                raise ValueError(f"unexpected archive file for {archive}")
            if frozen.sha256[key] != entry["sha256"]:
                raise ValueError(f"{entry['file']} digest differs from manifest.json")
            if frozen.size[key] != entry["size_bytes"]:
                raise ValueError(f"{entry['file']} size differs from manifest.json")
            archives[archive] = {
                "address": entry["source_url"],
                "sha256": frozen.sha256[key],
                "size_bytes": frozen.size[key],
            }

        members: dict[str, Any] = {}
        for member in MEMBER_COLUMNS:
            archive, _ = member.split("/", 1)
            entry = manifest["archives"][archive]
            body = frozen.bytes[f"archive:{archive}"]
            expected = entry["members"][member]
            with zipfile.ZipFile(io.BytesIO(body)) as bundle:
                raw = bundle.read(expected["zip_entry"])
            if hashlib.sha256(raw).hexdigest() != expected["sha256"]:
                raise ValueError(f"{member} digest differs from manifest.json")
            rows = sum(1 for _ in read_member(member, raw))
            stage.write(member, raw)
            members[member] = {
                "sha256": expected["sha256"],
                "size_bytes": len(raw),
                "data_rows": rows,
                "archive": archive,
            }
        sidecar = {
            "tool": LEASE_HISTORY_TOOL,
            "transformation": "Members copied from the archives; bytes unchanged.",
            "members": members,
            "source": {
                "dataset": "BOEM lease owner, serial register, lease area block and "
                "deepwater qualified field raw files",
                "archives": archives,
                "retrieved_utc": manifest["retrieved_utc"],
                "licence": LICENCE,
                "terms_urls": manifest["terms_urls"],
            },
        }
        text = json.dumps(sidecar, indent=2, sort_keys=True) + "\n"
        # Same bytes as the former Path.write_text: newline -> os.linesep.
        stage.write(SNAPSHOT_SIDECAR, text.replace("\n", os.linesep).encode("utf-8"))
        result.update(sidecar)

    snapshot = build_artifacts(inputs, outputs, render)
    publish_artifacts(snapshot, {name: output_dir / name for name in outputs})
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    sidecar = build(args.run, args.output_dir)
    total = sum(m["size_bytes"] for m in sidecar["members"].values())
    print(f"{len(sidecar['members'])} members, {total} bytes")


if __name__ == "__main__":
    main()
