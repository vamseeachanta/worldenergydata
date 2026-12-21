#!/usr/bin/env python3
"""Apply the sourced corrections to the drilling-rig table and list what is left.

Writes ``curated/drilling_rigs.parquet`` and re-exports the CSV. Running it twice
changes nothing. ``--check`` reports without writing and exits 1 if out of date.

Usage:
    python scripts/vessel_fleet/apply_rig_corrections.py [--check]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from worldenergydata import vessel_fleet
from worldenergydata.vessel_fleet.quality import rig_consistency
from worldenergydata.vessel_fleet.storage.parquet import ParquetStore


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="Report only")
    args = parser.parse_args()
    curated = Path(vessel_fleet.__file__).resolve().parent / "_data" / "curated"
    before = pd.read_parquet(curated / "drilling_rigs.parquet")
    after = rig_consistency.apply_corrections(before)
    changed = not after.equals(before)
    print("Table is " + ("out of date" if changed else "up to date"))
    print(rig_consistency.rig_findings(after).to_string(index=False))
    if args.check:
        return int(changed)
    if changed:
        after.to_parquet(
            curated / "drilling_rigs.parquet", engine="pyarrow", index=False
        )
        ParquetStore(base_dir=curated).export_csv(
            "drilling_rigs.parquet", "drilling_rigs.csv"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
