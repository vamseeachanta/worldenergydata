#!/usr/bin/env python3
"""Write the bundled snapshot for the bsee_lease_history MCP tool.

Reads one retrieval run written by ``fetch_boem_lease_archives`` (the four BOEM
archives plus ``manifest.json``), checks each archive against the manifest, and
writes every member the tool reads, bytes unchanged, as ``<Archive>/<member>.txt``
(the layout ``BoemLeaseSource`` reads) with ``lease_history_snapshot.json``:
per-member sha256, size and row count, archive addresses, retrieval date, terms.
No network access.

    uv run python scripts/bsee/build_lease_history_snapshot.py \
        --run <retrieval run folder> --output-dir <snapshot directory>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

from worldenergydata.bsee.boem_lease_history import (
    LEASE_HISTORY_TOOL,
    MEMBER_COLUMNS,
    SNAPSHOT_SIDECAR,
    read_member,
)

LICENCE = (
    "US Government work (BOEM, US Department of the Interior); 17 U.S.C. 105. "
    "Credit: Source: Bureau of Ocean Energy Management (BOEM). See terms_urls."
)


def build(run: Path, output_dir: Path) -> dict[str, Any]:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    archives: dict[str, Any] = {}
    members: dict[str, Any] = {}
    payloads: dict[str, bytes] = {}
    for member in MEMBER_COLUMNS:
        archive, _ = member.split("/", 1)
        entry = manifest["archives"][archive]
        path = run / entry["file"]
        if archive not in archives:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != entry["sha256"]:
                raise ValueError(f"{entry['file']} digest differs from manifest.json")
            archives[archive] = {
                "address": entry["source_url"],
                "sha256": digest,
                "size_bytes": entry["size_bytes"],
            }
        expected = entry["members"][member]
        with zipfile.ZipFile(path) as bundle:
            raw = bundle.read(expected["zip_entry"])
        if hashlib.sha256(raw).hexdigest() != expected["sha256"]:
            raise ValueError(f"{member} digest differs from manifest.json")
        rows = sum(1 for _ in read_member(member, raw))
        payloads[member] = raw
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
    for member, raw in payloads.items():
        target = output_dir / member
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    (output_dir / SNAPSHOT_SIDECAR).write_text(
        json.dumps(sidecar, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return sidecar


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
