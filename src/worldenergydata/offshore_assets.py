"""Offline reader for the public support fleet sample."""

import csv
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

FLEET = (
    Path(__file__).resolve().parents[2]
    / "data/modules/offshore_assets/curated/support_fleet.csv"
)
COLUMNS = (
    "TYPE",
    "NAME_OR_CLASS",
    "OWNER_OR_OPERATOR",
    "YEAR_BUILT",
    "FLAG",
    "CAPACITY_METRIC",
    "CAPACITY",
    "FLEET_COUNT",
    "SOURCE_URL",
    "ACCESS_DATE",
    "NOTES",
)
METRICS = {
    "PSV": "deck_m2",
    "AHTS": "bollard_pull_t",
    "subsea_construction": "deck_m2",
    "heavy_lift": "crane_t",
    "pipelay": "pipe_tension_t",
    "cable_lay": "cable_hold_t",
    "WTIV": "crane_t",
    "saturation_DSV": "saturation_divers",
    "floatel": "berths",
    "helicopter": "passengers",
}


def load_support_fleet(path: Path = FLEET) -> list[dict[str, str]]:
    """Return validated CSV records with original blanks and source spellings."""
    rows = []
    seen = set()
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != list(COLUMNS):
            raise ValueError("Unexpected support fleet header")
        for row in reader:
            try:
                if None in row or None in row.values():
                    raise ValueError("wrong column count")
                kind = row["TYPE"]
                name = row["NAME_OR_CLASS"].strip().casefold()
                owner = row["OWNER_OR_OPERATOR"].strip().casefold()
                aircraft = kind == "helicopter"
                key = (owner if aircraft else "", name)
                if not name or not owner or key in seen:
                    raise ValueError("missing or duplicate identity")
                seen.add(key)
                if METRICS.get(kind) != row["CAPACITY_METRIC"]:
                    raise ValueError("unexpected capacity metric or type")
                count = int(row["FLEET_COUNT"])
                if (
                    count < 1
                    or (not aircraft and count != 1)
                    or int(row["CAPACITY"]) < 1
                ):
                    raise ValueError("invalid count or capacity")
                source = urlsplit(row["SOURCE_URL"])
                if source.scheme != "https" or not source.hostname:
                    raise ValueError("missing HTTPS source")
                accessed = date.fromisoformat(row["ACCESS_DATE"])
                if (
                    accessed.isoformat() != row["ACCESS_DATE"]
                    or accessed > date.today()
                ):
                    raise ValueError("invalid access date")
                year = row["YEAR_BUILT"]
                if year and not 1000 <= int(year) <= accessed.year:
                    raise ValueError("invalid build year")
            except ValueError as exc:
                raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc
            rows.append(row)
    if not rows:
        raise ValueError("Empty support fleet")
    return rows


def fleet_counts(path: Path = FLEET) -> dict[str, int]:
    """Count sampled hulls by role and company-wide aircraft by model."""
    counts = Counter()
    models = {}
    for row in load_support_fleet(path):
        kind = row["TYPE"]
        if kind == "helicopter":
            model = row["NAME_OR_CLASS"].strip()
            kind = f"{kind} {models.setdefault(model.casefold(), model)}"
        counts[kind] += int(row["FLEET_COUNT"])
    return dict(counts)
