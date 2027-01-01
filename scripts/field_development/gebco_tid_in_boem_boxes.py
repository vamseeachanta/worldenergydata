"""Count GEBCO 2024 TID codes in the three GEBCO-BOEM comparison boxes (#934).

The TID grid states the type of source data behind each GEBCO cell. This
script never downloads: the extracted ``GEBCO_2024_TID.nc`` must already be
in the bathymetry root and match the size and SHA-256 pinned in
``bathymetry_tid.GEBCO_2024_TID``. The boxes repeat those of
``qualify_gebco_against_boem.py``; a unit test keeps the two lists equal.

Usage:
    python scripts/field_development/gebco_tid_in_boem_boxes.py \
        --data-root /path/to/bathymetry --out result.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

# (name, (west, south, east, north)) in WGS84 degrees; each box is 0.25 deg.
BOXES = (
    ("lower_slope_93.50W_27.00N", (-93.50, 27.00, -93.25, 27.25)),
    ("sigsbee_plain_92.25W_25.75N", (-92.25, 25.75, -92.00, 26.00)),
    ("western_slope_94.75W_26.25N", (-94.75, 26.25, -94.50, 26.50)),
)


def run(data_root: Path) -> dict:
    from worldenergydata.field_development.bathymetry_tid import (
        GEBCO_2024_TID,
        read_tid_grid,
        summarize_tid,
    )

    path = data_root / GEBCO_2024_TID["member"]
    boxes = []
    for index, (name, bbox) in enumerate(BOXES):
        # The pinned digest is checked once; later reads use the same file.
        grid = read_tid_grid(path, bbox, verify=index == 0)
        summary = summarize_tid(grid)
        summary.update(name=name, bbox_wgs84=list(bbox))
        boxes.append(summary)
    return {
        "issue": "worldenergydata#934",
        "run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": {
            key: GEBCO_2024_TID[key]
            for key in ("final_url", "member", "member_sha256", "retrieval_date_utc")
        },
        "method": (
            "Cells whose centres lie inside each box, selected as the GEBCO "
            "depth reader selects them; every cell counted by TID code. TID "
            "codes the source-data type, not the contributing survey."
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
