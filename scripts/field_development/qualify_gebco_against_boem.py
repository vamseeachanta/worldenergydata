"""Compare GEBCO 2024 depths with the BOEM northern Gulf of Mexico grid (#934).

Both files must already be in the bathymetry root and match the pinned
manifest digests; this script never downloads. The three boxes below were
fixed before any comparison was run. They sit inside the BOEM west half
(WGS84 bounds about 96.56 to 91.73 W, 25.57 to 28.07 N, from the GeoTIFF
header) and cover the lower slope, the Sigsbee abyssal plain and the
western slope.

Usage:
    python scripts/field_development/qualify_gebco_against_boem.py \
        --data-root /path/to/bathymetry --out result.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from worldenergydata.field_development.bathymetry import load_manifest
from worldenergydata.field_development.bathymetry_compare import compare_depth_grids
from worldenergydata.field_development.bathymetry_grid import read_depth_grid

# (name, (west, south, east, north)) in WGS84 degrees; each box is 0.25 deg.
BOXES = (
    ("lower_slope_93.50W_27.00N", (-93.50, 27.00, -93.25, 27.25)),
    ("sigsbee_plain_92.25W_25.75N", (-92.25, 25.75, -92.00, 26.00)),
    ("western_slope_94.75W_26.25N", (-94.75, 26.25, -94.50, 26.50)),
)
# Memory budget per read, not an accuracy criterion.
MAX_CELLS = 12_000_000


def _entry(source_id: str, filename: str) -> dict:
    rows = [
        e
        for e in load_manifest()
        if e["source_id"] == source_id and e["filename"] == filename
    ]
    if len(rows) != 1:
        raise SystemExit(f"manifest must hold exactly one {filename} row")
    return rows[0]


def run(data_root: Path) -> dict:
    gebco = _entry("gebco_global_bathymetry", "GEBCO_2024_CF.nc")
    boem = _entry("boem_gom_bathymetry", "BOEM_Bathymetry_West_meters_tiff.zip")
    boxes = []
    for name, bbox in BOXES:
        reference = read_depth_grid(
            data_root / boem["filename"], boem, bbox, max_cells=MAX_CELLS
        )
        candidate = read_depth_grid(
            data_root / gebco["filename"], gebco, bbox, max_cells=MAX_CELLS
        )
        result = compare_depth_grids(reference, candidate)
        result.update(name=name, bbox_wgs84=list(bbox))
        boxes.append(result)
    return {
        "issue": "worldenergydata#934",
        "run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "candidate": {"source_id": gebco["source_id"], "sha256": gebco["sha256"]},
        "reference": {"source_id": boem["source_id"], "sha256": boem["sha256"]},
        "method": (
            "BOEM west metre GeoTIFF warped to EPSG:4326 by nearest cell "
            "(read_depth_grid); BOEM cells assigned to the GEBCO 15 arc-second "
            "cell holding their centre and averaged; a GEBCO cell is paired "
            "only when every assigned BOEM cell is finite. Difference is GEBCO "
            "minus BOEM block mean, positive when GEBCO is deeper."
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
