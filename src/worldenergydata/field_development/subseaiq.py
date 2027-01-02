# ABOUTME: SubseaIQ field loader + BSEE crosswalk (block-keyed join).
# ABOUTME: Issue #569 (epic #567) — normalize SubseaIQ fields → FieldConcept + BSEE link.
"""
worldenergydata.field_development.subseaiq
==========================================

Loads the SubseaIQ-derived field catalog (the public
``data/modules/offshore_assets/curated/world_fields_2014.csv``) into the playbook's
:class:`FieldConcept` model, and crosswalks it to BSEE.

The crosswalk parses the first ``BLOCK`` into an area and block number
(e.g. ``GC254`` for Green Canyon 254). An exact code match is a candidate.
A BOEM field may span several blocks, and names can recur on other leases.

By default the readers use the public 2014 world field list,
``data/modules/offshore_assets/curated/world_fields_2014.csv``, compiled by AceEngineer
from public web pages, each row citing its subseaiq.com page,
snapshot 7 August 2014. The public
table leaves suspect depths blank. ``WORLDENERGYDATA_OFFSHORE_ASSETS_DIR`` or
``WORLDENERGYDATA_PRIVATE_DATA_DIR`` selects a private catalog instead
(``curated/fields.csv`` and ``curated/production_facilities.csv``).
"""

from __future__ import annotations

import csv
import os
import re
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, files
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from worldenergydata.field_development.catalog_validation_common import require
from worldenergydata.field_development.catalog_validation_evidence import validate_date
from worldenergydata.field_development.data_availability import require_available_source
from worldenergydata.field_development.enums import ConceptType, FluidType
from worldenergydata.field_development.models import FieldConcept
from worldenergydata.field_development.site_environment import _finite_number, _has_text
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
    "SOUTH PASS": "SP",
    "SOUTH PELTO": "PL",
    "BRETON SOUND": "BS",
    "EAST BREAKS": "EB",
    "LLOYD RIDGE": "LL",
    "DE SOTO CANYON": "DC",
    "GALVESTON": "GA",
    "SABINE PASS": "SB",
    "SIGSBEE ESCARPMENT": "SE",
    "PORT ISABEL": "PI",
    "CORPUS CHRISTI": "MU",
}


def _public_curated(local: Path) -> Path:
    """Folder of the public field tables: the checkout, else the installed wheel.

    Without the checkout table and without an installed distribution, the
    checkout path is returned and the loaders find no public table.
    """
    if (local / "world_fields_2014.csv").is_file():
        return local
    try:
        entries = files("worldenergydata") or ()
    except PackageNotFoundError:
        return local
    # Wheel installers record the final data-files location (prefix, user
    # site or --target) relative to the installed distribution.
    for entry in entries:
        if entry.match(
            "share/worldenergydata/offshore_assets/curated/world_fields_2014.csv"
        ):
            return Path(entry.locate()).parent
    return local


