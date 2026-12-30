# ABOUTME: SubseaIQ field loader + BSEE crosswalk (block-keyed join).
# ABOUTME: Issue #569 (epic #567) — normalize SubseaIQ fields → FieldConcept + BSEE link.
"""
worldenergydata.field_development.subseaiq
==========================================

Loads the SubseaIQ-derived field catalog (the public
``data/modules/offshore_assets/curated/world_fields_2014.csv``) into the playbook's
:class:`FieldConcept` model, and crosswalks it to BSEE.

**The join key is the BOEM block, not the field name.** BSEE OGOR-A identifies
each field by an area+block code (e.g. ``GC254`` = Green Canyon 254), so
matching on field *name* fails (BSEE doesn't name deepwater fields). Matching on
the SubseaIQ ``BLOCK`` column — parsed to ``(area_abbrev, block_number)`` —
connects them. The public Gulf filter requires positive block evidence.

By default the readers use the public 2014 world field list,
``data/modules/offshore_assets/curated/world_fields_2014.csv`` with
``world_facilities_2014.csv``: compiled by AceEngineer from public web pages,
every row citing its subseaiq.com page, snapshot 7 August 2014. See WORLD_FIELDS_2014.md
for corrections and gaps. ``WORLDENERGYDATA_OFFSHORE_ASSETS_DIR`` or
``WORLDENERGYDATA_PRIVATE_DATA_DIR`` selects a private catalog instead
(``curated/fields.csv`` and ``curated/production_facilities.csv``).
"""

from __future__ import annotations

import csv
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from worldenergydata.field_development.data_availability import require_available_source
from worldenergydata.field_development.enums import ConceptType, FluidType
from worldenergydata.field_development.models import FieldConcept
from worldenergydata.field_development.site_environment import _finite_number
from worldenergydata.private_data import offshore_assets_dir

# BOEM Gulf-of-Mexico planning-area name → official abbreviation.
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
    "SIGSBEE ESCARPMENT": "SE",
    "SOUTH PASS": "SP",
    "SOUTH PELTO": "PL",
    "BRETON SOUND": "BS",
    "EAST BREAKS": "EB",
    "LLOYD RIDGE": "LL",
    "DE SOTO CANYON": "DC",
    "GALVESTON": "GA",
    "SABINE PASS": "SB",
    "PORT ISABEL": "PI",
    "CORPUS CHRISTI": "MU",
}


PUBLIC_CURATED = Path(__file__).resolve().parent
if not (PUBLIC_CURATED / "world_fields_2014.csv").is_file():
    # Source checkout and editable installations use the canonical data files.
    PUBLIC_CURATED = PUBLIC_CURATED.parents[2] / "data/modules/offshore_assets/curated"
PUBLIC_FIELDS = PUBLIC_CURATED / "world_fields_2014.csv"
PUBLIC_FACILITIES = PUBLIC_CURATED / "world_facilities_2014.csv"
PUBLIC_SOURCE = (
    "AceEngineer 2014 world field list (public web pages, subseaiq.com, "
    "snapshot 2014-08-07)"
)
PRIVATE_SOURCE = "SubseaIQ (og-website-db, ~2014)"
PRIVATE_SETTINGS = (
    "WORLDENERGYDATA_OFFSHORE_ASSETS_DIR",
    "WORLDENERGYDATA_PRIVATE_DATA_DIR",
)


def _private_selected() -> bool:
    """True when a setting names a private catalog; the public table is the default."""
    return any(os.environ.get(name) for name in PRIVATE_SETTINGS)


def _curated_dir() -> Path:
    return offshore_assets_dir() / "curated"


def _curated_fields_path(csv_path: Optional[Path] = None) -> Path:
    if csv_path is not None:
        return require_available_source(csv_path)
    if _private_selected():
        return _curated_dir() / "fields.csv"
    return PUBLIC_FIELDS


def _row_id(row: dict) -> str:
    """Project id shared by fields and facilities (private or public column name)."""
    for column in ("FIELD_ID", "FACILITY_ID", "SOURCE_PROJECT_ID"):
        value = (row.get(column) or "").strip()
        if value:
            return value
    return ""


def _is_gom(row: dict) -> bool:
    """CSV text row with an explicit Gulf flag or a US Gulf lease block."""
    flag = row.get("US_GOM_FLAG")
    if flag is not None:
        return isinstance(flag, str) and flag.strip() == "Y"
    country, block = row.get("COUNTRY_CODE"), row.get("BLOCK")
    if (
        not isinstance(country, str)
        or country.strip() != "US"
        or not isinstance(block, str)
    ):
        return False
    key = bsee_block_key(block)
    if key and key[0] in AREA_ABBR.values():
        return True
    # Gulf leases in the snapshot without an unambiguous numeric BOEM key.
    return bool(
        re.fullmatch(
            r"(?:HIGH ISLAND A[0-9]+|LOUISIANA STATE 340|MISSISSIPPI 431)",
            block.split(",")[0].strip().upper(),
        )
    )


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


