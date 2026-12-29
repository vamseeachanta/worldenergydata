"""Offline NSTA fields, FDP consents and wells evidence for screening (#795).

Attribute names follow the earlier source contract (closed PR 1579, observed
20 October 2026): ``FIELDNAME``, ``CURR_OPER``, ``STATUS``, ``PROD_DATE``,
``DISC_DATE`` and ``OBJECTID``. That the live theme still carries them is not
established. The current licensees and their equity, ``CURRLIC``/``EQUITY``
(slot 1) and ``CURRLIC2``/``EQUITY2`` to ``CURRLIC20``/``EQUITY20``, are text
attributes; those names were checked against the public layer schema on
25 December 2026.

See the UKCS package README for source schemas and terms. Production start,
discovery and FDP consent are distinct events. None establishes FID or first
oil. Licensee and equity strings are retained without ownership arithmetic.

Water depth comes from the wells theme. Without a consent workbook,
``fdp_consent`` stays ``NOT_EVALUATED``. Screening alone never qualifies
a field recommendation.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime
from io import BytesIO
from statistics import median
from typing import Any, Dict, List

__all__ = [
    "FIELD_ATTRIBUTES",
    "LICENSEE_SLOTS",
    "FIELD_EXTRA_COLUMNS",
    "FIELDS_THEME",
    "fdp_consent_published",
    "WELLS_THEME",
    "normalize_field_name",
    "read_fdp_consents",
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
EQUITY_COLUMNS = [(lic, eq) for _, lic, eq in LICENSEE_SLOTS]

FIELD_EXTRA_COLUMNS = ("FIELDTYPE", *(k for pair in EQUITY_COLUMNS for k in pair))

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


#: Unambiguous ISO 8601 calendar text: ``YYYY-MM-DD`` or ``YYYY-MM``.
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?")


def _consent_date(where: str, value: Any) -> str | None:
    """Return a recognizable consent date, or ``None`` when there is none.

    Accepts text or ``None`` only (``_clean_text``). ISO ``YYYY-MM-DD`` or
    ``YYYY-MM`` text is returned trimmed; an impossible ISO date such as
    ``2001-02-30`` raises ``ValueError``. Other text (``N/A``, ``TBC``, a time
    such as ``11:23``, or day/month text whose order would be a guess) is not
    date evidence and returns ``None``.
    """
    text = _clean_text(where, value)
    if text is None or not _ISO_DATE.fullmatch(text):
        return None
    try:
        datetime.strptime(text, "%Y-%m-%d" if len(text) == 10 else "%Y-%m")
    except ValueError as exc:
        raise ValueError(f"invalid {where}: {text!r}") from exc
    return text


def fdp_consent_published(consents: Dict[str, Any]) -> bool:
    """True only when ``consents["dates"]`` holds a recognizable date.

    ``consents`` is a ``read_fdp_consents`` result or a dict of the same shape.
    ``dates`` must be a list of text or ``None``; anything else (booleans,
    numbers including NumPy types, NaN, datetimes) raises ``ValueError``.
    """
    dates = consents.get("dates") if isinstance(consents, dict) else None
    if not isinstance(dates, list):
        raise ValueError("FDP consent dates must be a list")
    found = [_consent_date(f"FDP consent date {i}", d) for i, d in enumerate(dates)]
    return any(found)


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
        values["FIELDTYPE"] = _clean_text("FIELDTYPE", attrs.get("FIELDTYPE"))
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


def read_fdp_consents(
    raw: bytes,
    field_name: str,
    *,
    source_url: str,
    retrieved_at: str,
    sheet: str,
    field_column: str,
    date_column: str,
    header_row: int = 1,
) -> Dict[str, Any]:
    """Read the offshore FDP register. Supply the original consent workbook only.

    Select the sheet and exact headings from the supplied edition. Rows are
    one-based. Every matching row is kept in source order. ``raw_values``
    holds each date cell as trimmed text, with Excel date cells rendered as
    ISO dates and blank cells as None. ``dates`` holds only recognizable dates:
    Excel date cells and ISO ``YYYY-MM-DD`` or ``YYYY-MM`` text. Other text
    such as ``N/A``, ``TBC`` or ``11:23`` becomes None there, so it never
    reports a published consent. Text dates in other orders are not guessed.
    Native time-only cells, numbers and impossible ISO dates raise
    ``ValueError``.
    """
    import pandas as pd

    _check_provenance(source_url, retrieved_at)
    if not all(
        isinstance(v, str) and v.strip()
        for v in (field_name, sheet, field_column, date_column)
    ):
        raise ValueError("field_name, sheet and both column headings are required")
    if type(header_row) is not int or header_row < 1 or field_column == date_column:
        raise ValueError("expected a positive header_row and distinct columns")
    frame = pd.read_excel(
        BytesIO(raw),
        sheet_name=sheet,
        header=None,
        skiprows=header_row - 1,
        keep_default_na=False,
        engine="openpyxl",
    )
    headings = frame.iloc[0].tolist() if not frame.empty else []
    if any(headings.count(key) != 1 for key in (field_column, date_column)):
        raise ValueError("missing or ambiguous FDP column headings")
    wanted = normalize_field_name(field_name)
    rows, dates, raw_values = [], [], []
    columns = [headings.index(key) for key in (field_column, date_column)]
    for index, (name, date) in enumerate(
        frame.iloc[1:, columns].itertuples(index=False, name=None), header_row + 1
    ):
        if isinstance(name, str) and normalize_field_name(name) == wanted:
            where = f"FDP consent date at row {index}"
            if date is pd.NaT:
                date = ""
            elif isinstance(date, datetime):
                date = date.date().isoformat()
            if not isinstance(date, str):
                raise ValueError(f"invalid {where}")
            raw_values.append(_clean_text(where, date))
            dates.append(_consent_date(where, date))
            rows.append(index)
    return {
        "field_name": field_name.strip(),
        "matched": bool(rows),
        "dates": dates,
        "raw_values": raw_values,
        "source": {
            "theme": "NSTA offshore field consents",
            "url": source_url.strip(),
            "retrieved_at": retrieved_at,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "raw_bytes": len(raw),
            "sheet": sheet,
            "header_row": header_row,
            "field_column": field_column,
            "date_column": date_column,
            "rows": rows,
        },
    }


def read_fields_theme_metadata(
    raw: bytes,
    field_name: str,
    *,
    source_url: str,
    retrieved_at: str,
    fdp_consents: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Return the fields-theme metadata of ``field_name`` with provenance.

    ``raw`` is the snapshot exactly as retrieved; its SHA-256 is taken over
    these bytes. Matching is exact after trimming and case-folding. Several
    matching features with identical attributes are merged and all their
    ``OBJECTID`` values kept; matching features that disagree raise
    ``ValueError`` rather than one being picked. No match returns empty
    metadata with ``matched`` false.

    ``licensees`` and ``equity`` list each filled slot of ``LICENSEE_SLOTS`` in slot order
    as ``{"slot", "licensee", "equity_raw"}``; a slot with only one of the two
    keeps the other as ``None``. Licensee and equity values must be JSON text
    or null; any other type raises ``ValueError``. ``coverage`` counts the
    four ``FIELD_ATTRIBUTES`` only.
    The chain also reports equity, field type, depth and optional
    ``read_fdp_consents`` evidence under ``metadata_coverage``.
    """
    _check_provenance(source_url, retrieved_at)
    if not isinstance(field_name, str) or not field_name.strip():
        raise ValueError("field_name is required")
    rows = _features(_parse_strict(raw))

    wanted = normalize_field_name(field_name)
    consent = "NOT_EVALUATED"
    if fdp_consents is not None:
        name = (
            fdp_consents.get("field_name") if isinstance(fdp_consents, dict) else None
        )
        if not isinstance(name, str):
            raise ValueError("FDP consents need a field_name")
        if normalize_field_name(name) != wanted:
            raise ValueError("FDP consents are for a different field")
        published = fdp_consent_published(fdp_consents)
        consent = "PUBLISHED" if published else "UNKNOWN"
    matches = [row for row in rows if normalize_field_name(row["name"]) == wanted]
    record = matches[0]["values"] if matches else {}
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

    values = {key: record.get(key) for key in FIELD_ATTRIBUTES.values()}
    equity = [
        {"slot": slot, "licensee": licensee, "equity_raw": share}
        for slot, licensee, share in (matches[0]["licensees"] if matches else ())
    ]
    populated = [key for key, value in values.items() if value is not None]
    missing = [key for key, value in values.items() if value is None]
    return {
        "field_name": field_name.strip(),
        "matched": bool(matches),
        **values,
        "licensees": equity,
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
        "field_type": record.get("FIELDTYPE"),
        "equity": equity,
        "fdp_consent": consent,
        "fdp_consents": fdp_consents,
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
