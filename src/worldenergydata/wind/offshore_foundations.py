"""Read the curated offshore wind farm foundation CSVs without network access."""

import csv
import datetime
import hashlib
import io
import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, Optional, Tuple, Union

FARM_FIELDS = (
    "farm_id",
    "farm",
    "country",
    "commissioning_year",
    "capacity_mw",
    "turbine_count",
    "water_depth_min_m",
    "water_depth_max_m",
    "foundation_type",
    "pile_diameter_m",
    "pile_length_m",
    "wall_thickness_mm",
    "pile_or_foundation_mass_t",
    "soil_summary",
    "installation_method",
    "hammer_energy_kj",
    "anchor_type",
    "notes",
    "field_sources",
)
SOURCE_FIELDS = ("source_id", "title", "publisher", "url", "accessed")

# Fields that must name a source whenever they are filled in.
SOURCED_FIELDS = FARM_FIELDS[3:16] + ("anchor_type",)

FOUNDATION_TYPES = frozenset(
    (
        "monopile",
        "jacket",
        "tripod",
        "tripile",
        "suction_bucket_jacket",
        "suction_bucket_monopod",
        "gravity",
        "floating_spar",
        "floating_semi",
        "floating_barge",
        "floating_tlp",
        "mixed",
    )
)
INSTALLATION_METHODS = frozenset(
    (
        "driven",
        "vibro",
        "vibro_then_driven",
        "drilled",
        "drive_drill_drive",
        "suction",
        "gravity_placed",
        "anchored_floating",
    )
)

# Inclusive plausibility ranges (SI units) for numeric fields.
RANGES = {
    "commissioning_year": (1991, 2026),
    "capacity_mw": (0.1, 5000.0),
    "turbine_count": (1, 1000),
    "water_depth_min_m": (0.0, 300.0),
    "water_depth_max_m": (0.0, 300.0),
    "pile_diameter_m": (0.5, 15.0),
    "pile_length_m": (1.0, 200.0),
    "wall_thickness_mm": (5.0, 250.0),
    "pile_or_foundation_mass_t": (1.0, 100000.0),
    "hammer_energy_kj": (1.0, 10000.0),
}
INTEGER_FIELDS = frozenset(("commissioning_year", "turbine_count"))

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SOURCE_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
INTEGER = re.compile(r"[0-9]+")
DECIMAL = re.compile(r"[0-9]+(?:\.[0-9]+)?")
URL = re.compile(r"https?://\S+")


@dataclass(frozen=True)
class FoundationSource:
    """One public document cited by the farm records."""

    source_id: str
    title: str
    publisher: str
    url: str
    accessed: datetime.date


@dataclass(frozen=True)
class OffshoreWindFarm:
    """One commissioned offshore wind farm (or separately built phase).

    Units: MW, metres, millimetres, tonnes and kilojoules. ``None`` means the
    value was not published or not found, never zero.
    """

    farm_id: str
    farm: str
    country: str
    commissioning_year: int
    capacity_mw: Optional[float]
    turbine_count: Optional[int]
    water_depth_min_m: Optional[float]
    water_depth_max_m: Optional[float]
    foundation_type: str
    pile_diameter_m: Optional[float]
    pile_length_m: Optional[float]
    wall_thickness_mm: Optional[float]
    pile_or_foundation_mass_t: Optional[float]
    soil_summary: Optional[str]
    installation_method: Optional[str]
    hammer_energy_kj: Optional[float]
    anchor_type: Optional[str]
    notes: Optional[str]
    field_sources: Tuple[Tuple[str, str], ...]

    def sources_for(self, field: str) -> Tuple[str, ...]:
        """Source IDs supporting ``field`` in this record."""
        return tuple(sid for name, sid in self.field_sources if name == field)


@dataclass(frozen=True)
class OffshoreFoundationData:
    """Validated farm records, cited sources and digests of the input bytes."""

    farms: Tuple[OffshoreWindFarm, ...]
    sources: Tuple[FoundationSource, ...]
    farms_sha256: str
    sources_sha256: str


def _rows(source: bytes, fields: Tuple[str, ...], label: str):
    reader = csv.reader(
        io.StringIO(source.decode("utf-8-sig"), newline=""), strict=True
    )
    try:
        header = next(reader, [])
        if tuple(header) != fields:
            raise ValueError(f"invalid {label} header: require {','.join(fields)}")
        for cells in reader:
            if len(cells) != len(header):
                raise ValueError(
                    f"{label} line {reader.line_num}: inconsistent column count"
                )
            yield reader.line_num, dict(zip(header, cells))
    except csv.Error as error:
        raise ValueError(f"{label} line {reader.line_num}: malformed CSV") from error


def _number(text: str, field: str, line: int) -> Optional[Union[int, float]]:
    if text == "":
        return None
    pattern = INTEGER if field in INTEGER_FIELDS else DECIMAL
    if not pattern.fullmatch(text):
        raise ValueError(f"farms line {line}: invalid {field}")
    value = float(text)
    low, high = RANGES[field]
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"farms line {line}: out-of-range {field}")
    return int(text) if field in INTEGER_FIELDS else value


