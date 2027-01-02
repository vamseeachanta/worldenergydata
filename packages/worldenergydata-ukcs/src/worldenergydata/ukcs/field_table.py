"""One row per UK offshore field from an NSTA fields-theme snapshot (#2953).

The rows feed the world table of developed fields: water depth and the first
production month, with no cost (the NSTA publishes none). Everything is read
from the snapshot as published; a blank stays blank and nothing is estimated.

Attribute names and types were checked against the public layer schema of
"Offshore_hydrocarbon_fields_(WGS84)" layer 0 on 2 January 2027: ``FIELDNAME``,
``FIELDTYPE``, ``STATUS``, ``DISC_DATE``, ``PROD_DATE`` and ``DEPTH_M`` are
text, ``OBJECTID`` is the integer object id. Dates are ``YYYY/MM`` or ``YYYY``;
``DEPTH_M`` is the water depth in metres written as a decimal.
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from worldenergydata.ukcs.field_metadata import (
    FIELDS_THEME,
    _check_provenance,
    _clean_text,
    _parse_strict,
    normalize_field_name,
)

__all__ = ["build_fields_table"]

_DATE = re.compile(r"([0-9]{4})(?:/([0-9]{2}))?", re.ASCII)
_DECIMAL = re.compile(r"[0-9]+(?:\.[0-9]+)?", re.ASCII)


def _date(
    index: int, key: str, value: Any, last_year: int
) -> Tuple[Optional[int], Optional[int]]:
    text = _clean_text(key, value)
    if text is None:
        return None, None
    match = _DATE.fullmatch(text)
    if not match:
        raise ValueError(f"feature {index} {key} is not YYYY/MM or YYYY: {text!r}")
    year, month = int(match.group(1)), match.group(2)
    if not 1900 <= year <= last_year:
        raise ValueError(f"feature {index} {key} year is not 1900 to {last_year}")
    if month is None:
        return year, None
    if not 1 <= int(month) <= 12:
        raise ValueError(f"feature {index} {key} month is not 01 to 12: {text!r}")
    return year, int(month)


def _depth(index: int, value: Any) -> Optional[float]:
    text = _clean_text("DEPTH_M", value)
    if text is None:
        return None
    if not _DECIMAL.fullmatch(text):
        raise ValueError(f"feature {index} DEPTH_M is not a decimal: {text!r}")
    depth = float(text)
    if not math.isfinite(depth):
        raise ValueError(f"feature {index} DEPTH_M is not finite: {text!r}")
    return depth


def build_fields_table(
    raw: bytes, *, source_url: str, retrieved_at: str
) -> Dict[str, Any]:
    """Return ``{"rows": [...], "source": {...}}`` for every field in ``raw``.

    ``raw`` is the assembled snapshot bytes (every page; a response with
    ``exceededTransferLimit`` true is refused). Each row has ``field_name``,
    ``object_id``, ``field_type``, ``status``, ``discovery_year``,
    ``first_production_year``, ``first_production_month`` and
    ``water_depth_m``; a blank or null source value gives ``None``.

    Accepted input: JSON text or null for every attribute except
    ``OBJECTID`` (a JSON integer, not a boolean). Numbers, booleans and
    objects in a text attribute, malformed dates, a year before 1900 or after
    the year of ``retrieved_at``, month 00 or 13, depths that
    are not plain decimals (``nan``, ``inf``, ``-5``, ``1e3``) and two features
    whose names match after trimming and case-folding raise ``ValueError``.
    Rows keep the snapshot order.
    """
    _check_provenance(source_url, retrieved_at)
    last_year = datetime.fromisoformat(retrieved_at).year
    doc = _parse_strict(raw)
    if not isinstance(doc, dict) or not isinstance(doc.get("features"), list):
        raise ValueError("fields-theme snapshot needs a 'features' list")
    if doc.get("exceededTransferLimit") is True:
        raise ValueError("fields-theme snapshot is truncated (exceededTransferLimit)")

    rows: List[Dict[str, Any]] = []
    seen: Dict[str, int] = {}
    for index, feature in enumerate(doc["features"]):
        attrs = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attrs, dict):
            raise ValueError(f"feature {index} has no 'attributes' object")
        name = _clean_text("FIELDNAME", attrs.get("FIELDNAME"))
        if name is None:
            raise ValueError(f"feature {index} has no FIELDNAME text")
        object_id = attrs.get("OBJECTID")
        if not isinstance(object_id, int) or isinstance(object_id, bool):
            raise ValueError(f"feature {index} has no integer OBJECTID")
        key = normalize_field_name(name)
        if key in seen:
            raise ValueError(
                f"duplicate field {name!r} (OBJECTID {seen[key]} and {object_id})"
            )
        seen[key] = object_id
        discovery_year, _ = _date(index, "DISC_DATE", attrs.get("DISC_DATE"), last_year)
        prod_year, prod_month = _date(
            index, "PROD_DATE", attrs.get("PROD_DATE"), last_year
        )
        rows.append(
            {
                "field_name": name,
                "object_id": object_id,
                "field_type": _clean_text("FIELDTYPE", attrs.get("FIELDTYPE")),
                "status": _clean_text("STATUS", attrs.get("STATUS")),
                "discovery_year": discovery_year,
                "first_production_year": prod_year,
                "first_production_month": prod_month,
                "water_depth_m": _depth(index, attrs.get("DEPTH_M")),
            }
        )
    return {
        "rows": rows,
        "source": {
            "theme": FIELDS_THEME,
            "url": source_url.strip(),
            "retrieved_at": retrieved_at,
            "sha256": hashlib.sha256(bytes(raw)).hexdigest(),
            "raw_bytes": len(raw),
        },
    }
