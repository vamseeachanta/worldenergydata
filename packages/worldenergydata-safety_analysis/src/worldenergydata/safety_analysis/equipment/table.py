# ABOUTME: Build, write and query the equipment failure table (one row per incident and class).
# ABOUTME: Each source is read with its URL and retrieval date so every count can be cited.

"""Equipment failure table.

``build_table`` reads the public source files named in a small source list,
classifies each record and returns rows keyed by equipment class. ``summarise``
turns the rows for one class into the counts a report section prints.

The table is plain CSV (plus a JSON summary), so a report generator in another
repository can read it without importing this package.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

from worldenergydata.common.artifact_snapshot import build_artifacts, publish_artifacts
from worldenergydata.common.input_snapshot import FrozenInputs, InputIntegrityError

from worldenergydata.safety_analysis.equipment.classify import (
    COLUMNS,
    EquipmentFailureRow,
    classify_records,
    phmsa_cause_is_known,
    phmsa_field,
)
from worldenergydata.safety_analysis.equipment.phmsa_files import (
    LAYOUT_AGENCY,
    PHMSA_SYSTEMS,
    read_file,
    sha256_of,
)
from worldenergydata.safety_analysis.equipment.taxonomy import (
    BASIS_SOURCE_CODED,
    EQUIPMENT_CLASSES,
    FAILURE_MECHANISMS,
    FAILURE_MODES,
    NO_CAUSE,
    UNKNOWN,
)

# Sources whose record layout has a coded cause field. A record of such a
# source can still leave the field blank.
CAUSE_FIELD_SOURCES = frozenset(PHMSA_SYSTEMS)

# Text encodings by source: the BSEE export is Windows-1252. Other files are
# read as "utf-8-sig", which drops a leading byte-order mark before the CSV
# reader sees the first column name, quoted or not.
_ENCODINGS = {"bsee_incident_investigations": "cp1252"}


@dataclass(frozen=True)
class SourceFile:
    """One input file with the provenance a citation needs."""

    source_id: str
    path: Path
    url: str
    retrieved: str  # ISO date the file was downloaded
    title: str = ""
    licence: str = ""
    sha256: str = ""  # checked against the file when given
    retrieved_utc: str = ""
    retrieved_basis: str = ""

    def __post_init__(self) -> None:
        if not self.url.startswith("https://"):
            raise ValueError(f"{self.source_id}: source url must be https")
        try:
            ok = dt.date.fromisoformat(self.retrieved).isoformat() == self.retrieved
        except (TypeError, ValueError):
            ok = False
        if not ok:
            raise ValueError(f"{self.source_id}: retrieved must be YYYY-MM-DD")


@dataclass
class SourceStats:
    source_id: str
    title: str
    url: str
    licence: str
    retrieved: str
    records_read: int
    records_classified: int
    first_date: str
    last_date: str
    sha256: str = ""
    retrieved_utc: str = ""
    retrieved_basis: str = ""
    # PHMSA files only: whether the file is the agency file (the source of
    # record), what its header lacks, and coded causes the map does not name.
    layout: str = ""
    missing_columns: list[str] = field(default_factory=list)
    unmapped_causes: list[str] = field(default_factory=list)
    records_without_date: int = 0

    def as_record(self) -> dict:
        return dict(self.__dict__)


# Each group lists alternative column names; one of each group must be present.
REQUIRED_HEADERS: dict[str, tuple[tuple[str, ...], ...]] = {
    "bsee_incident_investigations": (("DATE_OCCURRED",), ("ACCIDENT_TYPE",)),
}
_DELIMITERS = ("\t", ",", "|")


def read_records(source: SourceFile, data: bytes | None = None) -> list[dict]:
    """Read a delimited source file into dictionaries.

    The delimiter is taken from the header line (tab, comma or pipe), because
    the agency text exports are tab-separated and the curated exports are
    comma-separated. A file without the columns its classifier needs is an
    error, so a wrong layout cannot pass as zero matching records. PHMSA files
    can also be workbooks or ZIP archives; see ``phmsa_files``. ``data``, when
    given, is the file's frozen bytes and is read instead of the path.
    """
    if source.source_id in PHMSA_SYSTEMS:
        return read_file(source.path, source.source_id, data)[0]
    encoding = _ENCODINGS.get(source.source_id, "utf-8-sig")
    if data is None:
        stream = open(source.path, encoding=encoding, errors="replace", newline="")
    else:
        stream = io.StringIO(data.decode(encoding, errors="replace"), newline="")
    with stream as fh:
        header = fh.readline()
        delimiter = max(_DELIMITERS, key=header.count)
        fh.seek(0)
        reader = csv.DictReader(fh, delimiter=delimiter)
        # A byte-order mark or stray spaces around a column name must not hide
        # the column from the classifier, so the cleaned names become the keys.
        reader.fieldnames = [
            (name or "").replace("\ufeff", "").strip()
            for name in reader.fieldnames or []
        ]
        names = set(reader.fieldnames)
        missing = [
            " or ".join(group)
            for group in REQUIRED_HEADERS.get(source.source_id, ())
            if not names & set(group)
        ]
        if missing:
            raise ValueError(
                f"{source.source_id}: {source.path.name} lacks required "
                f"column(s): {'; '.join(missing)}"
            )
        return list(reader)


def _check_unique(sources: Sequence[SourceFile]) -> None:
    ids = [source.source_id for source in sources]
    repeated = sorted({i for i in ids if ids.count(i) > 1})
    if repeated:
        raise ValueError(
            f"one file per source is supported; repeated: {', '.join(repeated)}. "
            "Join the files of one source before building the table."
        )


def build_table(
    sources: Sequence[SourceFile],
    frozen: FrozenInputs | None = None,
) -> tuple[list[EquipmentFailureRow], list[SourceStats]]:
    """Classify every source file; return the rows and per-source statistics.

    With ``frozen`` (keyed by source id), records and digests come from those
    frozen bytes, so the published SHA-256 is of the bytes classified.
    """
    _check_unique(sources)
    rows: list[EquipmentFailureRow] = []
    stats: list[SourceStats] = []
    for source in sources:
        data = None if frozen is None else frozen.bytes[source.source_id]
        digest = (
            sha256_of(source.path) if frozen is None else frozen.sha256[source.source_id]
        )
        if source.sha256 and source.sha256.lower() != digest:
            raise ValueError(
                f"{source.source_id}: {source.path.name} does not match its "
                "recorded SHA-256"
            )
        layout, missing = "", []
        if source.source_id in PHMSA_SYSTEMS:
            records, layout, missing = read_file(source.path, source.source_id, data)
        else:
            records = read_records(source, data)
        got = classify_records(
            source.source_id, records, source_url=source.url, retrieved=source.retrieved
        )
        all_dates = sorted(
            d
            for d in (classify_date(source.source_id, record) for record in records)
            if d
        )
        stats.append(
            SourceStats(
                source_id=source.source_id,
                title=source.title,
                url=source.url,
                licence=source.licence,
                retrieved=source.retrieved,
                records_read=len(records),
                records_classified=len({r.source_record_id for r in got}),
                first_date=all_dates[0] if all_dates else "",
                last_date=all_dates[-1] if all_dates else "",
                sha256=digest,
                retrieved_utc=source.retrieved_utc,
                retrieved_basis=source.retrieved_basis,
                layout=layout,
                missing_columns=missing,
                unmapped_causes=_unmapped_causes(records) if layout else [],
                records_without_date=len(records) - len(all_dates),
            )
        )
        rows.extend(got)
    rows.sort(key=lambda r: (r.equipment_class, r.date, r.source_record_id))
    return rows, stats


def _unmapped_causes(records: Iterable[dict]) -> list[str]:
    causes = {phmsa_field(record, "cause") for record in records}
    return sorted(c for c in causes if not phmsa_cause_is_known(c))


def classify_date(source_id: str, record: dict) -> str:
    """ISO date of a raw record, whether or not it classifies."""
    from worldenergydata.safety_analysis.equipment import classify as c

    if source_id == "bsee_incident_investigations":
        return c.iso_date(record.get("DATE_OCCURRED", ""))
    if source_id in PHMSA_SYSTEMS:
        return c.iso_date(c.phmsa_field(record, "date"))
    return ""


def read_report_matches(path: Path, data: bytes | None = None) -> dict[str, str]:
    """Incident key -> report URL(s) from ``report_matches.csv`` of the report index.

    Several reports for one incident are joined with ``" ; "``. ``data``, when
    given, is the file's frozen bytes.
    """
    urls: dict[str, set[str]] = {}
    if data is None:
        stream = open(path, encoding="utf-8", newline="")
    else:
        stream = io.StringIO(data.decode("utf-8"), newline="")
    with stream as fh:
        reader = csv.DictReader(fh)
        missing = {"incident_key", "report_url"} - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{Path(path).name} lacks column(s): {', '.join(sorted(missing))}")
        for rec in reader:
            if rec["incident_key"] and rec["report_url"]:
                urls.setdefault(rec["incident_key"], set()).add(rec["report_url"])
    return {key: " ; ".join(sorted(v)) for key, v in urls.items()}


def attach_report_urls(
    rows: Iterable[EquipmentFailureRow], report_urls: dict[str, str]
) -> int:
    """Fill ``report_url`` on BSEE rows whose incident key has a report; return the count."""
    filled = 0
    for row in rows:
        if row.source_id != "bsee_incident_investigations":
            continue
        url = report_urls.get(row.source_record_id, "")
        if url:
            row.report_url = url
            filled += 1
    return filled


def csv_bytes(rows: Iterable[EquipmentFailureRow]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(row.as_record())
    return buffer.getvalue().encode("utf-8")


def write_csv(rows: Iterable[EquipmentFailureRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(csv_bytes(rows))


def read_csv(path: Path) -> list[EquipmentFailureRow]:
    with open(path, encoding="utf-8", newline="") as fh:
        out = []
        for rec in csv.DictReader(fh):
            for flag in ("fatality", "injury", "pollution"):
                rec[flag] = rec[flag] == "True"
            rec.setdefault("report_url", "")  # tables written before the column existed
            out.append(EquipmentFailureRow(**rec))
        return out


def query(
    rows: Iterable[EquipmentFailureRow],
    equipment_class: str,
    *,
    subclass: Optional[str] = None,
) -> list[EquipmentFailureRow]:
    """Rows for one equipment class (and optionally one subclass)."""
    if equipment_class not in EQUIPMENT_CLASSES:
        raise KeyError(
            f"unknown equipment class {equipment_class!r}; "
            f"known: {sorted(EQUIPMENT_CLASSES)}"
        )
    return [
        r
        for r in rows
        if r.equipment_class == equipment_class
        and (subclass is None or r.equipment_subclass == subclass)
    ]


def summarise(rows: Sequence[EquipmentFailureRow]) -> dict:
    """Counts for a set of rows (normally one equipment class).

    ``by_failure_mode`` counts a record once under each of its event types, so
    the mode counts can add up to more than ``records``.
    """
    modes: Counter = Counter()
    for r in rows:
        for mode in r.failure_modes.split(";"):
            modes[mode] += 1
    mechanisms = Counter(r.mechanism for r in rows)
    coded = [r for r in rows if r.mechanism_basis == BASIS_SOURCE_CODED]
    dates = sorted(r.date for r in rows if r.date)
    decades: Counter = Counter(f"{d[:3]}0s" for d in dates)
    return {
        "records": len(rows),
        "first_date": dates[0] if dates else "",
        "last_date": dates[-1] if dates else "",
        "by_source": dict(sorted(Counter(r.source_id for r in rows).items())),
        "by_subclass": dict(
            sorted(Counter(r.equipment_subclass for r in rows).items())
        ),
        "by_item_involved": dict(
            sorted(Counter(r.item_involved for r in rows).items())
        ),
        "by_decade": dict(sorted(decades.items())),
        "by_failure_mode": [
            {"key": k, "label": FAILURE_MODES[k].label, "records": n}
            for k, n in sorted(modes.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "by_mechanism": [
            {"key": k, "label": FAILURE_MECHANISMS[k].label, "records": n}
            for k, n in sorted(mechanisms.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "mechanism_stated": sum(1 for r in rows if r.mechanism not in NO_CAUSE),
        # Records whose source has a coded cause field (the code may be "unknown").
        "cause_coded": len(coded),
        "cause_coded_unknown": sum(1 for r in coded if r.mechanism == UNKNOWN),
        "cause_not_coded": len(rows) - len(coded),
        # Of those: the source has a cause field and it is blank for the record.
        "cause_field_blank": sum(
            1
            for r in rows
            if r.mechanism_basis != BASIS_SOURCE_CODED
            and r.source_id in CAUSE_FIELD_SOURCES
        ),
        "by_coded_cause": [
            {"key": k, "label": FAILURE_MECHANISMS[k].label, "records": n}
            for k, n in sorted(
                Counter(r.mechanism for r in coded).items(),
                key=lambda kv: (-kv[1], kv[0]),
            )
        ],
        "with_fatality": sum(1 for r in rows if r.fatality),
        "with_injury": sum(1 for r in rows if r.injury),
        "with_pollution": sum(1 for r in rows if r.pollution),
    }


def coverage(rows: Sequence[EquipmentFailureRow]) -> list[dict]:
    """One line per equipment class: how much the table holds."""
    out = []
    for key, term in EQUIPMENT_CLASSES.items():
        s = summarise(query(rows, key))
        out.append(
            {
                "equipment_class": key,
                "label": term.label,
                "records": s["records"],
                "first_date": s["first_date"],
                "last_date": s["last_date"],
                "mechanism_stated": s["mechanism_stated"],
                "sources": ", ".join(s["by_source"]),
                "note": term.note,
            }
        )
    return out


def phmsa_systems(
    rows: Sequence[EquipmentFailureRow], stats: Sequence[SourceStats]
) -> list[dict]:
    """One entry per pipeline system: records, dates, layout and causes.

    A system that was not read has ``records`` zero and ``read`` false, so a
    table built without one of the four files says so.
    """
    read = {s.source_id: s for s in stats}
    out = []
    for source_id, system in PHMSA_SYSTEMS.items():
        own = [r for r in rows if r.source_id == source_id]
        found = read.get(source_id)
        out.append(
            {
                "source_id": source_id,
                "title": system.title,
                "read": found is not None,
                "source_of_record": bool(found and found.layout == LAYOUT_AGENCY),
                "records": len(own),
                "first_date": found.first_date if found else "",
                "last_date": found.last_date if found else "",
                "cause_stated": sum(1 for r in own if r.mechanism not in NO_CAUSE),
                "cause_blank": sum(
                    1 for r in own if r.mechanism_basis != BASIS_SOURCE_CODED
                ),
                "offshore_risers": sum(1 for r in own if r.item_involved == "riser"),
            }
        )
    return out


def summary_payload(
    rows: Sequence[EquipmentFailureRow], stats: Sequence[SourceStats]
) -> dict:
    return {
        "sources": [s.as_record() for s in stats],
        "phmsa_systems": phmsa_systems(rows, stats),
        "coverage": coverage(rows),
        "by_class": {key: summarise(query(rows, key)) for key in EQUIPMENT_CLASSES},
    }


def write_summary(
    rows: Sequence[EquipmentFailureRow], stats: Sequence[SourceStats], path: Path
) -> dict:
    payload = summary_payload(rows, stats)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


TABLE_FILE = "equipment-failure-table.csv"
SUMMARY_FILE = "equipment-failure-summary.json"


def build_outputs(
    sources: Sequence[SourceFile], out_dir: Path, report_matches: Path | None = None
) -> tuple[list[EquipmentFailureRow], list[SourceStats], int | None]:
    """Build the table and summary from frozen inputs, check them, then publish.

    Every source file (and the report matches, when given) is hashed before the
    first read and again after rendering; both outputs are staged and checked
    before either canonical file is replaced (#1048). Returns the rows, the
    per-source statistics and the number of rows given a report URL.
    """
    _check_unique(sources)
    if any(source.source_id == REPORT_MATCHES_INPUT for source in sources):
        raise ValueError(f"source id {REPORT_MATCHES_INPUT!r} is reserved")
    inputs = {source.source_id: Path(source.path) for source in sources}
    # Recorded digests are checked against the frozen bytes before any parse.
    pins = {source.source_id: source.sha256 for source in sources if source.sha256}
    if report_matches is not None:
        inputs[REPORT_MATCHES_INPUT] = Path(report_matches)
    built: dict = {}

    def render(frozen: FrozenInputs, stage) -> None:
        rows, stats = build_table(sources, frozen)
        filled = None
        if report_matches is not None:
            matches = read_report_matches(
                report_matches, frozen.bytes[REPORT_MATCHES_INPUT]
            )
            filled = attach_report_urls(rows, matches)
        stage.write(TABLE_FILE, csv_bytes(rows))
        payload = summary_payload(rows, stats)
        stage.write(SUMMARY_FILE, (json.dumps(payload, indent=2) + "\n").encode("utf-8"))
        built.update(rows=rows, stats=stats, filled=filled)

    try:
        snapshot = build_artifacts(
            inputs, (TABLE_FILE, SUMMARY_FILE), render, expected_sha256=pins
        )
    except InputIntegrityError as exc:
        if exc.reason != "pin-mismatch":
            raise
        source = next(s for s in sources if s.source_id == exc.identity)
        raise ValueError(
            f"{source.source_id}: {Path(source.path).name} does not match its "
            "recorded SHA-256"
        ) from exc
    out_dir = Path(out_dir)
    publish_artifacts(
        snapshot, {TABLE_FILE: out_dir / TABLE_FILE, SUMMARY_FILE: out_dir / SUMMARY_FILE}
    )
    return built["rows"], built["stats"], built["filled"]


REPORT_MATCHES_INPUT = "report_matches"
