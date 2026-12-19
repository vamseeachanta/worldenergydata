"""Write the bundled snapshot for the ``bsee_lease_history`` MCP tool (#2379).

Reads the BOEM raw lease files already on disk (a run folder written by
``fetch_boem_lease_archives`` or extracted members) and writes
``bsee_lease_history.csv``, ``bsee_lease_history_blocks.csv`` and the sidecar
``bsee_lease_history.json`` (SHA-256, BOEM source addresses, retrieval dates).
No network access.

    uv run python scripts/mcp/build_bsee_lease_history_snapshot.py \
        [--source RAW_DIR] [--output OUT_DIR]

Defaults: the latest run under ``<data root>/modules/bsee/boem_lease_raw`` and
``<data root>/modules/bsee/boem_lease_history_snapshot`` (both ignored by git).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, help="BOEM raw lease folder")
    parser.add_argument("--output", type=Path, help="Snapshot output folder")
    args = parser.parse_args(argv)

    from worldenergydata.bsee.boem_lease_history_mcp import (
        build_snapshot,
        default_source,
    )

    source = args.source
    if source is None:
        from worldenergydata.bsee.boem_lease_fetch import latest_run
        from worldenergydata.common.data_resolver import get_data_root

        source = latest_run(get_data_root() / "modules" / "bsee" / "boem_lease_raw")
    output = args.output or default_source()
    sidecar = build_snapshot(source, output)
    print(json.dumps(sidecar["outputs"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
