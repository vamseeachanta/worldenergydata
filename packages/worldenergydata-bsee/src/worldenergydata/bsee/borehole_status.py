"""Public BSEE borehole snapshot counts and single-well status lookup.

For the headered DataFrame source, use data.loaders.well.borehole_acquirer;
see the borehole_status dataset README for the distinct loader contracts.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO

from worldenergydata.common.fields_registry import FieldsRegistry

COUNT_BASIS = (
    "API12 boreholes on registered Lower Tertiary field bottom leases; "
    "not geological targeting, current ownership or outstanding liability"
)
LAYOUT_URL = "https://www.data.bsee.gov/Main/HtmlPage.aspx?page=borehole"
STATUS_URL = "https://www.data.bsee.gov/Main/HtmlPage.aspx?page=boreholeFields"
# Headerless delimited source: documented aliases, not invented source headers.
# Location cells combine three fixed-layout elements; area/block cells combine two.
COLUMNS = (
    "API Well Number",
    "Well Name",
    "Well Name Suffix",
    "Operator Number",
    "Bottom Field Name Code",
    "Spud Date",
    "Bottom Lease Number",
    "RKB Elevation",
    "BH Total MD",
    "True Vertical Depth",
    "Surface N/S Distance + Code + E/W Distance + Code",
    "Surface Area + Block",
    "Bottom N/S Distance + Code + E/W Distance + Code",
    "Bottom Area + Block",
    "Total Depth Date",
    "Status Date",
    "Type Code",
    "District Code",
    "Status Code",
    "Water Depth",
    "Surface Longitude",
    "Surface Latitude",
    "Bottom Longitude",
    "Bottom Latitude",
    "Surface Lease Number",
    "Complex ID Num",
    "Structure Number",
    "Update Date",
    "Well Class Code",
)
DATE_COLUMNS = {"Spud Date", "Total Depth Date", "Status Date", "Update Date"}
INTEGER_COLUMNS = {"RKB Elevation", "BH Total MD", "True Vertical Depth", "Water Depth"}
FLOAT_COLUMNS = {
    "Surface Longitude",
    "Surface Latitude",
    "Bottom Longitude",
    "Bottom Latitude",
}
SOURCE_MASKS = {
    "BH Total MD": "#####",
    "True Vertical Depth": "#####",
    "Bottom Longitude": "################",
    "Bottom Latitude": "################",
}
STATUS_MEANINGS = {
    "APD": "Application for permit to drill",
    "AST": "Approved sidetrack",
    "BP": "Bypass",
    "CNL": "Borehole cancelled after approval",
    "COM": "Borehole completed",
    "CT": "Core test well",
    "DRL": "Drilling active",
    "DSI": "Drilling suspended",
    "PA": "Permanently abandoned",
    "ST": "Borehole side tracked",
    "TA": "Temporarily abandoned",
    "VCW": "Volume chamber well",
}


def source_schema() -> dict[str, Any]:
    """Describe observed positional cells with types and documentation aliases."""

    def cell_type(name: str) -> str:
        if name in DATE_COLUMNS:
            return "date_YYYYMMDD"
        if name in INTEGER_COLUMNS:
            return "integer_feet"
        if name in FLOAT_COLUMNS:
            return "number_degrees"
        return "string"

    return {
        "version": 1,
        "layout_url": LAYOUT_URL,
        "status_url": STATUS_URL,
        "encoding": "utf-8-sig",
        "format": "headerless quoted comma-delimited 5010.txt; 29 cells",
        "null_encoding": "whitespace or empty cell",
        "source_numeric_masks": SOURCE_MASKS,
        "mask_meaning": "Source hash mask; cause not established; retained, never numerical",
        "columns": [
            {
                "position": i,
                "alias": name,
                "type": cell_type(name),
                "nullable": name != "API Well Number",
            }
            for i, name in enumerate(COLUMNS, 1)
        ],
        "status_meanings": STATUS_MEANINGS,
    }


def _validate_cell(name: str, value: str) -> None:
    if not value:
        if name == "API Well Number":
            raise ValueError("Missing API Well Number")
        return
    if name in SOURCE_MASKS and value == SOURCE_MASKS[name]:
        return
    if name == "API Well Number" and not re.fullmatch(r"[0-9]{12}", value):
        raise ValueError("API Well Number must be a 12-digit string")
    if name in DATE_COLUMNS:
        if not re.fullmatch(r"[0-9]{8}", value):
            raise ValueError(f"Invalid {name}: expected YYYYMMDD")
        datetime.strptime(value, "%Y%m%d")
    if name in INTEGER_COLUMNS and not re.fullmatch(r"-?[0-9]+", value):
        raise ValueError(f"Invalid integer {name}")
    if name in FLOAT_COLUMNS:
        number = float(value)
        limit = 90 if "Latitude" in name else 180
        if not math.isfinite(number) or abs(number) > limit:
            raise ValueError(f"Invalid coordinate {name}")


def load_boreholes(stream: TextIO) -> list[dict[str, str]]:
    """Validate each source row, retaining identifiers as strings and blank as ''."""
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for line, cells in enumerate(csv.reader(stream, strict=True), 1):
        if len(cells) != len(COLUMNS):
            raise ValueError(f"Row {line}: expected 29 cells, got {len(cells)}")
        row = dict(zip(COLUMNS, (value.strip() for value in cells)))
        for name, value in row.items():
            try:
                _validate_cell(name, value)
            except ValueError as error:
                raise ValueError(f"Row {line}, {name}: {error}") from error
        api = row["API Well Number"]
        if api in seen:
            raise ValueError(f"Duplicate API Well Number at row {line}: {api}")
        seen.add(api)
        rows.append(row)
    if not rows:
        raise ValueError("Empty borehole source")
    return rows


def _status_meaning(code: str) -> str:
    return STATUS_MEANINGS.get(
        code, "undocumented_status_code" if code else "missing_status_code"
    )


def _attribution(
    row: dict[str, str], registry: FieldsRegistry, ids: set[str]
) -> dict[str, Any]:
    lease = row["Bottom Lease Number"]
    field_id = registry.by_lease(lease)
    reason = None
    if not lease:
        reason = "missing_bottom_lease"
    elif field_id is None:
        reason = "lease_not_in_registry"
    elif field_id not in ids:
        reason = "field_outside_lower_tertiary"
    return {
        "api12": row["API Well Number"],
        "bottom_lease": lease,
        "surface_lease": row["Surface Lease Number"],
        "field_id": field_id,
        "status_code": row["Status Code"],
        "status_date": row["Status Date"],
        "status_meaning": _status_meaning(row["Status Code"]),
        "reason": reason,
    }


def aggregate_status(
    rows: list[dict[str, str]],
    registry: FieldsRegistry,
    *,
    play_filter: str = "lower tertiary",
) -> dict[str, Any]:
    """Count API12 boreholes by bottom lease; never substitute surface lease."""
    fields = [f for f in registry.fields if play_filter.lower() in f.play.lower()]
    ids = {f.canonical_id for f in fields}
    attributed, unmatched = [], []
    counts: dict[str, Counter[str]] = {f.canonical_id: Counter() for f in fields}
    for row in rows:
        item = _attribution(row, registry, ids)
        if item["reason"]:
            unmatched.append(item)
        else:
            attributed.append(item)
            counts[item["field_id"]][item["status_code"] or "MISSING"] += 1
    summaries = []
    for field in fields:
        statuses = counts[field.canonical_id]
        summaries.append(
            {
                "field_id": field.canonical_id,
                "registered_leases": list(field.leases),
                "borehole_count": sum(statuses.values()),
                "status_counts": dict(sorted(statuses.items())),
                "availability": (
                    "boreholes_present"
                    if statuses
                    else "no_boreholes_on_registered_leases"
                ),
            }
        )
    return {
        "basis": (
            COUNT_BASIS
            if play_filter == "lower tertiary"
            else COUNT_BASIS.replace("Lower Tertiary", play_filter)
        ),
        "play_filter": play_filter,
        "masked_numeric_cells": {
            name: sum(row[name] == mask for row in rows)
            for name, mask in SOURCE_MASKS.items()
        },
        "source_boreholes": len(rows),
        "joined_boreholes": len(attributed),
        "unmatched_counts": dict(
            sorted(Counter(x["reason"] for x in unmatched).items())
        ),
        "fields": summaries,
        "attributed": attributed,
        "unmatched": unmatched,
        "status_meanings": STATUS_MEANINGS,
        "status_definitions_url": STATUS_URL,
    }


# --- Single-well lookup and MCP tool (issue 2380) ---------------------------

WELL_STATUS_TOOL = "bsee_well_status"
WELL_STATUS_VERSION = "1.0.0"
# Source cells kept in the bundled snapshot; names are the COLUMNS aliases.
SNAPSHOT_COLUMNS = (
    "API Well Number",
    "Well Name",
    "Well Name Suffix",
    "Spud Date",
    "Bottom Lease Number",
    "BH Total MD",
    "True Vertical Depth",
    "Surface Area + Block",
    "Bottom Area + Block",
    "Total Depth Date",
    "Status Date",
    "Status Code",
    "Water Depth",
    "Surface Longitude",
    "Surface Latitude",
    "Surface Lease Number",
)
COORDINATE_NOTE = (
    "Surface latitude and longitude as published in the BSEE borehole file. "
    "The BSEE layout page does not state the datum; it is not converted."
)
DEPTH_NOTE = (
    "Depths as published, in feet. The BSEE layout states feet for true vertical "
    "depth only; measured and true vertical depth are from the rig kelly bushing; "
    "water depth is water level to mud line."
)
WELL_STATUS_INPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "required": ["api"],
    "properties": {
        "api": {
            "type": "string",
            "pattern": "^[0-9]{10}([0-9]{2})?$",
            "description": (
                "US API well number, digits only (no units): 12 digits for one "
                "wellbore, or 10 digits for every wellbore under that well."
            ),
        }
    },
}


def _iso_date(value: str) -> str | None:
    return f"{value[:4]}-{value[4:6]}-{value[6:]}" if value else None


def _feet(row: dict[str, str], name: str, masked: list[str]) -> int | None:
    value = row.get(name, "")
    if name in SOURCE_MASKS and value == SOURCE_MASKS[name]:
        masked.append(name)
        return None
    return int(value) if value else None


def _area_block(value: str) -> tuple[str | None, str | None]:
    parts = value.split()
    if not parts:
        return None, None
    return parts[0], (" ".join(parts[1:]) or None)


def _bore(row: dict[str, str]) -> dict[str, Any]:
    masked: list[str] = []
    surface_area, surface_block = _area_block(row["Surface Area + Block"])
    bottom_area, bottom_block = _area_block(row["Bottom Area + Block"])
    lat, lon = row["Surface Latitude"], row["Surface Longitude"]
    bore = {
        "api12": row["API Well Number"],
        "well_name": row["Well Name"] or None,
        "well_name_suffix": row["Well Name Suffix"] or None,
        "status_code": row["Status Code"] or None,
        "status_meaning": _status_meaning(row["Status Code"]),
        "status_date": _iso_date(row["Status Date"]),
        "spud_date": _iso_date(row["Spud Date"]),
        "total_depth_date": _iso_date(row["Total Depth Date"]),
        "water_depth_ft": _feet(row, "Water Depth", masked),
        "measured_depth_ft": _feet(row, "BH Total MD", masked),
        "true_vertical_depth_ft": _feet(row, "True Vertical Depth", masked),
        "bottom_lease": row["Bottom Lease Number"] or None,
        "surface_lease": row["Surface Lease Number"] or None,
        "surface_area": surface_area,
        "surface_block": surface_block,
        "bottom_area": bottom_area,
        "bottom_block": bottom_block,
        "surface_latitude": float(lat) if lat else None,
        "surface_longitude": float(lon) if lon else None,
    }
    bore["masked_in_source"] = masked
    return bore


def normalize_api(api: Any) -> str:
    """Return a 10- or 12-digit API string; refuse anything else."""
    if not isinstance(api, str) or not re.fullmatch(r"[0-9]{10}([0-9]{2})?", api):
        raise ValueError("api must be a string of 10 or 12 digits")
    return api


def well_status(api: str, rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Status, dates, depths and location of the bore(s) with this API number.

    ``rows`` are borehole rows keyed by the ``COLUMNS`` aliases, from
    ``load_boreholes`` or ``load_well_status_snapshot``. A 12-digit API
    returns at most one bore; a 10-digit API returns every 12-digit bore
    under it, sorted by API-12. An unknown API returns an empty list.
    """
    api = normalize_api(api)
    matches = (row for row in rows if row["API Well Number"][: len(api)] == api)
    return [_bore(row) for row in sorted(matches, key=lambda r: r["API Well Number"])]


