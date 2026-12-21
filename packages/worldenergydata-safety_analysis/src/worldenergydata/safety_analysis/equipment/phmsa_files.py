# ABOUTME: Read the PHMSA pipeline incident files (ZIP, XLSX or text) from the manual folder.
# ABOUTME: Checks each header against the system's field map and records URL, UTC time and SHA-256.

"""PHMSA incident files for the four pipeline systems.

The agency site refuses automated clients, so a person downloads the files in a
browser into ``<output root>/phmsa_pipeline_incidents/manual/``. This module
finds the 2010-to-present file of each system in that folder, reads it without
extracting anything to disk, and reports what the header lacks.

A system's file can be a workbook (the first sheet of the agency workbook is an
index, so the data sheet is found by its header), delimited text, or either of
those inside a ZIP. Files of the earlier report forms (before 2010) use other
column names and cause lists; they are listed as skipped, never read in part.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO, Iterator, Optional, Sequence

LANDING_URL = (
    "https://www.phmsa.dot.gov/data-and-statistics/pipeline/"
    "distribution-transmission-gathering-lng-and-liquid-accident-and-incident-data"
)
MAX_MEMBER_BYTES = 1_000_000_000  # design limit: refuse an implausibly large member
_DELIMITERS = ("\t", ",", "|")
_HEADER_ROWS = 10  # rows of a sheet searched for the header


@dataclass(frozen=True)
class PhmsaSystem:
    """One pipeline system: its file name, title and the columns it must carry."""

    source_id: str
    title: str
    stem: re.Pattern  # file stem of the 2010-to-present file
    required: tuple[str, ...]  # absent: the file is refused
    expected: tuple[str, ...]  # absent: reported in the summary


_COMMON = ("REPORT_NUMBER", "LOCAL_DATETIME", "CAUSE", "CAUSE_DETAILS")
_CONSEQUENCE = ("IGNITE_IND", "EXPLODE_IND", "FATAL", "INJURE")
_OFFSHORE = ("OFF_AREA_ACCIDENT_TYPE", "SYSTEM_PART_INVOLVED", "ITEM_INVOLVED")


def _stem(names: str) -> re.Pattern:
    return re.compile(rf"(?:{names})", re.IGNORECASE)


PHMSA_SYSTEMS: dict[str, PhmsaSystem] = {
    s.source_id: s
    for s in (
        PhmsaSystem(
            "phmsa_hazardous_liquid",
            "PHMSA hazardous liquid accident reports, 2010 to present",
            _stem(r"hl2010topresent|accident_hazardous_liquid_jan2010_present"),
            _COMMON + _CONSEQUENCE + ("ON_OFF_SHORE",),
            ("ONSHORE_STATE_ABBREVIATION",) + _OFFSHORE,
        ),
        PhmsaSystem(
            "phmsa_gas_transmission_gathering",
            "PHMSA gas transmission, gathering and underground storage incident "
            "reports, 2010 to present",
            _stem(
                r"gtggungs2010topresent|gtgg2010topresent"
                r"|incident_gas_transmission_gathering_jan2010_present"
            ),
            _COMMON + _CONSEQUENCE + ("ON_OFF_SHORE",),
            ("ONSHORE_STATE_ABBREVIATION", "UNINTENTIONAL_RELEASE") + _OFFSHORE,
        ),
        PhmsaSystem(
            "phmsa_gas_distribution",
            "PHMSA gas distribution incident reports, 2010 to present",
            _stem(r"gd2010topresent|incident_gas_distribution_jan2010_present"),
            _COMMON + _CONSEQUENCE,
            (
                "LOCATION_STATE_ABBREVIATION",
                "UNINTENTIONAL_RELEASE",
                "SYSTEM_PART_INVOLVED",
            ),
        ),
        PhmsaSystem(
            "phmsa_lng",
            "PHMSA liquefied natural gas facility incident reports, 2011 to present",
            _stem(r"lng2011topresent|incident_liquefied_natural_gas_jan2011_present"),
            _COMMON + _CONSEQUENCE,
            ("FACILITY_STATE", "UNINTENTIONAL_RELEASE", "ITEM_INVOLVED"),
        ),
    )
}

# The curated hazardous liquid export (2010 to 2017) kept for reproducing older
# reports. It is recognised by its own column names and is not the source of record.
CURATED_HEADER = frozenset({"Report Number", "Accident Date/Time", "Cause Category"})
LAYOUT_AGENCY = "agency_file"
LAYOUT_CURATED = "curated_export"


class PhmsaFileError(ValueError):
    """The manual folder or a file in it cannot be read as a PHMSA incident file."""


def _cell(value: object) -> str:
    """Text of one cell. Dates become ISO text; whole floats lose the '.0'."""
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _name(value: object) -> str:
    return _cell(value).replace("\ufeff", "").strip()


def _is_header(names: Sequence[str]) -> bool:
    return {"REPORT_NUMBER", "LOCAL_DATETIME"} <= set(names)


def _records(header: Sequence[str], rows: Iterator[Sequence[object]]) -> list[dict]:
    named = [n for n in header if n]
    repeated = sorted({n for n in named if named.count(n) > 1})
    if repeated:
        raise PhmsaFileError(f"repeated column name(s): {', '.join(repeated)}")
    out = []
    for row in rows:
        values = [_cell(v) for v in row]
        if any(values):
            values += [""] * (len(header) - len(values))
            out.append({n: v for n, v in zip(header, values) if n})
    return out


def _read_workbook(stream: IO[bytes]) -> list[dict]:
    import openpyxl

    book = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    try:
        for sheet in book.worksheets:
            # Some exporters write a wrong sheet size, which would cut columns off.
            sheet.reset_dimensions()
            rows = sheet.iter_rows(values_only=True)
            for _ in range(_HEADER_ROWS):
                row = next(rows, None)
                if row is None:
                    break
                header = [_name(v) for v in row]
                if _is_header(header):
                    return _records(header, rows)
    finally:
        book.close()
    raise PhmsaFileError("no sheet has the columns REPORT_NUMBER and LOCAL_DATETIME")


def _read_text(raw: bytes) -> list[dict]:
    # The agency text files are Windows-1252; older ones and exports are UTF-8.
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    first = text.split("\n", 1)[0]
    delimiter = max(_DELIMITERS, key=first.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    header = [_name(v) for v in next(reader, [])]
    return _records(header, reader)


def _system_of(name: str) -> Optional[str]:
    stem = PurePosixPath(name.replace("\\", "/")).stem
    for source_id, system in PHMSA_SYSTEMS.items():
        if system.stem.fullmatch(stem):
            return source_id
    return None


def _is_data(name: str) -> bool:
    return PurePosixPath(name).suffix.lower() in {".xlsx", ".txt", ".csv"}


def _zip_members(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    return [i for i in archive.infolist() if not i.is_dir() and _is_data(i.filename)]


def _read_stream(name: str, raw: bytes) -> list[dict]:
    if name.lower().endswith(".xlsx"):
        return _read_workbook(io.BytesIO(raw))
    return _read_text(raw)


def read_file(
    path: Path, source_id: str, data: bytes | None = None
) -> tuple[list[dict], str, list[str]]:
    """Records, layout and missing expected columns of one system's file.

    ``path`` is a workbook, a text file, or a ZIP holding exactly one file of
    the system. When ``data`` is given it is used as the file's bytes (a frozen
    input) and ``path`` only supplies the name. Nothing is written to disk.
    """
    path = Path(path)
    system = PHMSA_SYSTEMS[source_id]
    try:
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path if data is None else io.BytesIO(data)) as archive:
                found = [
                    i
                    for i in _zip_members(archive)
                    if _system_of(i.filename) == source_id
                ]
                if len(found) != 1:
                    raise PhmsaFileError(
                        f"needs exactly one {source_id} file in the ZIP; "
                        f"found {len(found)}"
                    )
                if found[0].file_size > MAX_MEMBER_BYTES:
                    raise PhmsaFileError("ZIP member is implausibly large")
                records = _read_stream(found[0].filename, archive.read(found[0]))
        else:
            raw = path.read_bytes() if data is None else data
            records = _read_stream(path.name, raw)
    except PhmsaFileError as exc:
        raise PhmsaFileError(f"{source_id}: {path.name}: {exc}") from None
    except (zipfile.BadZipFile, KeyError) as exc:
        raise PhmsaFileError(f"{source_id}: {path.name}: unreadable: {exc}") from exc
    if not records:
        raise PhmsaFileError(f"{source_id}: {path.name}: no records")
    names = set(records[0])
    if source_id == "phmsa_hazardous_liquid" and CURATED_HEADER <= names:
        return records, LAYOUT_CURATED, []
    missing = [c for c in system.required if c not in names]
    if missing:
        raise PhmsaFileError(
            f"{source_id}: {path.name} lacks required column(s): {'; '.join(missing)}"
        )
    return records, LAYOUT_AGENCY, [c for c in system.expected if c not in names]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _candidates(path: Path) -> tuple[list[str], list[str]]:
    """System ids held by one file of the folder, and the names it skips."""
    if path.suffix.lower() != ".zip":
        got = _system_of(path.name)
        return ([got], []) if got else ([], [path.name])
    try:
        with zipfile.ZipFile(path) as archive:
            names = [i.filename for i in _zip_members(archive)]
    except zipfile.BadZipFile as exc:
        raise PhmsaFileError(f"{path.name}: not a readable ZIP") from exc
    systems = [s for s in map(_system_of, names) if s]
    return systems, [f"{path.name}!{n}" for n in names if not _system_of(n)]


def find_sources(
    folder: Path, *, url: str = LANDING_URL, retrieved_utc: Optional[str] = None
) -> tuple[list[dict], list[str]]:
    """Entries for ``sources.json``, one per system, and the names skipped.

    Every system must be present exactly once. ``retrieved_utc`` is the download
    time; without it the file's modification time is used, which a browser sets
    when it saves the file, and the entry says so.
    """
    folder = Path(folder)
    files = sorted(
        p
        for p in folder.iterdir()
        if p.is_file() and (p.suffix.lower() == ".zip" or _is_data(p.name))
    )
    held: dict[str, list[Path]] = {s: [] for s in PHMSA_SYSTEMS}
    skipped: list[str] = []
    for path in files:
        systems, other = _candidates(path)
        skipped += other
        for source_id in systems:
            held[source_id].append(path)
    missing = [s for s, paths in held.items() if not paths]
    if missing:
        raise PhmsaFileError(f"no file in the folder for: {', '.join(missing)}")
    repeated = [s for s, paths in held.items() if len(paths) > 1]
    if repeated:
        raise PhmsaFileError(f"more than one file for: {', '.join(repeated)}")
    entries = []
    for source_id, (path,) in held.items():
        if retrieved_utc:
            when, basis = _utc(retrieved_utc), "stated"
        else:
            modified = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc)
            when, basis = modified, "file_modified_time"
        entries.append(
            {
                "source_id": source_id,
                "path": str(path.resolve()),
                "url": url,
                "retrieved": when.date().isoformat(),
                "retrieved_utc": when.isoformat(timespec="seconds"),
                "retrieved_basis": basis,
                "sha256": sha256_of(path),
                "title": PHMSA_SYSTEMS[source_id].title,
                "licence": "US federal government work",
            }
        )
    return entries, skipped


def _utc(text: str) -> dt.datetime:
    try:
        when = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise PhmsaFileError(f"not an ISO date and time: {text!r}") from None
    if when.tzinfo is None:
        raise PhmsaFileError("retrieval time needs a UTC offset, for example ...Z")
    return when.astimezone(dt.timezone.utc)
