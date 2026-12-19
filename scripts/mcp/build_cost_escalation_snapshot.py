#!/usr/bin/env python3
"""Write the bundled public-only snapshot for the ``cost_escalation_factor`` tool.

Outputs, offline and deterministic (no network, no generation timestamp):

* ``cost_escalation_ppi_snapshot.csv``: the held rows of the two public BLS PPI
  series only (``index_ppi_machinery``, ``index_ppi_drilling``), all columns
  verbatim. No UCCI or other component rows.
* ``cost_escalation_ppi_snapshot.json``: sidecar with SHA-256 of the CSV,
  source addresses, retrieval dates, coverage and licence.

Optionally ``--fixture PATH`` regenerates the parity fixture
(``tests/fixtures/mcp/cost_escalation_factor.json``) from the real tool.

Usage::

    uv run python scripts/mcp/build_cost_escalation_snapshot.py --output-dir <dir>
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Sequence

from worldenergydata.cost.escalation_mcp import (
    DATASET,
    LICENCE,
    PUBLIC_COMPONENTS,
    TOOL_NAME,
    TOOL_VERSION,
    coverage,
    mcp_tool,
    public_rows,
    public_rows_csv,
    series_sources,
)

ROOT = Path(__file__).resolve().parents[2]
CSV_NAME = "cost_escalation_ppi_snapshot.csv"
SIDECAR_NAME = "cost_escalation_ppi_snapshot.json"
FIXTURE_INPUT = {"amount_usd": 1000000.0, "base_year": 2010, "target_year": 2020}


def _dump(value: object) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def build_snapshot(source: Path, output_dir: Path) -> tuple[Path, Path]:
    """Write the public-only CSV and its JSON sidecar; return both paths."""
    text = public_rows_csv(source)
    if "ucci" in text.lower():
        raise ValueError("refusing to bundle: snapshot text mentions UCCI")
    _, rows = public_rows(source)
    first, last = coverage(rows)
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / CSV_NAME
    csv_path.write_bytes(text.encode("utf-8"))
    sidecar = dict(
        schema="cost_escalation_ppi_snapshot.v1",
        tool=TOOL_NAME,
        tool_version=TOOL_VERSION,
        csv=CSV_NAME,
        csv_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        rows=len(rows),
        components=list(PUBLIC_COMPONENTS),
        coverage=dict(first_year=first, last_year=last),
        derived_from=DATASET.as_posix(),
        series=series_sources(rows),
        licence=LICENCE,
    )
    sidecar_path = output_dir / SIDECAR_NAME
    sidecar_path.write_text(_dump(sidecar), encoding="utf-8", newline="\n")
    return csv_path, sidecar_path


def build_fixture(source: Path, fixture: Path) -> Path:
    """Write ``{"tool","input","expected_output"}`` from the real tool output."""
    fixture.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(
        tool=TOOL_NAME,
        input=FIXTURE_INPUT,
        expected_output=mcp_tool(dict(FIXTURE_INPUT), data_path=source),
    )
    fixture.write_text(_dump(payload), encoding="utf-8", newline="\n")
    return fixture


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=ROOT / DATASET)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--fixture", type=Path, help="also regenerate the parity fixture"
    )
    args = parser.parse_args(argv)
    for path in build_snapshot(args.source, args.output_dir):
        print(path)
    if args.fixture is not None:
        print(build_fixture(args.source, args.fixture))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
