"""Write the website inputs from the validated public tables."""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

from worldenergydata.cost import megaprojects as mp

ROOT = Path(__file__).resolve().parents[2]


def write_csv(path, rows, columns):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, columns, extrasaction="ignore", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


STAGE_ORDER = (
    "pre_fid",
    "sanctioned",
    "under_construction",
    "partially_operating",
    "operating",
    "paused",
    "cancelled",
)


def stage_summary(sites):
    """Campus count and stated capacity by stage. Capacity sums mix bases."""
    out = []
    for stage in STAGE_ORDER:
        rows = [r for r in sites if r["STATUS"] == stage]
        mws = [float(r["PLANNED_CAPACITY_MW"]) for r in rows if r["PLANNED_CAPACITY_MW"]]
        out.append(
            {
                "STATUS": stage,
                "CAMPUSES": len(rows),
                "WITH_CAPACITY": len(mws),
                "PLANNED_CAPACITY_MW": f"{sum(mws):.0f}",
            }
        )
    return out


def export(output: Path, root: Path = ROOT) -> None:
    lng = mp.load_lng_export_terminals(root)
    campuses = mp.load_data_center_campuses(root)
    selected = sorted(
        (r for r in lng if r["FIGURE_1_ORDER"]), key=lambda r: int(r["FIGURE_1_ORDER"])
    )
    if not selected:
        raise ValueError("No projects selected for Figure 1")
    points = [mp.figure_1_point(r) for r in selected]
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "lng_figure_1.csv", points, list(points[0]))

    # Do not count a whole phase as new capacity once any of it is operating.
    pipeline = [
        r for r in lng if r["STATUS"] not in {"operating", "partially_operating"}
    ]
    columns = [c for c in mp.LNG.input_columns if not c.startswith("FIGURE_1_")]
    for name, subset in (
        ("sanctioned", [r for r in pipeline if r["FID_DATE"]]),
        ("pre_fid", [r for r in pipeline if r["TARGET_FID_DATE"]]),
    ):
        write_csv(output / f"lng_{name}.csv", subset, columns)

    sites = [r for r in campuses if r["RECORD_TYPE"] == "campus"]
    write_csv(output / "data_center_campuses.csv", sites, mp.DATA_CENTERS.columns)
    # Map points: campuses with coordinates, biggest first so small bubbles draw on top.
    located = sorted(
        (r for r in sites if r["LATITUDE"]),
        key=lambda r: (-float(r["PLANNED_CAPACITY_MW"] or 0), r["CAMPUS_ID"]),
    )
    write_csv(
        output / "data_center_map.csv",
        located,
        (
            "CAMPUS_ID",
            "CAMPUS",
            "OWNER",
            "BUILDER",
            "COUNTRY",
            "STATE_OR_REGION",
            "LATITUDE",
            "LONGITUDE",
            "LOCATION_PRECISION",
            "PLANNED_CAPACITY_MW",
            "CAPACITY_BASIS",
            "STATUS",
        ),
    )
    write_csv(
        output / "data_center_stages.csv",
        stage_summary(sites),
        ("STATUS", "CAMPUSES", "WITH_CAPACITY", "PLANNED_CAPACITY_MW"),
    )
    review = []
    for spec, rows in ((mp.LNG, lng), (mp.DATA_CENTERS, campuses)):
        for source in mp.load_sources(spec, root):
            if source["ACCESS_RESULT"] == "unavailable":
                review.append({"TABLE": spec.name, "ID": source[spec.key], **source})
        print(
            spec.name,
            len(rows),
            dict(sorted(Counter(r["STATUS"] for r in rows).items())),
        )
    write_csv(
        output / "source_review.csv",
        review,
        ("TABLE", "ID", "SUPPORTS", "URL", "ACCESSED_DATE"),
    )
    print(
        "Figure 1",
        len(points),
        "campuses",
        len(sites),
        "unavailable references",
        len(review),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="destination directory")
    export(parser.parse_args().output)
