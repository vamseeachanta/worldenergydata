#!/usr/bin/env python3
"""Write the bundled snapshot for the bsee_lease_history MCP tool.

Reads one retrieval run written by ``fetch_boem_lease_archives`` (the four BOEM
archives plus ``manifest.json``), checks each archive against the manifest, and
writes every member the tool reads, bytes unchanged, as ``<Archive>/<member>.txt``
(the layout ``BoemLeaseSource`` reads) with ``lease_history_snapshot.json``:
per-member sha256, size and row count, archive addresses, retrieval date, terms.
The sidecar keeps the platform newline (``os.linesep``), as ``Path.write_text``
wrote it before #2621. No network access.

The manifest is read once only to name the archives; then the manifest and
those archives are read once more, together, before any parsing
(``build_artifacts``, issue #1048), and every value comes from that frozen
copy, which must name the same archives. Each archive digest and size is
matched to the manifest before the archive is opened. The members and the sidecar are staged,
the inputs are re-hashed, and only then is everything published together. On
any failure the previous outputs stay unchanged.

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


def _archive_files(manifest: dict[str, Any]) -> dict[str, str]:
    """Archive name to file name, for the archives the tool reads."""
    names = sorted({member.split("/", 1)[0] for member in MEMBER_COLUMNS})
    return {name: manifest["archives"][name]["file"] for name in names}


def build(run: Path, output_dir: Path) -> dict[str, Any]:
    run, output_dir = Path(run), Path(output_dir)
    # This read only names the archives to freeze; every value used below
    # comes from the frozen manifest, which must name the same files.
    named = _archive_files(json.loads((run / "manifest.json").read_text("utf-8")))
    inputs = {"manifest.json": run / "manifest.json"}
    inputs.update({f"archive:{a}": run / f for a, f in named.items()})
    outputs = (*MEMBER_COLUMNS, SNAPSHOT_SIDECAR)
    result: dict[str, Any] = {}

    def render(frozen, stage) -> None:
        manifest = json.loads(frozen.bytes["manifest.json"].decode("utf-8"))
        if _archive_files(manifest) != named:
            raise ValueError("manifest.json changed its archive files during the build")
        archives: dict[str, Any] = {}
        members: dict[str, Any] = {}
        for member in MEMBER_COLUMNS:
            archive, _ = member.split("/", 1)
            entry = manifest["archives"][archive]
            body = frozen.bytes[f"archive:{archive}"]
            digest = frozen.sha256[f"archive:{archive}"]
            if archive not in archives:
                if digest != entry["sha256"]:
                    raise ValueError(
                        f"{entry['file']} digest differs from manifest.json"
                    )
                if len(body) != entry["size_bytes"]:
                    raise ValueError(
                        f"{entry['file']} size {len(body)} differs from "
                        f"manifest.json ({entry['size_bytes']})"
                    )
                archives[archive] = {
                    "address": entry["source_url"],
                    "sha256": digest,
                    "size_bytes": len(body),
                }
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
