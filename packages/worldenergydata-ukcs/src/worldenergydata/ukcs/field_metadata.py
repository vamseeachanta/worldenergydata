"""NSTA offshore fields-theme metadata reader (#795, first slice).

Reads a locally held snapshot of the NSTA offshore fields theme (an ArcGIS
feature collection, layer 0) and returns the metadata of one field with its
coverage and provenance. There is no network access here: a later acquisition
job fetches the snapshot, checks the current schema and licence, and keeps the
response bytes.

Attribute names follow the earlier source contract (closed PR 1579, observed
20 October 2026): ``FIELDNAME``, ``CURR_OPER``, ``STATUS``, ``PROD_DATE``,
``DISC_DATE`` and ``OBJECTID``. That the live theme still carries them is not
established. The current licensees and their equity, ``CURRLIC``/``EQUITY``
(slot 1) and ``CURRLIC2``/``EQUITY2`` to ``CURRLIC20``/``EQUITY20``, are text
attributes; those names were checked against the public layer schema on
25 December 2026.

What this slice does not do:

- Dates stay as the raw source value. No calendar year, first oil or FDP
  consent is inferred; ``fdp_consent`` is always ``NOT_EVALUATED``.
- Equity stays the raw source text: no number is parsed, no total is
  formed and no ownership is inferred. FDP consent is later work. Water depth comes
  from the wells theme (:func:`read_wells_theme_water_depth`).
- ``recommendation_ready`` is always ``False``: metadata alone does not qualify
  a field recommendation.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from statistics import median
from typing import Any, Dict, List

__all__ = [
    "FIELD_ATTRIBUTES",
    "LICENSEE_SLOTS",
    "FIELDS_THEME",
    "WELLS_THEME",
    "normalize_field_name",
    "read_fields_theme_metadata",
    "read_wells_theme_water_depth",
]

FIELDS_THEME = "NSTA offshore fields theme (ArcGIS layer 0)"
WELLS_THEME = "NSTA UKCS offshore petroleum wells top holes theme (ArcGIS layer 0)"

#: Source attribute -> metadata key, in output order.
FIELD_ATTRIBUTES: Dict[str, str] = {
    "CURR_OPER": "operator",
    "STATUS": "field_status",
    "PROD_DATE": "production_start_raw",
    "DISC_DATE": "discovery_date_raw",
}

#: (slot, licensee attribute, equity attribute); slot 1 has no suffix.
LICENSEE_SLOTS = tuple(
    (n, "CURRLIC" if n == 1 else f"CURRLIC{n}", "EQUITY" if n == 1 else f"EQUITY{n}")
    for n in range(1, 21)
)

_NAME_KEY = "FIELDNAME"
_ID_KEY = "OBJECTID"


def normalize_field_name(name: str) -> str:
    """Exact-match key for a field name: trimmed and case-folded, nothing else."""
    return name.strip().casefold()


def _reject_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate JSON key {key!r} in the snapshot")
        out[key] = value
    return out


def _reject_constant(name):
    raise ValueError(f"non-finite JSON constant {name} in the snapshot")


def _parse_strict(raw: bytes, what: str = "fields-theme snapshot") -> Any:
    if not isinstance(raw, (bytes, bytearray)):
        raise TypeError(f"{what} must be the raw response bytes")
    try:
        text = bytes(raw).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{what} is not UTF-8") from exc
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except json.JSONDecodeError as exc:
        raise ValueError(f"{what} is not JSON: {exc}") from exc


def _clean_value(key: str, value: Any) -> Any:
    """Blank text and null become ``None``; text is trimmed; integers stay raw."""
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise ValueError(f"unsupported value type for {key}: {type(value).__name__}")


def _clean_text(key: str, value: Any) -> Any:
    """Text attribute: trimmed, blank or null become ``None``; nothing else."""
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    raise ValueError(f"unsupported value type for {key}: {type(value).__name__}")


def _licensees(attrs: Dict[str, Any]) -> tuple:
    rows = []
    for slot, lic_key, eq_key in LICENSEE_SLOTS:
        licensee = _clean_text(lic_key, attrs.get(lic_key))
        equity = _clean_text(eq_key, attrs.get(eq_key))
        if licensee is not None or equity is not None:
            rows.append((slot, licensee, equity))
    return tuple(rows)


def _features(doc: Any) -> List[Dict[str, Any]]:
    if not isinstance(doc, dict) or not isinstance(doc.get("features"), list):
        raise ValueError("fields-theme snapshot needs a 'features' list")
    if doc.get("exceededTransferLimit") is True:
        # One page of a paged ArcGIS response: a field on a later page would
        # read as unmatched and a conflict there would go unseen.
        raise ValueError(
            "fields-theme snapshot is truncated (exceededTransferLimit); "
            "supply the assembled snapshot of every page"
        )
    rows = []
    for index, feature in enumerate(doc["features"]):
        attrs = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attrs, dict):
            raise ValueError(f"feature {index} has no 'attributes' object")
        name = attrs.get(_NAME_KEY)
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"feature {index} has no {_NAME_KEY} text")
        object_id = attrs.get(_ID_KEY)
        if not isinstance(object_id, int) or isinstance(object_id, bool):
            raise ValueError(f"feature {index} has no integer {_ID_KEY}")
        values = {
            out_key: _clean_value(src_key, attrs.get(src_key))
            for src_key, out_key in FIELD_ATTRIBUTES.items()
        }
        rows.append(
            {
                "name": name,
                "object_id": object_id,
                "values": values,
                "licensees": _licensees(attrs),
            }
        )
    return rows


def _check_provenance(source_url: str, retrieved_at: str) -> None:
    if not isinstance(source_url, str) or not source_url.strip():
        raise ValueError("source_url is required")
    if not isinstance(retrieved_at, str) or not retrieved_at.strip():
        raise ValueError("retrieved_at is required")
    try:
        stamp = datetime.fromisoformat(retrieved_at)
    except ValueError as exc:
        raise ValueError(f"retrieved_at is not ISO 8601: {retrieved_at!r}") from exc
    if stamp.tzinfo is None:
        raise ValueError("retrieved_at must carry a time and a UTC offset")


def read_fields_theme_metadata(
    raw: bytes,
    field_name: str,
    *,
    source_url: str,
    retrieved_at: str,
) -> Dict[str, Any]:
    """Return the fields-theme metadata of ``field_name`` with provenance.

    ``raw`` is the snapshot exactly as retrieved; its SHA-256 is taken over
    these bytes. Matching is exact after trimming and case-folding. Several
    matching features with identical attributes are merged and all their
    ``OBJECTID`` values kept; matching features that disagree raise
    ``ValueError`` rather than one being picked. No match returns empty
    metadata with ``matched`` false.

    ``licensees`` lists each filled slot of ``LICENSEE_SLOTS`` in slot order
    as ``{"slot", "licensee", "equity_raw"}``; a slot with only one of the two
    keeps the other as ``None``. Licensee and equity values must be JSON text
    or null; any other type raises ``ValueError``. ``coverage`` counts the
    four ``FIELD_ATTRIBUTES`` only.
    """
    _check_provenance(source_url, retrieved_at)
    if not isinstance(field_name, str) or not field_name.strip():
        raise ValueError("field_name is required")
    rows = _features(_parse_strict(raw))

    wanted = normalize_field_name(field_name)
    matches = [row for row in rows if normalize_field_name(row["name"]) == wanted]
    distinct = {
        (tuple(sorted(row["values"].items(), key=repr)), row["licensees"])
        for row in matches
    }
    if len(distinct) > 1:
        ids = sorted(row["object_id"] for row in matches)
        raise ValueError(
            f"conflicting fields-theme records for {field_name.strip()!r} "
            f"(OBJECTID {ids})"
        )

    values = (
        dict(matches[0]["values"])
        if matches
        else dict.fromkeys(FIELD_ATTRIBUTES.values())
    )
    populated = [key for key, value in values.items() if value is not None]
    missing = [key for key, value in values.items() if value is None]
    return {
        "field_name": field_name.strip(),
        "matched": bool(matches),
        **values,
        "licensees": [
            {"slot": slot, "licensee": licensee, "equity_raw": equity}
            for slot, licensee, equity in (matches[0]["licensees"] if matches else ())
        ],
        "coverage": {
            "populated": populated,
            "missing": missing,
            "populated_count": len(populated),
            "total": len(values),
        },
        "source": {
            "theme": FIELDS_THEME,
            "url": source_url.strip(),
            "retrieved_at": retrieved_at,
            "sha256": hashlib.sha256(bytes(raw)).hexdigest(),
            "raw_bytes": len(raw),
            "object_ids": sorted(row["object_id"] for row in matches),
        },
        "fdp_consent": "NOT_EVALUATED",
        "recommendation_ready": False,
        "label": "metadata_screening_only",
    }


def _well_depth(index: int, value: Any) -> Any:
    """``WATDEP_M`` is metres (layer schema alias "Water depth (m)")."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"feature {index} WATDEP_M is not a JSON number")
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"feature {index} WATDEP_M must be finite and >= 0")
    return float(value)


