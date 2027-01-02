"""Read the USWTDB CSV geometry subset without network access."""

import csv
import hashlib
import io
import math
import re
import warnings
import zipfile
from dataclasses import dataclass
from typing import Optional, Tuple, Union

# Release of the retained archive, used when only CSV bytes are supplied.
RELEASE = "9.1 (2026-09-28)"
MEMBER = re.compile(r"uswtdb_v(\d+)_(\d+)_(\d{4})(\d{2})(\d{2})\.csv", re.IGNORECASE)
MAX_CSV_BYTES = 256 * 1024 * 1024
IDENTIFIERS = ("case_id", "faa_ors", "faa_asn", "usgs_pr_id", "eia_id")
MEASUREMENTS = ("t_cap", "t_hh", "t_rd", "t_rsa", "t_ttlh", "xlong", "ylat")
INTEGER = re.compile(r"[0-9]+")
DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


@dataclass(frozen=True)
class USWTDBTurbine:
    """Source field names; kW, meters, square meters and NAD83 decimal degrees."""

    case_id: str
    faa_ors: Optional[str]
    faa_asn: Optional[str]
    usgs_pr_id: Optional[str]
    eia_id: Optional[str]
    t_cap: Optional[int]
    t_hh: Optional[float]
    t_rd: Optional[float]
    t_rsa: Optional[float]
    t_ttlh: Optional[float]
    xlong: float
    ylat: float


@dataclass(frozen=True)
class USWTDBData:
    """Ordered records and provenance for the exact supplied CSV bytes."""

    release: str
    source_sha256: str
    turbines: Tuple[USWTDBTurbine, ...]


def _number(text: str, field: str, line: int) -> Optional[Union[int, float]]:
    required = field in ("xlong", "ylat")
    if text == "" and not required:
        return None
    pattern = INTEGER if field == "t_cap" else DECIMAL
    if not pattern.fullmatch(text):
        raise ValueError(f"line {line}: invalid {field}")
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"line {line}: non-finite {field}")
    if field == "xlong":
        valid = -180 <= value <= 180
    elif field == "ylat":
        valid = -90 <= value <= 90
    else:
        valid = value >= 0
    if not valid:
        raise ValueError(f"line {line}: out-of-range {field}")
    return int(text) if field == "t_cap" else value


def release_key(release: str) -> Tuple[int, int]:
    """Return (major, minor) from a label such as ``9.1 (2026-09-28)``."""
    major, minor = release.split(" ", 1)[0].split(".")
    return int(major), int(minor)


def load_uswtdb_archive(source: bytes) -> USWTDBData:
    """Load the CSV archive as published, taking the release from its member name."""
    try:
        with zipfile.ZipFile(io.BytesIO(source)) as archive:
            found = [(i, MEMBER.fullmatch(i.filename)) for i in archive.infolist()]
            named = [(info, match) for info, match in found if match]
            if len(named) != 1:
                raise ValueError("archive must hold exactly one USWTDB CSV")
            info, match = named[0]
            if info.file_size > MAX_CSV_BYTES:
                raise ValueError("CSV exceeds the size limit")
            raw = archive.read(info)
    except zipfile.BadZipFile as error:
        raise ValueError("source is not a ZIP archive") from error
    major, minor, year, month, day = match.groups()
    return load_uswtdb_csv(raw, f"{int(major)}.{int(minor)} ({year}-{month}-{day})")


def load_uswtdb_csv(source: bytes, release: str = RELEASE) -> USWTDBData:
    """Load local UTF-8 CSV bytes with the USWTDB field contract.

    ``release`` is a label and is not checked against the bytes.

    All supported headers are required; other columns are not exposed. Only
    empty optional cells mean missing. Invalid CSV, duplicate IDs, malformed
    numbers and non-finite values raise ValueError without returning partial data.
    No values are inferred, converted between units or fetched remotely.
    See docs/data/uswtdb.md for the supported schema and provenance limits.
    """
    reader = csv.reader(
        io.StringIO(source.decode("utf-8-sig"), newline=""), strict=True
    )
    turbines = []
    seen = set()
    try:
        header = next(reader, [])
        if len(header) != len(set(header)) or not set(
            IDENTIFIERS + MEASUREMENTS
        ).issubset(header):
            raise ValueError("invalid CSV header: require unique supported columns")
        for cells in reader:
            line = reader.line_num
            if len(cells) != len(header):
                raise ValueError(f"line {line}: inconsistent column count")
            row = dict(zip(header, cells))
            for field in ("case_id", "usgs_pr_id", "eia_id"):
                if (field == "case_id" or row[field] != "") and not INTEGER.fullmatch(
                    row[field]
                ):
                    raise ValueError(f"line {line}: invalid {field}")
            case_id = int(row["case_id"])
            if case_id in seen:
                raise ValueError(f"line {line}: duplicate case_id")
            seen.add(case_id)
            values = {field: row[field] or None for field in IDENTIFIERS}
            values.update(
                {field: _number(row[field], field, line) for field in MEASUREMENTS}
            )
            turbine = USWTDBTurbine(**values)
            hub, tip = turbine.t_hh, turbine.t_ttlh
            if hub is not None and tip is not None and tip < hub:
                raise ValueError(f"line {line}: t_ttlh below t_hh")
            diameter, area = turbine.t_rd, turbine.t_rsa
            if diameter is not None and area is not None:
                expected = math.pi * diameter * diameter / 4
                # The retained release contains discrepancies. Keep the source values.
                # Tolerance: 1% of the calculated area, at least 0.01 m2.
                if abs(area - expected) > max(0.01, 0.01 * expected):
                    warnings.warn(
                        f"line {line}: t_rsa inconsistent with t_rd", stacklevel=2
                    )
            turbines.append(turbine)
    except csv.Error as error:
        raise ValueError(f"line {reader.line_num}: malformed CSV") from error
    if not turbines:
        raise ValueError("CSV contains no turbine records")
    return USWTDBData(release, hashlib.sha256(source).hexdigest(), tuple(turbines))
