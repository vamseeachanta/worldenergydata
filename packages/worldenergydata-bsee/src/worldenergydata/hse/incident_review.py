"""Incident statistics from the BSEE public incident workbooks, one row per reported incident.

BSEE publishes one workbook per fiscal year (FY2013 to FY2017) and per calendar year (CY2017
fourth quarter, CY2018 onward) on its Offshore Incident Statistics page. Column names change
between releases; from CY2020 every person count is split into operator and contractor columns.
``normalize_record`` maps every release onto one record, summing split columns.

Counts follow the coded fields only. The one exception is the injury mechanism, which BSEE does
not code: ``mechanism_by_outcome`` takes labels from a reading of each incident summary, keyed
by ``record_key``. Those labels are a classification made for the review, not a BSEE field, and
are labelled ASSUMED wherever they are reported.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

# Header patterns, matched against the lower-cased header with whitespace collapsed.
# Every column a pattern matches is summed, which joins operator and contractor columns.
COUNT_FIELDS = {
    "fatalities": r"fatalit",
    "lost_time_gt3": r"injur\w* ?> ?3 days (lt|lost time)",
    "lost_time_1to3": r"injur\w* 1-3 days (lt|lost time)",
    "restricted_gt3": r"injur\w* ?> ?3 days (rw|restricted)",
    "restricted_1to3": r"injur\w* 1-3 days (rw|restricted)",
    "other_injuries": r"(other injur|injur\w* no lost time)",
}

FLAG_FIELDS = {
    "fire": r"^fire$",
    "explosion": r"^explosion$",
    "well_control": r"^(loss of well control|lost_well_cntrl)",
    "collision_major": r"^major.*collision",
    "collision_minor": r"^minor.*collision",
    "crane": r"^crane$",
    "other_lifting": r"^other lifting device$",
    "h2s_release": r"h2s release",
    "gas_release": r"^shut ?down gas release$",
    "muster": r"muster$",
}

CAUSE_FIELDS = {
    "equipment_failure": r"^equipment failure$",
    "human_error": r"^human error$",
    "slip_trip_fall": r"^slip trip (and )?fall$",
    "weather": r"^weather$",
    "external_damage": r"^external damage$",
    "leak": r"^leak$",
    "upset_h2o": r"^upset h2o$",
    "overboard_fluid": r"^overboard fluid$",
    "other_cause": r"^other cause$",
}

SUMMARY_FIELDS = ("incident summary", "redacted incident summary")

OUTCOMES = ("fatality", "lost_time", "restricted", "other_injury", "no_injury")

# Injury mechanism groups used for reviewed labels. BSEE codes no mechanism field; labels come from
# a reading of each incident summary and are supplied by the caller (see ``mechanism_by_outcome``).
MECHANISM_NAMES = (
    "fall_slip_trip", "struck_by", "caught_between", "overexertion", "burn_exposure", "transport",
    "other_or_unstated",
)


def _norm(header: object) -> str:
    return re.sub(r"\s+", " ", str(header)).strip().lower()


def _count(value: object) -> int:
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        if value < 0 or value != int(value):
            raise ValueError(f"Count is not a non-negative whole number: {value!r}")
        return int(value)
    text = str(value).strip()
    return int(text) if text else 0


_TEXT_DATE_FORMATS = ("%d-%b-%Y", "%m/%d/%Y", "%Y-%m-%d")


def _as_date(value: object) -> date | None:
    """A workbook date cell as a date; one FY2015 row stores its date as text (11-Apr-2015)."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        for form in _TEXT_DATE_FORMATS:
            try:
                return datetime.strptime(value.strip(), form).date()
            except ValueError:
                continue
    return None


def _flag(value: object) -> bool:
    return str(value).strip().upper() in {"Y", "YES", "1", "TRUE"}


@dataclass(frozen=True)
class IncidentRecord:
    """One reported incident, with counts summed across operator and contractor columns."""

    date: date
    summary: str
    fatalities: int = 0
    lost_time: int = 0
    restricted: int = 0
    other_injuries: int = 0
    flags: Mapping[str, bool] = field(default_factory=dict)
    causes: Mapping[str, bool] = field(default_factory=dict)

    @property
    def year(self) -> int:
        return self.date.year

    @property
    def coded_cause(self) -> bool:
        return any(self.causes.values())

    @property
    def outcome(self) -> str:
        """The most severe harm recorded on the incident."""
        if self.fatalities:
            return "fatality"
        if self.lost_time:
            return "lost_time"
        if self.restricted:
            return "restricted"
        if self.other_injuries:
            return "other_injury"
        return "no_injury"


def normalize_record(raw: Mapping[str, object]) -> IncidentRecord:
    """Map one workbook row, under any release's headers, onto an ``IncidentRecord``."""
    columns = {_norm(k): v for k, v in raw.items() if k is not None}
    when = _as_date(columns.get("date"))
    if when is None:
        raise ValueError(f"Row has no Date value: {columns.get('date')!r}")

    def total(pattern: str) -> int:
        return sum(_count(v) for k, v in columns.items() if re.search(pattern, k))

    def any_flag(pattern: str) -> bool:
        return any(_flag(v) for k, v in columns.items() if re.search(pattern, k))

    counts = {name: total(pattern) for name, pattern in COUNT_FIELDS.items()}
    summary = next((str(columns[k]) for k in SUMMARY_FIELDS if columns.get(k)), "")
    return IncidentRecord(
        date=when,
        summary=summary.strip(),
        fatalities=counts["fatalities"],
        lost_time=counts["lost_time_gt3"] + counts["lost_time_1to3"],
        restricted=counts["restricted_gt3"] + counts["restricted_1to3"],
        other_injuries=counts["other_injuries"],
        flags={name: any_flag(p) for name, p in FLAG_FIELDS.items()},
        causes={name: any_flag(p) for name, p in CAUSE_FIELDS.items()},
    )