PUBLIC_CURATED = _public_curated(
    Path(__file__).resolve().parents[3] / "data/modules/offshore_assets/curated"
)
PUBLIC_FIELDS = PUBLIC_CURATED / "world_fields_2014.csv"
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
    """Accept a CSV dict with text flag Y or, absent a flag, US and a Gulf block."""
    if not isinstance(row, dict):
        return False
    if "US_GOM_FLAG" in row:
        flag = row["US_GOM_FLAG"]
        return _has_text(flag) and flag.strip() == "Y"
    country, block = row.get("COUNTRY_CODE"), row.get("BLOCK")
    if not (_has_text(country) and country.strip() == "US" and _has_text(block)):
        return False
    # These complete snapshot labels identify a Gulf area but do not pass
    # the strict block parser. Never infer a numeric match from a qualifier.
    if block.strip().upper() in {
        "GARDEN BANKS 344 EAST",
        "GARDEN BANKS 344 WEST",
        "GALVESTON AREA 277L",
        "LLOYD RIDGE 1/2",
        "GREEN CANYON 823 / GREEN CANYON 867",
        "MISSISSIPPI CANYON 519 (WELL #1), 563",
        "MISSISSIPPI CANYON 519 (WELL #2)",
        "GREEN CANYON 727/728",
    }:
        return True
    # State lease, shortened canyon name and High Island A blocks have no
    # ordinary numeric BOEM key. Do not invent a key for these rows.
    first = block.upper().split(",")[0].strip()
    if first in {"LOUISIANA STATE 340", "MISSISSIPPI 431"} or re.fullmatch(
        r"HIGH ISLAND A[0-9]+", first
    ):
        return True
    key = bsee_block_key(first)
    return key is not None and key[0] in AREA_ABBR.values()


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
    ("MC26"), and multi-block fields ("Mississippi Canyon 108, 109" → first
    block). Zero-padding is normalized via integer block numbers. Non-text or
    an incomplete first block returns None. Two-letter codes need a separate
    area lookup to establish Gulf geography.
    """
    if not _has_text(block):
        return None
    first = block.partition(",")[0].strip()
    # Only a two-letter abbreviation can run directly into the number.
    match = re.fullmatch(
        r"([A-Z]{2}|[A-Z][A-Z ]*[A-Z]\s+)([0-9]+)", first, re.ASCII | re.IGNORECASE
    )
    if not match:
        return None
    area = match[1].strip().upper()
    if len(area) != 2:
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


_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def _year(text: object) -> Optional[int]:
    """Accept a 19xx/20xx year as an int, "YYYY", an ISO day "YYYY-MM-DD",
    or the catalogue's month form "Jul 1997" (English three-letter month).
    """
    if isinstance(text, np.generic) and text.dtype.kind in "iu":
        text = int(text)
    if type(text) is int:
        return text if 1900 <= text <= 2099 else None
    if not _has_text(text):
        return None
    text = text.strip()
    month = re.fullmatch(r"([A-Za-z]{3}) ((?:19|20)[0-9]{2})", text)
    if month:
        name = month.group(1).title()
        if name not in _MONTHS:
            return None
        iso = f"{month.group(2)}-{_MONTHS.index(name) + 1:02d}"
        validate_date({"precision": "month", "event_date": iso})
        return int(month.group(2))
    if not re.fullmatch(r"(19|20)[0-9]{2}(-[0-9]{2}-[0-9]{2})?", text):
        return None
    if len(text) == 10:
        try:
            validate_date({"precision": "day", "event_date": text})
        except ValueError:
            return None
    return int(text[:4])


def _float(text: object) -> Optional[float]:
    """Positive finite depth or None. Accept decimal CSV text (optional
    thousands groups), Python and NumPy integers and floats, never durations.
    """
    if isinstance(text, str):
        text = text.strip()
        if not re.fullmatch(
            r"[+]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:[.][0-9]+)?(?:[Ee][+-]?[0-9]+)?",
            text,
        ):
            return None
        text = float(text.replace(",", ""))
    elif isinstance(text, np.generic) and text.dtype.kind in "iuf":
        text = float(text)
    return float(text) if _finite_number(text) and text > 0 else None


def _load_facility_picks(
    facilities_csv: Optional[Path] = None,
) -> dict[str, tuple[Optional["ConceptType"], Optional[str]]]:
    """Read a nonblank CSV path (str or Path), or None for a private setting.

    Without either input there are no operator or concept labels.

    A field may have several facilities; the concept is chosen by
    :data:`_CONCEPT_PRIORITY` (subsea-tieback wins — the field ties back to a host).
    Returns ``{field_id: (ConceptType|None, operator|None)}``.
    """
    if facilities_csv is not None:
        path = require_available_source(facilities_csv)
    elif _private_selected():
        path = _curated_dir() / "production_facilities.csv"
    else:
        return {}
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
        csv_path: Path or nonblank path string for fields.csv. None selects
            the configured catalog.
        enrich_facilities: Python bool. True joins facility labels and operators
            by project ID and resolves US regions from BLOCK for host matching.
            False retains COUNTRY for callers with their own block evidence.
        facilities_csv: Same path rules for production_facilities.csv.
            No companion is bundled. With no path or private setting, operator
            and concept remain absent even when resolving regions.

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
    public = path.resolve() == PUBLIC_FIELDS.resolve()
    source = PUBLIC_SOURCE if public else PRIVATE_SOURCE
    picks = _load_facility_picks(facilities_csv) if enrich_facilities else {}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            name = (row.get("FIELD_NAME") or "").strip()
            if not name:
                continue
            fid = _row_id(row)
            concept_type, operator = picks.get(fid, (None, None))
            block = (row.get("BLOCK") or "").strip()
            region = row.get("COUNTRY") or None
            if enrich_facilities:
                region = region_from_block(region, block)
            yield block, FieldConcept(
                name=name,
                operator=operator,
                region=region,
                water_depth_m=_float(row.get("WATER_DEPTH_M")),
                fluid_type=_fluid_from_reserve_type(row.get("RESERVE_TYPE", "")),
                concept_type=concept_type,
                year_first_oil=_year(row.get("PRODUCTION_START")),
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
            where present. Otherwise require a US row in a known Gulf area.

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