def read_wells_theme_water_depth(
    raw: bytes,
    field_name: str,
    *,
    source_url: str,
    retrieved_at: str,
) -> Dict[str, Any]:
    """Return the median water depth of ``field_name``'s wells, in metres.

    ``raw`` is a wells top-holes snapshot (``OBJECTID``, ``WELLORIGIN``,
    ``TARGETFLD``, ``WATDEP_M``; names checked against the public layer schema
    on 24 December 2026). Each row is a wellbore; sidetracks share a top hole
    (``WELLORIGIN``), so the median is taken over top holes, each counted once.
    Wellbores without a depth are counted, not used. A top hole with two
    different depths raises ``ValueError``. ``TARGETFLD`` is matched like
    :func:`read_fields_theme_metadata`; rows without one are skipped. Only
    rows of the requested field are checked for OBJECTID and WELLORIGIN.
    """
    _check_provenance(source_url, retrieved_at)
    if not isinstance(field_name, str) or not field_name.strip():
        raise ValueError("field_name is required")
    doc = _parse_strict(raw, "wells-theme snapshot")
    if not isinstance(doc, dict) or not isinstance(doc.get("features"), list):
        raise ValueError("wells-theme snapshot needs a 'features' list")
    if doc.get("exceededTransferLimit") is True:
        raise ValueError("wells-theme snapshot is truncated (exceededTransferLimit)")

    wanted = normalize_field_name(field_name)
    depths: Dict[str, Any] = {}
    object_ids: List[int] = []
    without_depth = 0
    for index, feature in enumerate(doc["features"]):
        attrs = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attrs, dict):
            raise ValueError(f"feature {index} has no 'attributes' object")
        target = attrs.get("TARGETFLD")
        if target is not None and not isinstance(target, str):
            raise ValueError(f"feature {index} TARGETFLD is not text")
        if target is None or normalize_field_name(target) != wanted:
            continue
        object_id, origin = attrs.get(_ID_KEY), attrs.get("WELLORIGIN")
        if not isinstance(object_id, int) or isinstance(object_id, bool):
            raise ValueError(f"feature {index} has no integer {_ID_KEY}")
        if not isinstance(origin, str) or not origin.strip():
            raise ValueError(f"feature {index} has no WELLORIGIN text")
        object_ids.append(object_id)
        depth = _well_depth(index, attrs.get("WATDEP_M"))
        if depth is None:
            without_depth += 1
            continue
        key = origin.strip()
        if depths.setdefault(key, depth) != depth:
            raise ValueError(f"conflicting WATDEP_M for top hole {key!r}")

    return {
        "field_name": field_name.strip(),
        "matched": bool(object_ids),
        "water_depth_m": float(median(depths.values())) if depths else None,
        "method": "median_of_top_holes",
        "top_hole_count": len(depths),
        "wellbores_without_depth": without_depth,
        "source": {
            "theme": WELLS_THEME,
            "url": source_url.strip(),
            "retrieved_at": retrieved_at,
            "sha256": hashlib.sha256(bytes(raw)).hexdigest(),
            "raw_bytes": len(raw),
            "object_ids": sorted(object_ids),
        },
        "recommendation_ready": False,
        "label": "metadata_screening_only",
    }
