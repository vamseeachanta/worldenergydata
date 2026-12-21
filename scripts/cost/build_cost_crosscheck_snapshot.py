#!/usr/bin/env python3
"""Write the cost_scope_crosscheck data snapshot (CSVs plus snapshot.json sidecar).

The sidecar records each file's SHA-256, row count, source addresses, retrieval
dates (from ACCESSED_DATE or the reference-series manifest; never invented) and
licence notes. The cost index table is filtered to the public BLS PPI rows the
tool uses. No network access.

    uv run python scripts/cost/build_cost_crosscheck_snapshot.py OUT_DIR
    uv run python scripts/cost/build_cost_crosscheck_snapshot.py OUT_DIR \
        --fixture tests/fixtures/mcp/cost_scope_crosscheck.json

``--fixture`` also regenerates the MCP parity fixture from the real function on
``examples/cost_crosscheck_invented_scope.json``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from worldenergydata.cost.scope_crosscheck_mcp import (
    TOOL_NAME,
    build_snapshot,
    mcp_tool,
)

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = Path("examples/cost_crosscheck_invented_scope.json")


def write_fixture(path: Path, root: Path) -> dict:
    payload = json.loads((root / EXAMPLE).read_text(encoding="utf-8"))
    fixture = {
        "tool": TOOL_NAME,
        "input": payload,
        "expected_output": mcp_tool(payload, root=root),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(fixture, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return fixture


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "out_dir", type=Path, help="directory to write the snapshot into"
    )
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root")
    parser.add_argument(
        "--fixture", type=Path, help="also write the MCP parity fixture here"
    )
    args = parser.parse_args(argv)
    sidecar = build_snapshot(args.out_dir, args.root)
    print(f"wrote {len(sidecar['files'])} files and snapshot.json to {args.out_dir}")
    if args.fixture:
        write_fixture(args.fixture, args.root)
        print(f"wrote {args.fixture}")


if __name__ == "__main__":
    main()