def write_well_status_snapshot(rows: list[dict[str, str]], stream: TextIO) -> int:
    """Write the snapshot CSV: the SNAPSHOT_COLUMNS cells, values unchanged."""
    writer = csv.DictWriter(
        stream, fieldnames=SNAPSHOT_COLUMNS, extrasaction="ignore", lineterminator="\n"
    )
    writer.writeheader()
    ordered = sorted(rows, key=lambda r: r["API Well Number"])
    writer.writerows(ordered)
    return len(ordered)


def load_well_status_snapshot(stream: TextIO) -> list[dict[str, str]]:
    """Read and validate a snapshot written by write_well_status_snapshot."""
    reader = csv.DictReader(stream)
    if tuple(reader.fieldnames or ()) != SNAPSHOT_COLUMNS:
        raise ValueError("Snapshot header differs from SNAPSHOT_COLUMNS")
    rows = []
    for line, row in enumerate(reader, 2):
        for name, value in row.items():
            try:
                _validate_cell(name, value)
            except ValueError as error:
                raise ValueError(f"Snapshot row {line}, {name}: {error}") from error
        rows.append(row)
    if not rows:
        raise ValueError("Empty well status snapshot")
    return rows


def load_well_status_snapshot_dir(
    directory: Path,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Read ``well_status.csv`` and its ``well_status.json`` sidecar; check the digest."""
    raw = (directory / "well_status.csv").read_bytes()
    sidecar = json.loads((directory / "well_status.json").read_text(encoding="utf-8"))
    if hashlib.sha256(raw).hexdigest() != sidecar["csv_sha256"]:
        raise ValueError("well_status.csv digest differs from well_status.json")
    rows = load_well_status_snapshot(io.StringIO(raw.decode("utf-8")))
    if len(rows) != sidecar["rows"]:
        raise ValueError("well_status.csv row count differs from well_status.json")
    return rows, sidecar["source"]


def _schema_problem(payload: dict[str, Any]) -> tuple[str, str] | None:
    """Check WELL_STATUS_INPUT_SCHEMA without a runtime jsonschema dependency.

    The schema has one required string property with a pattern and no extra
    properties; tests confirm this agrees with a Draft 2020-12 validator.
    """
    schema = WELL_STATUS_INPUT_SCHEMA
    for name in sorted(set(payload) - set(schema["properties"])):
        return str(name), f"unknown field {name!r}; accepted: api"
    for name in schema["required"]:
        if name not in payload:
            return name, f"{name} is required"
    api = payload["api"]
    if not isinstance(api, str):
        return "api", "api must be a string of digits"
    if not re.fullmatch(schema["properties"]["api"]["pattern"], api):
        return "api", "api must be 10 or 12 digits, digits only"
    return None


def _refusal(field: str, message: str) -> dict[str, Any]:
    return {
        "tool": WELL_STATUS_TOOL,
        "version": WELL_STATUS_VERSION,
        "error": {"field": field, "message": message},
    }


def mcp_tool(
    payload: dict[str, Any],
    *,
    rows: list[dict[str, str]],
    source: dict[str, Any],
) -> dict[str, Any]:
    """JSON in, JSON out wrapper for ``well_status`` (tool ``bsee_well_status``).

    ``rows`` and ``source`` come from the bundled snapshot
    (``load_well_status_snapshot_dir``); nothing is fetched at call time.
    Input that fails ``WELL_STATUS_INPUT_SCHEMA`` is refused with the field
    name in ``error.field``; it is never coerced.
    """
    if not isinstance(payload, dict):
        return _refusal("payload", "payload must be a JSON object")
    problem = _schema_problem(payload)
    if problem:
        return _refusal(*problem)
    api = payload["api"]
    bores = well_status(api, rows)
    result: dict[str, Any] = {
        "tool": WELL_STATUS_TOOL,
        "version": WELL_STATUS_VERSION,
        "query": {"api": api},
        "found": bool(bores),
        "bores": bores,
        "status_definitions_url": STATUS_URL,
        "notes": [COORDINATE_NOTE, DEPTH_NOTE],
        "source": source,
    }
    if not bores:
        result["message"] = f"API {api} not found in the BSEE borehole snapshot"
    return result