def bsee_block_key(block: str) -> Optional[tuple[str, int]]:
    """Parse a SubseaIQ BLOCK string to a BSEE ``(area_abbrev, block_number)`` key.

    Handles full area names ("Green Canyon 254"), already-abbreviated codes
    ("MC26"), and multi-block fields ("Mississippi Canyon 108, 109" → first
    block). Zero-padding is normalized via integer block numbers. Returns None
    if no GoM area/block can be parsed (e.g. a North Sea "PL 218" licence).
    """
    if not block:
        return None
    s = str(block).upper().split(",")[0].strip()
    # Full area name + number. Drop stray "BLOCK"/"AREA"/"LEASE" filler words
    # ("Main Pass Block 123", "Galveston Area 255").
    m = re.match(r"([A-Z][A-Z ]+?)\s+0*(\d+)", s)
    if m:
        area = re.sub(r"\b(BLOCK|AREA|LEASE)\b", " ", m.group(1)).strip()
        area = re.sub(r"\s+", " ", area)
        if area in AREA_ABBR:
            return (AREA_ABBR[area], int(m.group(2)))
    # Already-abbreviated two-letter code + number ("MC26", "GC 254").
    m2 = re.match(r"([A-Z]{2})\s*0*(\d+)$", s)
    if m2:
        return (m2.group(1), int(m2.group(2)))
    return None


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


def _float(text: object) -> Optional[float]:
    """Positive finite depth or None. Accept real scalars and decimal CSV text."""
    if isinstance(text, str):
        text = text.strip()
        if not re.fullmatch(
            r"\+?(?:(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?",
            text,
        ):
            return None
        text = text.replace(",", "")
    elif isinstance(text, (bool, np.timedelta64)) or not isinstance(
        text, (int, float, np.integer, np.floating)
    ):
        return None
    try:
        value = float(text)
    except OverflowError:
        return None
    return value if _finite_number(value) and value > 0 else None


def _load_facility_picks(
    facilities_csv: Optional[Path] = None,
) -> dict[str, tuple[Optional["ConceptType"], Optional[str]]]:
    """Map project id → (concept_type, operator) from the facility table.

    A field may have several facilities; the concept is chosen by
    :data:`_CONCEPT_PRIORITY` (subsea-tieback wins — the field ties back to a host).
    Returns ``{field_id: (ConceptType|None, operator|None)}``.
    """
    if facilities_csv is not None:
        path = require_available_source(facilities_csv)
    elif _private_selected():
        path = _curated_dir() / "production_facilities.csv"
    else:
        path = PUBLIC_FACILITIES
    picks: dict[str, tuple[Optional[ConceptType], Optional[str]]] = {}
    by_field: dict[str, list[tuple[int, ConceptType, Optional[str]]]] = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            fid = _row_id(row)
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
        csv_path: Path to a field table; defaults to the public 2014 table, or
            to ``curated/fields.csv`` of a private catalog a setting selects.
        enrich_facilities: If True, join the facility table on the project id
            to fill ``concept_type`` (from HOST_TYPE) and ``operator``.
        facilities_csv: Override path for the facilities file.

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
    """Keep the source block alongside each field for block-specific joins."""
    path = _curated_fields_path(csv_path)
    source = PUBLIC_SOURCE if path == PUBLIC_FIELDS else PRIVATE_SOURCE
    picks = _load_facility_picks(facilities_csv) if enrich_facilities else {}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            name = (row.get("FIELD_NAME") or "").strip()
            if not name:
                continue
            fid = _row_id(row)
            concept_type, operator = picks.get(fid, (None, None))
            fluid = row.get("RESERVE_TYPE")
            if fluid is None:
                fluid = (row.get("FLUID") or "").replace("_", "/")
            first_oil = row.get("PRODUCTION_START")
            if first_oil is None:
                first_oil = row.get("FIRST_PRODUCTION_YEAR")
            yield (row.get("BLOCK") or "").strip(), FieldConcept(
                name=name,
                operator=operator,
                region=(row.get("COUNTRY") or None),
                water_depth_m=_float(row.get("WATER_DEPTH_M")),
                fluid_type=_fluid_from_reserve_type(fluid),
                concept_type=concept_type,
                year_first_oil=_year(first_oil),
                data_source=source,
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
        csv_path: Field table path; defaults as for :func:`load_subseaiq_fields`.
        gom_only: If True (default), only US Gulf rows: ``US_GOM_FLAG`` is ``Y``
            where the column exists, otherwise a US Gulf block is required.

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
            if gom_only and not _is_gom(row):
                continue
            block = (row.get("BLOCK") or "").strip()
            key = bsee_block_key(block)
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