def _load_sources(source: bytes) -> Tuple[FoundationSource, ...]:
    sources = []
    seen = set()
    for line, row in _rows(source, SOURCE_FIELDS, "sources"):
        sid = row["source_id"]
        if not SOURCE_ID.fullmatch(sid):
            raise ValueError(f"sources line {line}: invalid source_id")
        if sid in seen:
            raise ValueError(f"sources line {line}: duplicate source_id")
        seen.add(sid)
        if not row["title"].strip() or not row["publisher"].strip():
            raise ValueError(f"sources line {line}: title and publisher required")
        if not URL.fullmatch(row["url"]):
            raise ValueError(f"sources line {line}: invalid url")
        try:
            accessed = datetime.date.fromisoformat(row["accessed"])
        except ValueError as error:
            raise ValueError(f"sources line {line}: invalid accessed date") from error
        sources.append(
            FoundationSource(sid, row["title"], row["publisher"], row["url"], accessed)
        )
    if not sources:
        raise ValueError("sources CSV contains no records")
    return tuple(sources)


def _field_sources(text: str, line: int, known: set) -> Tuple[Tuple[str, str], ...]:
    pairs = []
    for item in text.split(";"):
        field, sep, sid = item.partition(":")
        if not sep or field not in SOURCED_FIELDS:
            raise ValueError(f"farms line {line}: invalid field_sources entry")
        if sid not in known:
            raise ValueError(f"farms line {line}: unknown source_id {sid}")
        if (field, sid) in pairs:
            raise ValueError(f"farms line {line}: duplicate field_sources entry")
        pairs.append((field, sid))
    return tuple(pairs)


def load_offshore_foundations(
    farms_csv: bytes, sources_csv: bytes
) -> OffshoreFoundationData:
    """Load local UTF-8 farm and source CSV bytes with strict validation.

    Both headers must match the published column order exactly. Empty cells
    mean not published or not found. Every filled engineering field must cite
    at least one source_id present in the sources CSV, numbers must be plain
    non-negative decimals inside the plausibility ranges, and enumerated
    fields must use the documented vocabulary. Any violation raises
    ValueError without returning partial data. Nothing is fetched remotely.
    """
    sources = _load_sources(sources_csv)
    known = {s.source_id for s in sources}
    farms = []
    seen = set()
    for line, row in _rows(farms_csv, FARM_FIELDS, "farms"):
        fid = row["farm_id"]
        if not SLUG.fullmatch(fid):
            raise ValueError(f"farms line {line}: invalid farm_id")
        if fid in seen:
            raise ValueError(f"farms line {line}: duplicate farm_id")
        seen.add(fid)
        optional_text = ("soil_summary", "installation_method", "anchor_type", "notes")
        for field in ("country", *optional_text):
            row[field] = row[field].strip()
        for field in ("farm", "country", "commissioning_year", "foundation_type"):
            if not row[field].strip():
                raise ValueError(f"farms line {line}: {field} required")
        if row["foundation_type"] not in FOUNDATION_TYPES:
            raise ValueError(f"farms line {line}: invalid foundation_type")
        method = row["installation_method"]
        if method and method not in INSTALLATION_METHODS:
            raise ValueError(f"farms line {line}: invalid installation_method")
        floating = row["foundation_type"].startswith("floating_")
        if (
            method == "anchored_floating"
            and not floating
            and row["foundation_type"] != "mixed"
        ):
            raise ValueError(
                f"farms line {line}: anchored_floating on fixed foundation"
            )
        if row["anchor_type"] and not floating:
            raise ValueError(f"farms line {line}: anchor_type is for floating only")
        values = {field: _number(row[field], field, line) for field in RANGES}
        low, high = values["water_depth_min_m"], values["water_depth_max_m"]
        if low is not None and high is not None and low > high:
            raise ValueError(f"farms line {line}: water_depth_min_m above max")
        if not row["field_sources"]:
            raise ValueError(f"farms line {line}: field_sources required")
        pairs = _field_sources(row["field_sources"], line, known)
        cited = {field for field, _ in pairs}
        for field in SOURCED_FIELDS:
            if row[field] and field not in cited:
                raise ValueError(f"farms line {line}: {field} has no source")
            if field in cited and not row[field]:
                raise ValueError(f"farms line {line}: source cited for empty {field}")
        text = {field: row[field] or None for field in optional_text}
        farms.append(
            OffshoreWindFarm(
                farm_id=fid,
                farm=row["farm"],
                country=row["country"],
                foundation_type=row["foundation_type"],
                field_sources=pairs,
                **values,
                **text,
            )
        )
    if not farms:
        raise ValueError("farms CSV contains no records")
    return OffshoreFoundationData(
        tuple(farms),
        sources,
        hashlib.sha256(farms_csv).hexdigest(),
        hashlib.sha256(sources_csv).hexdigest(),
    )


def summarize_offshore_foundations(
    data: OffshoreFoundationData,
) -> Dict[str, Dict[str, int]]:
    """Counts by foundation type and country, plus filled rows per field."""
    farms = data.farms
    coverage = {
        field: sum(getattr(farm, field) is not None for farm in farms)
        for field in FARM_FIELDS[3:18]
    }
    return {
        "rows": {"total": len(farms)},
        "by_foundation_type": dict(
            sorted(Counter(f.foundation_type for f in farms).items())
        ),
        "by_country": dict(sorted(Counter(f.country for f in farms).items())),
        "field_coverage": coverage,
    }
