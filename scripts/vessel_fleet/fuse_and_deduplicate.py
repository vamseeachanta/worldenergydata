#!/usr/bin/env python3
"""Merge all vessel fleet sources, deduplicate, and validate.

Usage:
    python scripts/vessel_fleet/fuse_and_deduplicate.py [--data-dir <dir>]
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _SCRIPT_DIR.parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "src"))

from worldenergydata.vessel_fleet.dedup.deduplicator import deduplicate_fleet
from worldenergydata.vessel_fleet.dedup.normalizer import normalize_vessel_name
from worldenergydata.vessel_fleet.ownership import apply_ownership
from worldenergydata.vessel_fleet import rig_hulls
from worldenergydata.vessel_fleet.quality.validator import validate_fleet
from worldenergydata.vessel_fleet.quality.completeness import fleet_completeness_report
from worldenergydata.vessel_fleet.storage.parquet import ParquetStore
from worldenergydata.vessel_hull_models.rig_hulls.hull_form_mapper import populate_hull_forms
from worldenergydata.vessel_hull_models.rig_hulls.hull_estimator import populate_estimated_dimensions

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def _row_names(row: dict) -> set[str]:
    """Normalised text names of a row; any non-text value is no name.

    The drilling frame turns a contractor row's missing RIG_NAME into NaN
    (packaged bsee_war rows carry both names), so only ``str`` values
    count (the rule quality.merge_readiness uses): NaN, None, numbers,
    booleans, dates and other types never mark a rig as kept.
    """
    names = set()
    for col in ("VESSEL_NAME", "RIG_NAME"):
        value = row.get(col)
        name = normalize_vessel_name(value) if isinstance(value, str) else ""
        if name:
            names.add(name)
    return names


def dropped_named_rigs(existing_csv: Path, new_records: list[dict]) -> list[str]:
    """Return names in the existing curated CSV that the new output lacks.

    A row counts as kept when either its VESSEL_NAME or RIG_NAME matches a
    name in the new records after normalisation. A missing file drops nothing.
    """
    if not existing_csv.exists():
        return []
    kept: set[str] = set()
    for record in new_records:
        kept |= _row_names(record)
    dropped: list[str] = []
    with existing_csv.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            names = _row_names(row)
            if names and not names & kept:
                dropped.append(row.get("RIG_NAME") or row.get("VESSEL_NAME") or "")
    return sorted(set(dropped))


def apply_hull_tables(drilling_df, curated_dir: Path):
    """Fill hull facts and add each listed hull the raw sources lack.

    Reads ``rig_hulls.csv`` and ``rig_name_links.csv`` from ``curated_dir``
    (as ``apply_rig_ownership.py`` does for the packaged table), so a rebuild
    keeps the rigs that come only from the hull table (#407). A directory
    without both tables leaves the frame unchanged.
    """
    tables = ("rig_hulls.csv", "rig_name_links.csv")
    if not all((curated_dir / name).exists() for name in tables):
        return drilling_df
    return rig_hulls.add_missing_hulls(
        rig_hulls.apply_hulls(drilling_df, curated_dir), curated_dir
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Fuse and deduplicate vessel fleet")
    parser.add_argument(
        "--data-dir",
        default=str(_PROJECT_ROOT / "data/modules/vessel_fleet"),
        help="Base data directory",
    )
    parser.add_argument(
        "--allow-drop",
        action="store_true",
        help="Write the curated rig table even if it loses rigs named in the current one",
    )
    args = parser.parse_args()
    data_dir = Path(args.data_dir)

    # Collect all raw sources
    raw_dir = data_dir / "raw"
    all_records: list[dict] = []

    for source_dir in sorted(raw_dir.iterdir()) if raw_dir.exists() else []:
        if not source_dir.is_dir():
            continue
        store = ParquetStore(base_dir=source_dir)
        for pq_file in store.list_files():
            records = store.load(pq_file.name)
            logger.info("Loaded %d records from %s/%s", len(records), source_dir.name, pq_file.name)
            all_records.extend(records)

    if not all_records:
        logger.warning("No raw records found in %s", raw_dir)
        return 0

    logger.info("Total raw records: %d", len(all_records))

    # Deduplicate
    deduped = deduplicate_fleet(all_records)

    # Split by category
    drilling = [r for r in deduped if r.get("VESSEL_CATEGORY") == "drilling_rig"]
    construction = [r for r in deduped if r.get("VESSEL_CATEGORY") == "construction_vessel"]
    other = [r for r in deduped if r.get("VESSEL_CATEGORY") not in ("drilling_rig", "construction_vessel")]

    # Validate
    if drilling:
        validate_fleet(drilling, "drilling_rig")
        report = fleet_completeness_report(drilling, "drilling_rig")
        logger.info("Drilling rigs completeness: %.1f%%", report["avg_completeness"] * 100)

    if construction:
        validate_fleet(construction, "construction_vessel")
        report = fleet_completeness_report(construction, "construction_vessel")
        logger.info("Construction vessels completeness: %.1f%%", report["avg_completeness"] * 100)

    # Enrich drilling rigs with hull form classification and dimension estimates
    if drilling:
        import pandas as pd
        drilling_df = pd.DataFrame(drilling)
        drilling_df = populate_hull_forms(drilling_df)
        drilling_df = populate_estimated_dimensions(drilling_df)
        drilling_df = apply_ownership(drilling_df)
        drilling_df = apply_hull_tables(drilling_df, data_dir / "curated")
        drilling = drilling_df.to_dict("records")
        hull_filled = drilling_df["HULL_FORM_TYPE"].notna().sum()
        logger.info("Hull form populated: %d/%d", hull_filled, len(drilling))

    # Save curated output
    curated_dir = data_dir / "curated"
    curated_store = ParquetStore(base_dir=curated_dir)

    if drilling and not args.allow_drop:
        # #407: a vendor-only run once replaced 2,211 rigs with 48.
        csv_path = curated_dir / "drilling_rigs.csv"
        if not csv_path.is_file() and csv_path.with_suffix(".parquet").exists():
            logger.error(
                "Cannot check existing drilling_rigs.parquet for dropped rigs. "
                "Restore drilling_rigs.csv or pass --allow-drop."
            )
            return 1
        dropped = dropped_named_rigs(csv_path, drilling)
        if dropped:
            logger.error(
                "Refusing to write drilling_rigs: %d named rigs in the current "
                "table are missing from the new output (first: %s). Add their "
                "source to raw/ or pass --allow-drop.",
                len(dropped),
                ", ".join(dropped[:10]),
            )
            return 1

    if drilling:
        curated_store.save(drilling, "drilling_rigs.parquet")
        curated_store.export_csv("drilling_rigs.parquet", "drilling_rigs.csv")

    if construction:
        curated_store.save(construction, "construction_vessels.parquet")
        curated_store.export_csv("construction_vessels.parquet", "construction_vessels.csv")

    if other:
        curated_store.save(other, "other_vessels.parquet")

    logger.info(
        "Curated: %d drilling rigs, %d construction vessels, %d other",
        len(drilling), len(construction), len(other),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
