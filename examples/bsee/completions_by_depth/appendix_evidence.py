"""Trace three Appendix D readings of the completion article to their cells.

The article cites three readings whose inputs are published tables, but the
reader sees only the rounded result:

- the Part 2 comparison: 203 of 246 original-hole spuds of 2021 to 2025 at
  500 m of water or more (83 %) against 369 of 1,584 in 2005 to 2009 (23 %),
  from the Part 2 map table on the borehole file of 12 November 2026 (r12);
- the match of the two records: 3,043 of the 3,216 first-approved bores
  (95 %) have a completion report;
- the timing: the completion status date falls a median 0.10 years (35 days)
  after the total depth date, over 3,043 bores, with 365.25 days per year.

This module writes ``appendix_evidence.csv``: one row per source cell, naming
the file (relative to the repository root), the row key, the column and the
value, with the reading it supports. It reads only committed output tables, so
it runs without the raw archives:

    python appendix_evidence.py [--out output]

``count_completions.run`` calls it after writing the match and timing tables,
so a recount from the archives writes the same file.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
NAME = "appendix_evidence"
COLUMNS = ["reading", "article_text", "file", "row", "column", "value"]
DAYS_PER_YEAR = 365.25

PART2_MAP = "examples/bsee/issue2_public_data_r12/data/map-summary.csv"
DEEP = ["500 to 1,500 m", "1,500 m and deeper"]

# (reading, article text, file, key column(s) and value(s), value columns)
CELLS = [
    (
        "part2_500m_or_more_2021_2025",
        "203 of 246 original-hole spuds of 2021 to 2025 at 500 m or more (83 %)",
        PART2_MAP,
        {"period": "2021 to 2025"},
        DEEP + ["total"],
    ),
    (
        "part2_500m_or_more_2005_2009",
        "369 of 1,584 original-hole spuds of 2005 to 2009 at 500 m or more (23 %)",
        PART2_MAP,
        {"period": "2005 to 2009"},
        DEEP + ["total"],
    ),
    (
        "matched_bores",
        "3,043 of the 3,216 first-approved bores (95 %) have a completion report",
        "{out}/approval_report_match.csv",
        {"metric": "bores first approved in the window"},
        ["value"],
    ),
    (
        "matched_bores",
        "3,043 of the 3,216 first-approved bores (95 %) have a completion report",
        "{out}/approval_report_match.csv",
        {"metric": "of which with a completion report in the file"},
        ["value"],
    ),
    (
        "median_td_to_status_date",
        "median 0.10 years (35 days) from total depth to completion status date, "
        "3,043 bores, 365.25 days per year",
        "{out}/timing_by_band.csv",
        {
            "band": "all water depths",
            "measure": "total depth date to completion status date",
        },
        ["n", "median_days"],
    ),
]


def evidence_rows(out: Path, repo: Path = REPO) -> list[dict]:
    """Return one row per cited cell, read from the tables in ``out`` and ``repo``."""
    rows = []
    for reading, text, template, key, columns in CELLS:
        if template.startswith("{out}/"):
            path = Path(out) / template.removeprefix("{out}/")
            # Name the committed table, also when a recount writes elsewhere.
            shown = (ROOT / "output" / path.name).relative_to(REPO).as_posix()
        else:
            path = Path(repo) / template
            shown = template
        with path.open(encoding="utf-8", newline="") as stream:
            matches = [
                r
                for r in csv.DictReader(stream)
                if all(r[k] == v for k, v in key.items())
            ]
        if len(matches) != 1:
            raise ValueError(f"{path}: {len(matches)} rows match {key}")
        label = "; ".join(f"{k}={v}" for k, v in key.items())
        for column in columns:
            rows.append(
                dict(
                    reading=reading,
                    article_text=text,
                    file=shown,
                    row=label,
                    column=column,
                    value=matches[0][column],
                )
            )
    return rows


def readings(rows: list[dict]) -> dict:
    """Recompute the article readings from the evidence rows alone."""

    def cells(reading):
        return {
            r["column"] + "|" + r["row"]: r["value"]
            for r in rows
            if r["reading"] == reading
        }

    result = {}
    for period, reading in (
        ("2021 to 2025", "part2_500m_or_more_2021_2025"),
        ("2005 to 2009", "part2_500m_or_more_2005_2009"),
    ):
        c = cells(reading)
        deep = sum(int(c[f"{col}|period={period}"]) for col in DEEP)
        total = int(c[f"total|period={period}"])
        result[reading] = dict(count=deep, of=total, percent=round(100 * deep / total))
    c = cells("matched_bores")
    matched = int(c["value|metric=of which with a completion report in the file"])
    first = int(c["value|metric=bores first approved in the window"])
    result["matched_bores"] = dict(
        count=matched, of=first, percent=round(100 * matched / first)
    )
    c = cells("median_td_to_status_date")
    key = "band=all water depths; measure=total depth date to completion status date"
    days = float(c[f"median_days|{key}"])
    result["median_td_to_status_date"] = dict(
        bores=int(c[f"n|{key}"]),
        days=days,
        years=round(days / DAYS_PER_YEAR, 2),
    )
    return result


def write(out: Path, repo: Path = REPO) -> list[dict]:
    rows = evidence_rows(out, repo)
    with open(Path(out) / f"{NAME}.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "output")
    args = parser.parse_args()
    for name, value in readings(write(args.out)).items():
        print(name, value)
