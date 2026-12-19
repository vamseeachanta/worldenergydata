#!/usr/bin/env python3
"""Write curated/floating_rig_cited_specs.csv from the committed spec-sheet extractions.

Usage:
    python scripts/vessel_fleet/build_floating_rig_cited_specs.py [--check]

``--check`` exits 1 when the committed CSV differs from a fresh build.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "packages/worldenergydata-vessel_fleet/src"))


def main() -> int:
    from worldenergydata.vessel_fleet import cited_specs

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="Compare only")
    args = parser.parse_args()

    table = cited_specs.build()
    cited_specs.validate(table)
    text = table.to_csv(index=False, lineterminator="\n")
    if args.check:
        current = (
            cited_specs.OUTPUT.read_text(encoding="utf-8")
            if cited_specs.OUTPUT.exists()
            else ""
        )
        if current != text:
            print(f"{cited_specs.OUTPUT.name} is out of date; run without --check")
            return 1
        print(f"{cited_specs.OUTPUT.name} is current ({len(table)} rows)")
        return 0
    cited_specs.OUTPUT.write_text(text, encoding="utf-8")
    print(f"wrote {len(table)} rows, {table['HULL_NAME'].nunique()} hulls")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
