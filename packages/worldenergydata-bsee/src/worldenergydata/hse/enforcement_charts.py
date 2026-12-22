"""Annual BSEE enforcement releases, aggregated before publication (#1683)."""

import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from worldenergydata.bsee.analysis.public_charts import chart, publish, read_tables
from worldenergydata.hse.enforcement import annual_inc_table

FLOOR = 5  # Issue #1683. No operator-level rows are released.


def _dated(rows, key):
    seen = set()
    for row in rows:
        identity = row[key].strip()
        if not identity or identity in seen:
            raise ValueError(f"Missing or duplicate {key}")
        seen.add(identity)
        yield date.fromisoformat(row["incident_date"]), row


def _categories(rows):
    for day, row in _dated(rows, "bsee_incident_id"):
        if not re.fullmatch(r"[0-9]+", row["inc_count"]):
            raise ValueError("Expected integer inc_count")
        yield dict(
            incident_date=day,
            violation_type=row["violation_type"],
            inc_count=int(row["inc_count"]),
        )


def _penalties(rows):
    """One assessment per incident_id. Accumulate whole cents before conversion."""
    totals = defaultdict(int)
    counts = defaultdict(int)
    for day, row in _dated(rows, "incident_id"):
        amount = row["penalty_amount"]
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", amount):
            raise ValueError("penalty_amount must be nonnegative USD to cents")
        dollars, _, fraction = amount.partition(".")
        totals[day.year] += int(dollars) * 100 + int(fraction.ljust(2, "0"))
        counts[day.year] += 1
    years = sorted(counts)
    return (
        years,
        [counts[y] if counts[y] >= FLOOR else None for y in years],
        [totals[y] / 100 if counts[y] >= FLOOR else None for y in years],
    )


def export_enforcement(folder: Path, output: Path) -> None:
    """Read normalized INC categories and civil assessments, by incident year."""
    kind, tables = read_tables(folder, "incs.csv", "penalties.csv")
    inc_source, inc_rows = tables["incs.csv"]
    penalty_source, penalty_rows = tables["penalties.csv"]
    inc = annual_inc_table(_categories(inc_rows), threshold=FLOOR)
    years, counts, amounts = _penalties(penalty_rows)
    axis = "incident year"
    bundles = [
        chart(
            inc_source,
            kind,
            "incs",
            "INCs issued by action",
            "INCs",
            axis,
            inc["years"],
            dict(zip(inc["actions"], zip(*inc["table"]["cells"]))),
        ),
        chart(
            penalty_source,
            kind,
            "penalties",
            "Civil penalties by incident year",
            "penalties",
            axis,
            years,
            {"assessments [count]": counts},
        ),
        chart(
            penalty_source,
            kind,
            "penalty_amount",
            "Assessed civil penalties in nominal dollars",
            "nominal USD",
            axis,
            years,
            {"amount [nominal USD]": amounts},
        ),
    ]
    publish(
        output,
        bundles,
        {
            "source_kind": kind,
            "threshold": FLOOR,
            "basis": "Incident year. Nominal USD as recorded, no inflation adjustment.",
            "coverage": "Observed categories and assessments only. Blank cells are withheld or absent.",
            "checks": [
                "unique record IDs",
                "valid dates",
                "integer counts",
                "nonnegative cents",
            ],
        },
    )
