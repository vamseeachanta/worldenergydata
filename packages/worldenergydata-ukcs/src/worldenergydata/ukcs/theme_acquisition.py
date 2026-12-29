"""Opt-in NSTA theme acquisition. See the UKCS README for source and rights."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from worldenergydata.ukcs.field_metadata import (
    FIELD_ATTRIBUTES,
    FIELD_EXTRA_COLUMNS,
    _parse_strict,
    read_fields_theme_metadata,
    read_wells_theme_water_depth,
)
from worldenergydata.ukcs.production.nsta_client import _read_capped

_BASE = "https://services-eu1.arcgis.com/OZMfUznmLTnWccBc/arcgis/rest/services/"
_LAYERS = {
    "fields": (
        "ba65ebd6d39c4c9eb09946b3db288c98",
        "UKCS_offshore_hydrocarbon_fields_(ED50)",
        dict.fromkeys(("FIELDNAME", *FIELD_ATTRIBUTES, *FIELD_EXTRA_COLUMNS), "String"),
    ),
    "wells": (
        "b5752e9f56a949e3ad44a08144e621a8",
        "UKCS_offshore_wellbore_top_holes_(WGS84)",
        {"WELLORIGIN": "String", "TARGETFLD": "String", "WATDEP_M": "Double"},
    ),
}


def acquire_theme_metadata(
    *,
    theme: str,
    field_name: str,
    output_dir: Path,
    expected_licence: str,
    max_total_bytes: int,
    fdp_consents: dict | None = None,
) -> dict:
    """Fetch a complete fields or wells snapshot and return one screening record.

    Compare the ArcGIS item's licenseInfo to the caller's reviewed text before
    requesting data. Keep original responses separate from the assembled JSON.
    The byte budget includes licence, schema, ID inventory and every page.
    """
    if theme not in _LAYERS or (theme == "wells" and fdp_consents is not None):
        raise ValueError("choose fields or wells, with FDP consents only for fields")
    if not isinstance(field_name, str) or not field_name.strip():
        raise ValueError("field_name is required")
    if type(max_total_bytes) is not int or max_total_bytes <= 0:
        raise ValueError("max_total_bytes must be a positive integer")
    if not isinstance(expected_licence, str) or not expected_licence.strip():
        raise ValueError("expected_licence is required")
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(output_dir)

    remaining = max_total_bytes
    responses = {}

    def fetch(filename, url, **params):
        nonlocal remaining
        raw = _read_capped(url, remaining, {"f": "json", **params})
        remaining -= len(raw)
        doc = _parse_strict(raw, filename)
        if (
            not isinstance(doc, dict)
            or "error" in doc
            or doc.get("exceededTransferLimit", False) is not False
        ):
            raise ValueError(f"failed or truncated NSTA response: {filename}")
        responses[filename] = raw
        return doc

    item, service, columns = _LAYERS[theme]
    item_url = f"https://www.arcgis.com/sharing/rest/content/items/{item}"
    layer = f"{_BASE}{service}/FeatureServer/0"
    if fetch("item.json", item_url).get("licenseInfo") != expected_licence:
        raise ValueError("NSTA licence missing or changed")
    schema = fetch("schema.json", layer)
    definitions = schema.get("fields")
    if not isinstance(definitions, list) or not all(
        isinstance(c, dict) for c in definitions
    ):
        raise ValueError("missing NSTA layer schema")
    actual = {c.get("name"): c.get("type") for c in definitions}
    required = {"OBJECTID": "OID", **columns}
    if any(actual.get(k) != "esriFieldType" + v for k, v in required.items()):
        raise ValueError("NSTA layer schema changed")
    limit = schema.get("maxRecordCount")
    if type(limit) is not int or limit < 1:
        raise ValueError("invalid NSTA maxRecordCount")
    # Query by ID batches to avoid unstable offsets. Do all name matching
    # locally so the server cannot discard a whitespace or case variant.
    url = layer + "/query"
    ids = fetch("ids.json", url, where="1=1", returnIdsOnly="true").get("objectIds")
    if (
        not isinstance(ids, list)
        or not ids
        or any(type(i) is not int for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("invalid NSTA object ID inventory")
    ids.sort()
    features = []
    size = min(limit, 150)
    for offset in range(0, len(ids), size):
        batch = ids[offset : offset + size]
        page = fetch(
            f"page-{offset}.json",
            url,
            objectIds=",".join(map(str, batch)),
            outFields=",".join(required),
            returnGeometry="false",
        )
        rows = page.get("features")
        if not isinstance(rows, list):
            raise ValueError("missing NSTA features")
        received = []
        for row in rows:
            attrs = row.get("attributes") if isinstance(row, dict) else None
            if not isinstance(attrs, dict) or not required.keys() <= attrs.keys():
                raise ValueError("NSTA feature missing requested attributes")
            if type(attrs["OBJECTID"]) is not int:
                raise ValueError("invalid NSTA OBJECTID")
            received.append(attrs["OBJECTID"])
        if sorted(received) != batch:
            raise ValueError("NSTA page differs from requested ID inventory")
        features.extend(rows)

    raw = json.dumps({"features": features}, allow_nan=False).encode()
    stamp = datetime.now(timezone.utc).isoformat()
    if theme == "fields":
        record = read_fields_theme_metadata(
            raw,
            field_name,
            source_url=url,
            retrieved_at=stamp,
            fdp_consents=fdp_consents,
        )
    else:
        record = read_wells_theme_water_depth(
            raw, field_name, source_url=url, retrieved_at=stamp
        )
    record["source"].update(
        licence=expected_licence,
        licence_url=item_url,
        snapshot="assembled.json",
        responses={
            k: hashlib.sha256(body).hexdigest() for k, body in responses.items()
        },
    )
    output_dir.mkdir(parents=True)
    for filename, body in responses.items():
        (output_dir / filename).write_bytes(body)
    (output_dir / "assembled.json").write_bytes(raw)
    (output_dir / "metadata.json").write_text(
        json.dumps(record, indent=2), encoding="utf-8"
    )
    return record
