"""NSTA offshore fields-theme metadata reader (#795, first slice).

Reads a locally held snapshot of the NSTA offshore fields theme (an ArcGIS
feature collection, layer 0) and returns the metadata of one field with its
coverage and provenance. There is no network access here: a later acquisition
job fetches the snapshot, checks the current schema and licence, and keeps the
response bytes.

Attribute names follow the earlier source contract (closed PR 1579, observed
20 October 2026): ``FIELDNAME``, ``CURR_OPER``, ``STATUS``, ``PROD_DATE``,
``DISC_DATE`` and ``OBJECTID``. That the live theme still carries them is not
established.

What this slice does not do:

- Dates stay as the raw source value. No calendar year, first oil or FDP
  consent is inferred; ``fdp_consent`` is always ``NOT_EVALUATED``.
- Water depth from the wells theme and equity interpretation are later work.
- ``recommendation_ready`` is always ``False``: metadata alone does not qualify
  a field recommendation.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any, Dict, List

__all__ = [
    "FIELD_ATTRIBUTES",
    "FIELDS_THEME",
    "normalize_field_name",
    "read_fields_theme_metadata",
]

FIELDS_THEME = "NSTA offshore fields theme (ArcGIS layer 0)"

#: Source attribute -> metadata key, in output order.
FIELD_ATTRIBUTES: Dict[str, str] = {
    "CURR_OPER": "operator",
    "STATUS": "field_status",
    "PROD_DATE": "production_start_raw",
    "DISC_DATE": "discovery_date_raw",
}

_NAME_KEY = "FIELDNAME"
_ID_KEY = "OBJECTID"


def normalize_field_name(name: str) -> str:
    """Exact-match key for a field name: trimmed and case-folded, nothing else."""
    return name.strip().casefold()


def _reject_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate JSON key {key!r} in fields-theme snapshot")
        out[key] = value
    return out


def _reject_constant(name):
    raise ValueError(f"non-finite JSON constant {name} in fields-theme snapshot")


def _parse_strict(raw: bytes) -> Any:
    if not isinstance(raw, (bytes, bytearray)):
        raise TypeError("fields-theme snapshot must be the raw response bytes")
    try:
        text = bytes(raw).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("fields-theme snapshot is not UTF-8") from exc
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except json.JSONDecodeError as exc:
        raise ValueError(f"fields-theme snapshot is not JSON: {exc}") from exc


def _clean_value(key: str, value: Any) -> Any:
    """Blank text and null become ``None``; text is trimmed; integers stay raw."""
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise ValueError(f"unsupported value type for {key}: {type(value).__name__}")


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
        rows.append({"name": name, "object_id": object_id, "values": values})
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
    """
    _check_provenance(source_url, retrieved_at)
    if not isinstance(field_name, str) or not field_name.strip():
        raise ValueError("field_name is required")
    rows = _features(_parse_strict(raw))

    wanted = normalize_field_name(field_name)
    matches = [row for row in rows if normalize_field_name(row["name"]) == wanted]
    distinct = {tuple(sorted(row["values"].items(), key=repr)) for row in matches}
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
