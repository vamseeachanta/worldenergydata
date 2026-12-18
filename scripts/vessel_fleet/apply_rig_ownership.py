#!/usr/bin/env python3
"""Bring OWNER in the curated drilling-rig table up to date.

Applies ``vessel_fleet/data/rig_ownership_events.yml`` to
``curated/drilling_rigs.parquet`` and re-exports the CSV. Running it twice
changes nothing.

Usage:
    python scripts/vessel_fleet/apply_rig_ownership.py [--check]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "packages/worldenergydata-vessel_fleet/src"))


def main() -> int:
    from worldenergydata.vessel_fleet import ownership
    from worldenergydata.vessel_fleet.storage.parquet import ParquetStore

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="Report only")
    args = parser.parse_args()

    curated = Path(ownership.__file__).resolve().parent / "_data" / "curated"
    before = pd.read_parquet(curated / "drilling_rigs.parquet")
    after = ownership.apply_ownership(before)
    changed = before["OWNER"].fillna("") != after["OWNER"].fillna("")
    for name, old, new in zip(
        before.loc[changed, "VESSEL_NAME"],
        before.loc[changed, "OWNER"],
        after.loc[changed, "OWNER"],
    ):
        print(f"{name}: {old} -> {new}")
    print(f"{int(changed.sum())} owner(s) out of date")
    if args.check:
        return int(changed.any())
    if changed.any():
        after.to_parquet(
            curated / "drilling_rigs.parquet", engine="pyarrow", index=False
        )
        ParquetStore(base_dir=curated).export_csv(
            "drilling_rigs.parquet", "drilling_rigs.csv"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
