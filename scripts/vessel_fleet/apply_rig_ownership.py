#!/usr/bin/env python3
"""Bring owner, status and IMO number in the drilling-rig table up to date.

Applies ``vessel_fleet/data/rig_ownership_events.yml`` and then the hull tables
``curated/rig_hulls.csv`` and ``curated/rig_name_links.csv`` to
``curated/drilling_rigs.parquet``, and re-exports the CSV. Running it twice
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
    from worldenergydata.vessel_fleet import ownership, rig_hulls
    from worldenergydata.vessel_fleet.storage.parquet import ParquetStore

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="Report only")
    args = parser.parse_args()

    curated = Path(ownership.__file__).resolve().parent / "_data" / "curated"
    before = pd.read_parquet(curated / "drilling_rigs.parquet")
    after = rig_hulls.apply_hulls(ownership.apply_ownership(before))
    changed = pd.Series(False, index=before.index)
    grown = rig_hulls.add_missing_hulls(after)
    print(f"{len(grown) - len(after)} hull(s) without a row")
    for column in ("OWNER", "RIG_STATUS", "IMO_NUMBER", "HULL_NAME"):
        old = before[column] if column in before else pd.Series(None, before.index)
        differs = old.astype(object).fillna("") != after[column].fillna("")
        print(f"{column}: {int(differs.sum())} value(s) out of date")
        changed |= differs
    if args.check:
        return int(changed.any() or len(grown) > len(after))
    if changed.any() or len(grown) > len(after):
        grown.to_parquet(
            curated / "drilling_rigs.parquet", engine="pyarrow", index=False
        )
        ParquetStore(base_dir=curated).export_csv(
            "drilling_rigs.parquet", "drilling_rigs.csv"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
