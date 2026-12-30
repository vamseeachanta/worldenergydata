# ABOUTME: SubseaIQ field loader + BSEE crosswalk (block-keyed join).
# ABOUTME: Issue #569 (epic #567) — normalize SubseaIQ fields → FieldConcept + BSEE link.
"""
worldenergydata.field_development.subseaiq
==========================================

Loads the SubseaIQ-derived field catalog (the normalized
``data/modules/offshore_assets/curated/fields.csv``) into the playbook's
:class:`FieldConcept` model, and crosswalks it to BSEE.

**The join key is the BOEM block, not the field name.** BSEE OGOR-A identifies
each field by an area+block code (e.g. ``GC254`` = Green Canyon 254), so
matching on field *name* fails (BSEE doesn't name deepwater fields). Matching on
the SubseaIQ ``BLOCK`` column — parsed to ``(area_abbrev, block_number)`` —
connects them. Empirically ~22%+ of SubseaIQ GoM fields match the OGOR field-code
set (rises with more OGOR years / a fuller area map; undeveloped discoveries
never appear in production data).

The historical data set is held privately pending redistribution-terms review.
Default reads use the configured offshore asset catalog.
"""

from __future__ import annotations

import csv
import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from worldenergydata.field_development.catalog_validation_common import require
from worldenergydata.field_development.data_availability import require_available_source
from worldenergydata.field_development.enums import ConceptType, FluidType
from worldenergydata.field_development.models import FieldConcept
from worldenergydata.field_development.site_environment import _has_text
from worldenergydata.private_data import offshore_assets_dir

# BOEM Gulf-of-Mexico planning-area name → official abbreviation.
# https://www.data.boem.gov/Main/HtmlPage.aspx?page=ogorAFields
AREA_ABBR: dict[str, str] = {
    "MISSISSIPPI CANYON": "MC",
    "GREEN CANYON": "GC",
    "KEATHLEY CANYON": "KC",
    "GARDEN BANKS": "GB",
    "EAST CAMERON": "EC",
    "WALKER RIDGE": "WR",
    "ATWATER VALLEY": "AT",
    "EWING BANK": "EW",
    "SHIP SHOAL": "SS",
    "SOUTH TIMBALIER": "ST",
    "VIOSCA KNOLL": "VK",
    "WEST CAMERON": "WC",
    "ALAMINOS CANYON": "AC",
    "DESOTO CANYON": "DC",
    "WEST DELTA": "WD",
    "SOUTH MARSH ISLAND": "SM",
    "EUGENE ISLAND": "EI",
    "GRAND ISLE": "GI",
    "MAIN PASS": "MP",
    "VERMILION": "VR",
    "HIGH ISLAND": "HI",
    "MUSTANG ISLAND": "MU",
    "MATAGORDA ISLAND": "MI",
    "LUND": "LU",
    "SOUTH PASS": "SP",
    "SOUTH PELTO": "PL",
    "BRETON SOUND": "BS",
    "EAST BREAKS": "EB",
    "LLOYD RIDGE": "LL",
    "DE SOTO CANYON": "DC",
    "GALVESTON": "GA",
    "SABINE PASS LA": "SA",
    "SABINE PASS LOUISIANA": "SA",
    "SABINE PASS TX": "SX",
    "SABINE PASS TEXAS": "SX",
    "PORT ISABEL": "PI",
    "CORPUS CHRISTI": "CC",
}


def _curated_dir() -> Path:
    return offshore_assets_dir() / "curated"


def _curated_fields_path(csv_path: Optional[Path] = None) -> Path:
    if csv_path is not None:
        return require_available_source(csv_path)
    return _curated_dir() / "fields.csv"


# SubseaIQ production-facility HOST_TYPE → playbook ConceptType.
HOST_TYPE_MAP: dict[str, ConceptType] = {
    "FIXED PLATFORM": ConceptType.FIXED_JACKET,
    "COMPLIANT TOWER": ConceptType.COMPLIANT_TOWER,
    "TLP": ConceptType.TLP,
    "MINI-TLP": ConceptType.TLP,
    "SPAR": ConceptType.SPAR,
    "DDCV": ConceptType.SPAR,  # deep-draft caisson vessel ≈ spar
    "SEMISUB": ConceptType.SEMISUB_FPS,
    "FPU/FPS": ConceptType.SEMISUB_FPS,
    "FPSO": ConceptType.FPSO,
    "FLNG": ConceptType.FLNG,
    "SUBSEA TIEBACK": ConceptType.SUBSEA_TIEBACK,
}

# When a field has several facilities, this priority picks its concept: a
# subsea-tieback facility means the field is *produced via tieback* (it ties
# back to a host), so that wins over the host's own type.
_CONCEPT_PRIORITY = [
    ConceptType.SUBSEA_TIEBACK,
    ConceptType.FPSO,
    ConceptType.SPAR,
    ConceptType.TLP,
    ConceptType.SEMISUB_FPS,
    ConceptType.FIXED_JACKET,
    ConceptType.FLNG,
    ConceptType.COMPLIANT_TOWER,
]