def read_incident_workbook(path: Path, max_col: int = 120) -> tuple[list[IncidentRecord], int]:
    """Read the first sheet of one BSEE incident workbook; return the records and the skipped row count.

    The header row is the first row holding both ``Date`` and ``Time``; later releases put
    a title row above it. ``max_col`` bounds the read: some releases declare 16,384 columns.
    Rows whose Date cell holds no date (note blocks below the data) are skipped and counted.
    """
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = book.worksheets[0].iter_rows(values_only=True, max_col=max_col)
        header = None
        for row in rows:
            if row and "Date" in row and "Time" in row:
                header = row
                break
        if header is None:
            raise ValueError(f"No header row with Date and Time in {path}")
        records, skipped = [], 0
        position = header.index("Date")
        for row in rows:
            if row is None or all(c is None for c in row[:5]):
                continue
            if _as_date(row[position]) is None:
                skipped += 1
                continue
            records.append(normalize_record(dict(zip(header, row))))
        return records, skipped
    finally:
        book.close()


def annual_table(records: Iterable[IncidentRecord], years: Iterable[int]) -> dict[int, dict[str, int]]:
    """Counts per calendar year: incidents, persons harmed, incidents by outcome and by type."""
    table = {year: Counter() for year in years}
    for record in records:
        row = table.get(record.year)
        if row is None:
            continue
        row["incidents"] += 1
        row["fatalities"] += record.fatalities
        row["lost_time_persons"] += record.lost_time
        row["restricted_persons"] += record.restricted
        row["other_injury_persons"] += record.other_injuries
        row["incidents_" + record.outcome] += 1
        for name, value in record.flags.items():
            row["type_" + name] += int(value)
        row["type_fire_or_explosion"] += int(record.flags["fire"] or record.flags["explosion"])
        row["type_collision"] += int(record.flags["collision_major"] or record.flags["collision_minor"])
        row["type_lifting"] += int(record.flags["crane"] or record.flags["other_lifting"])
        row["coded_cause"] += int(record.coded_cause)
    keys = sorted({k for row in table.values() for k in row} | {"incidents_" + o for o in OUTCOMES})
    return {year: {k: int(row.get(k, 0)) for k in keys} for year, row in table.items()}


def rates_per_million_hours(table: Mapping[int, Mapping[str, int]],
                            hours_millions: Mapping[int, float]) -> dict[int, dict[str, float]]:
    """Count per million work hours; a year without hours raises ``KeyError``."""
    out = {}
    for year, row in table.items():
        hours = hours_millions[year]
        if hours <= 0:
            raise ValueError(f"Work hours for {year} must be positive")
        out[year] = {k: v / hours for k, v in row.items()}
    return out


def trailing_mean(values: Mapping[int, float], window: int = 5) -> dict[int, float]:
    """Mean of each year and the ``window - 1`` years before it; years without a full window are left out."""
    out = {}
    for year in sorted(values):
        span = [year - i for i in range(window)]
        if all(y in values for y in span):
            out[year] = sum(values[y] for y in span) / window
    return out


def coded_cause_shares(records: Iterable[IncidentRecord]) -> dict[str, float]:
    """Share of incidents carrying each coded cause; causes are not exclusive."""
    records = list(records)
    if not records:
        raise ValueError("No incidents")
    shares = {name: sum(r.causes[name] for r in records) / len(records) for name in CAUSE_FIELDS}
    shares["no_coded_cause"] = sum(not r.coded_cause for r in records) / len(records)
    return shares


def record_key(record: IncidentRecord) -> str:
    """Stable key for a record across releases: incident date plus a digest of its summary."""
    digest = hashlib.sha256(record.summary.encode("utf-8")).hexdigest()[:12]
    return f"{record.date.isoformat()}:{digest}"


def mechanism_by_outcome(records: Iterable[IncidentRecord], labels: Mapping[str, str],
                         outcomes: Iterable[str] = ("lost_time",)) -> dict[str, dict[str, int]]:
    """Incidents by most severe outcome and labelled mechanism.

    Every incident with one of ``outcomes`` must carry a label in ``labels``; a missing or unknown
    label raises, so a partial reading cannot pass as a complete one.
    """
    wanted = tuple(outcomes)
    matrix = {o: {m: 0 for m in MECHANISM_NAMES} for o in wanted}
    for record in records:
        if record.outcome not in wanted:
            continue
        key = record_key(record)
        if key not in labels:
            raise KeyError(f"No mechanism label for {key}")
        label = labels[key]
        if label not in MECHANISM_NAMES:
            raise ValueError(f"Unknown mechanism {label!r} for {key}")
        matrix[record.outcome][label] += 1
    return matrix
