"""Count GEBCO 2024 TID codes in the GEBCO-BOEM comparison boxes (#934).

The boxes are the ones fixed in ``qualify_gebco_against_boem.py``; cells are
selected by centre, as the depth comparison selects GEBCO cells. Each box is
counted over all its GEBCO cells, then split into the cells the depth
comparison pairs with BOEM (``paired_cells``) and the rest. The TID, GEBCO
depth and BOEM west files must already be in the bathymetry root and match
the pinned manifest digests; this script never downloads.

Usage:
    python scripts/field_development/summarise_gebco_tid_boxes.py \
        --data-root /path/to/bathymetry --out result.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from qualify_gebco_against_boem import BOXES, MAX_CELLS, _entry

from worldenergydata.field_development.bathymetry_compare import paired_cells
from worldenergydata.field_development.bathymetry_grid import read_depth_grid
from worldenergydata.field_development.gebco_tid import read_tid_grid, summarise_tid


def run(data_root: Path) -> dict:
    tid_entry = _entry("gebco_type_identifier_grid", "GEBCO_2024_TID.nc")
    gebco = _entry("gebco_global_bathymetry", "GEBCO_2024_CF.nc")
    boem = _entry("boem_gom_bathymetry", "BOEM_Bathymetry_West_meters_tiff.zip")
    boxes = []
    for name, bbox in BOXES:
        tid = read_tid_grid(data_root / tid_entry["filename"], tid_entry, bbox)
        candidate = read_depth_grid(
            data_root / gebco["filename"], gebco, bbox, max_cells=MAX_CELLS
        )
        if not (
            np.array_equal(tid.longitude, candidate.longitude)
            and np.array_equal(tid.latitude, candidate.latitude)
        ):
            raise SystemExit(f"{name}: TID and depth cells differ")
        reference = read_depth_grid(
            data_root / boem["filename"], boem, bbox, max_cells=MAX_CELLS
        )
        paired = paired_cells(reference, candidate)
        summary = summarise_tid(tid.tid)
        summary.update(
            name=name,
            bbox_wgs84=list(bbox),
            paired_with_boem=summarise_tid(tid.tid[paired]),
            not_paired=summarise_tid(tid.tid[~paired]) if np.any(~paired) else None,
        )
        boxes.append(summary)
    return {
        "issue": "worldenergydata#934",
        "run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": {"source_id": tid_entry["source_id"], "sha256": tid_entry["sha256"]},
        "depth_sources": {
            "candidate": {"source_id": gebco["source_id"], "sha256": gebco["sha256"]},
            "reference": {"source_id": boem["source_id"], "sha256": boem["sha256"]},
        },
        "method": (
            "Every GEBCO 15 arc-second cell whose centre lies in the box, as in "
            "the depth comparison, counted per TID code; then split into the "
            "cells the depth comparison pairs with BOEM (paired_cells, full "
            "coverage) and the rest. A TID code is a data type, not a source "
            "survey."
        ),
        "boxes": boxes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.data_root)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