@dataclass(frozen=True)
class CrosswalkRow:
    """One SubseaIQ→BSEE crosswalk result."""

    field_name: str
    block: str
    bsee_block_key: Optional[str]  # e.g. "GC254", or None if unparseable
    matched: bool
    match_type: str  # "block" | "none" | "unparsed"


def bsee_block_key(block: str | None) -> Optional[tuple[str, int]]:
    """Parse a SubseaIQ BLOCK string to a BSEE ``(area_abbrev, block_number)`` key.

    Handles full area names ("Green Canyon 254"), already-abbreviated codes
    ("MC26"), and multi-block fields ("Mississippi Canyon 108, 109",
    "Green Canyon 823 / Green Canyon 867", "Garden Banks 344 East" → first
    block). A full area name may carry an annotation after its first block;
    a two-letter code may not. Refused: non-text, a first block number
    followed directly by a decimal point, a Unicode letter or digit, or a
    combining mark ("254.5", "254A", "277L", "65" + U+FF12), and any "?"
    before the first comma ("Alaminos Canyon 903?" is an uncertain
    designation). Zero-padding is normalized via integer block numbers.
    Two-letter codes need a separate area lookup to establish Gulf
    geography. Sabine Pass requires a state, e.g. "Sabine Pass LA 17".
    """
    if not _has_text(block):
        return None
    first = block.partition(",")[0].strip()
    if "?" in first:  # "Alaminos Canyon 903?" is an uncertain designation.
        return None
    # Only a two-letter abbreviation can run directly into the number. The
    # number may not run on into a decimal point, a Unicode letter or digit,
    # or a combining mark ("254.5", "277L", "65" + U+FF12); an annotation
    # after a separator ("/298", " East") is kept.
    match = re.match(
        r"([A-Z]{2}|[A-Z][A-Z ]*[A-Z]\s+)([0-9]+)(.*)",
        first,
        re.ASCII | re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return None
    after = match[3][:1]
    if after and (after == "." or unicodedata.category(after)[0] in "LMN"):
        return None
    area = match[1].strip().upper()
    if len(area) == 2:
        if match[3].strip():  # "PL 218 - 6706/12": codes take no annotation.
            return None
    else:
        # "Main Pass Block 123", "Galveston Area 255".
        area = re.sub(r"\b(BLOCK|AREA|LEASE)\b", " ", area)
        area = " ".join(area.split())
        if area not in AREA_ABBR:
            return None
        area = AREA_ABBR[area]
    try:
        return area, int(match[2])
    except ValueError:  # Exceeds Python's integer conversion limit.
        return None


def region_from_block(country: str | None, block: str | None) -> str | None:
    """Refine US text to the Gulf only for a known BSEE area and block.

    Missing or non-text country gives no location. A missing, malformed or
    unknown block leaves the supplied country alone.
    """
    if not _has_text(country):
        return None
    if country.strip().casefold() == "us":
        key = bsee_block_key(block)
        if key is not None and key[0] in AREA_ABBR.values():
            return "Gulf of Mexico"
    return country


def key_to_code(key: tuple[str, int]) -> str:
    """Render a parsed key back to a BSEE-style field code, e.g. ('GC', 254)→'GC254'."""
    return f"{key[0]}{key[1]}"


def _fluid_from_reserve_type(reserve_type: str) -> Optional[FluidType]:
    s = (reserve_type or "").lower()
    if "condensate" in s:
        return FluidType.CONDENSATE
    if "oil" in s and "gas" in s:
        return FluidType.OIL  # oil-primary for mixed
    if "oil" in s:
        return FluidType.OIL
    if "gas" in s:
        return FluidType.GAS
    return None


def _year(text: str) -> Optional[int]:
    m = re.search(r"(19|20)\d{2}", str(text or ""))
    return int(m.group(0)) if m else None


def _water_depth(text: Optional[str]) -> Optional[float]:
    raw = (text or "").strip()
    if "," in raw:
        if re.fullmatch(r"[+-]?\d{1,3},\d{3}", raw):
            raise ValueError(f"ambiguous WATER_DEPTH_M {raw!r}, use a decimal point")
        if re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?", raw):
            raw = raw.replace(",", "")
        elif re.fullmatch(r"[+-]?\d+,\d+", raw):
            raw = raw.replace(",", ".")
        else:
            raise ValueError(f"invalid WATER_DEPTH_M {raw!r}")
    try:
        depth = float(raw)
    except ValueError:
        return None
    return depth if math.isfinite(depth) else None


def _load_facility_picks(
    facilities_csv: Optional[Path] = None,
) -> dict[str, tuple[Optional["ConceptType"], Optional[str]]]:
    """Map field-id → (concept_type, operator) from production_facilities.csv.

    A field may have several facilities; the concept is chosen by
    :data:`_CONCEPT_PRIORITY` (subsea-tieback wins — the field ties back to a host).
    Returns ``{field_id: (ConceptType|None, operator|None)}``.
    """
    path = (
        require_available_source(facilities_csv)
        if facilities_csv is not None
        else _curated_dir() / "production_facilities.csv"
    )
    picks: dict[str, tuple[Optional[ConceptType], Optional[str]]] = {}
    by_field: dict[str, list[tuple[int, ConceptType, Optional[str]]]] = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            fid = (row.get("FACILITY_ID") or "").strip()
            ct = HOST_TYPE_MAP.get((row.get("HOST_TYPE") or "").strip().upper())
            if not fid or ct is None:
                continue
            by_field.setdefault(fid, []).append(
                (_CONCEPT_PRIORITY.index(ct), ct, (row.get("OPERATOR") or None))
            )
    for fid, cands in by_field.items():
        _, ct, op = min(cands, key=lambda t: t[0])
        picks[fid] = (ct, op)
    return picks


def load_subseaiq_fields(
    csv_path: Optional[Path] = None,
    enrich_facilities: bool = False,
    facilities_csv: Optional[Path] = None,
) -> list[FieldConcept]:
    """Load the normalized SubseaIQ field catalog as :class:`FieldConcept` objects.

    Args:
        csv_path: Path or nonblank path string for fields.csv. None selects
            the configured catalog.
        enrich_facilities: Python bool. True joins facility labels and operators
            by project ID and resolves US regions from BLOCK for host matching.
            False retains COUNTRY for callers with their own block evidence.
        facilities_csv: Same path rules for production_facilities.csv.

    Returns:
        One :class:`FieldConcept` per field (rows with an empty name are skipped).
    """
    return [
        field
        for _, field in iter_field_blocks(csv_path, enrich_facilities, facilities_csv)
    ]


def iter_field_blocks(
    csv_path: Optional[Path] = None,
    enrich_facilities: bool = False,
    facilities_csv: Optional[Path] = None,
) -> Iterable[tuple[str, FieldConcept]]:
    """Yield the raw block and field using the load_subseaiq_fields input rules.

    Paths are nonblank strings or Path objects without NUL characters.
    None selects the configured source. Only a Python bool can enable the facility join.
    """
    for source in (csv_path, facilities_csv):
        require(
            source is None
            or (
                isinstance(source, (str, Path))
                and _has_text(str(source))
                and "\x00" not in str(source)
            ),
            "expected a nonblank CSV path",
        )
    require(isinstance(enrich_facilities, bool), "enrich_facilities must be a bool")
    path = _curated_fields_path(csv_path)
    default_source = "SubseaIQ (og-website-db, ~2014)" if csv_path is None else None
    picks = _load_facility_picks(facilities_csv) if enrich_facilities else {}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            name = (row.get("FIELD_NAME") or "").strip()
            if not name:
                continue
            fid = (row.get("FIELD_ID") or "").strip()
            concept_type, operator = picks.get(fid, (None, None))
            block = (row.get("BLOCK") or "").strip()
            region = row.get("COUNTRY") or None
            if enrich_facilities:
                region = region_from_block(region, block)
            yield block, FieldConcept(
                name=name,
                operator=operator,
                region=region,
                water_depth_m=_water_depth(row.get("WATER_DEPTH_M")),
                fluid_type=_fluid_from_reserve_type(row.get("RESERVE_TYPE", "")),
                concept_type=concept_type,
                year_first_oil=_year(row.get("PRODUCTION_START")),
                data_source=(row.get("DATA_SOURCE") or "").strip() or default_source,
            )


def build_bsee_crosswalk(
    bsee_field_codes: Iterable[str],
    csv_path: Optional[Path] = None,
    gom_only: bool = True,
) -> list[CrosswalkRow]:
    """Crosswalk SubseaIQ fields to BSEE field codes on the BOEM block key.

    Args:
        bsee_field_codes: BSEE field codes (e.g. OGOR-A field-code column values
            like ``"GC254"``, ``"WD030"``). Parsed to ``(area, block)`` keys.
        csv_path: ``fields.csv`` path; defaults to the configured catalog.
        gom_only: If True (default), only crosswalk rows flagged US_GOM.

    Returns:
        One :class:`CrosswalkRow` per (GoM) SubseaIQ field.
    """
    path = _curated_fields_path(csv_path)
    bsee_keys = {bsee_block_key(c) for c in bsee_field_codes}
    bsee_keys.discard(None)

    rows: list[CrosswalkRow] = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            name = (row.get("FIELD_NAME") or "").strip()
            if not name:
                continue
            is_gulf = (row.get("US_GOM_FLAG") or "").strip() == "Y"
            if gom_only and not is_gulf:
                continue
            block = (row.get("BLOCK") or "").strip()
            key = bsee_block_key(block) if is_gulf else None
            if key is None:
                rows.append(CrosswalkRow(name, block, None, False, "unparsed"))
                continue
            matched = key in bsee_keys
            rows.append(
                CrosswalkRow(
                    name,
                    block,
                    key_to_code(key),
                    matched,
                    "block" if matched else "none",
                )
            )
    return rows


def crosswalk_summary(rows: list[CrosswalkRow]) -> dict[str, int]:
    """Aggregate counts for a crosswalk run (total / matched / unparsed)."""
    return {
        "total": len(rows),
        "matched": sum(r.matched for r in rows),
        "unparsed": sum(r.match_type == "unparsed" for r in rows),
    }
