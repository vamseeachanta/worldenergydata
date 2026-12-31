"""BSEE decommissioning cost estimates of one US Gulf deepwater lease or field.

Lookup and JSON wrapper for the Deckhand tool ``bsee_decommissioning_estimate``
(aceengineer-website issue 919). It reads the BSEE rows of the curated table
``data/modules/cost/curated/abex_observations.csv`` (rules in ``ABEX.md``, built by
``scripts/cost/refresh_abex.py``), checked against the sha256 in its manifest.
These are BSEE's published estimates, not a model: no value is computed, escalated,
allocated or summed. Nothing is fetched at call time.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date
from pathlib import Path

TOOL = "bsee_decommissioning_estimate"
VERSION = "1.0.0"
# packages/worldenergydata-decommissioning/src/worldenergydata/decommissioning/<this file>
_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_TABLE = (
    _ROOT / "data" / "modules" / "cost" / "curated" / "abex_observations.csv"
)
DEFAULT_MANIFEST = DEFAULT_TABLE.with_suffix(".manifest.json")
ADDRESS = "https://www.data.bsee.gov/Leasing/Files/DecomCostEstRawData.zip"
QUERY_RULES = "https://www.data.bsee.gov/Leasing/DecomCostEst/Default.aspx"
TERMS = "https://www.data.bsee.gov/Main/HtmlPage.aspx?page=Disclaimer"
# ABEX.md, Monthly refresh: the table is stale more than 45 days after retrieval.
STALE_AFTER_DAYS = 45
ASSET_CLASSES = ["platform", "well", "pipeline", "floating host"]
SCOPES = ["installed", "proposed", "site clearance"]
PERCENTILES = ["P50", "P70", "P90"]
_LEASE = re.compile(r"^ *[Gg]? ?0*([0-9]{1,5}) *$")
_FIELD = re.compile(r"^ *([A-Za-z]{2}) ?([0-9]{1,4}[A-Za-z]?) *$")

ABEX_LOOKUP_INPUT_SCHEMA: dict = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "lease": {
            "type": "string",
            "pattern": _LEASE.pattern,
            "description": "BOEM lease number such as G02638 (G may be left out). Give lease or field, not both.",
        },
        "field": {
            "type": "string",
            "pattern": _FIELD.pattern,
            "description": "BOEM field name code such as MC194: every lease on that field. Give lease or field, not both.",
        },
        "asset_class": {"type": "string", "enum": ASSET_CLASSES},
        "scope": {"type": "string", "enum": SCOPES},
        "percentile": {"type": "string", "enum": PERCENTILES},
    },
}

NOTES = (
    "BSEE's own P50, P70 and P90 decommissioning cost estimates per lease, asset class and scope, in USD million: "
    "the selected distribution column plus DTR_COST (the deterministic part), divided by one million (ABEX.md).",
    "BSEE does not disclose the price basis or year; no escalation is applied and none may be added.",
    "Deterministic-only costs repeat across the three bands.",
    "An estimate at or below USD 1 per counted item is treated as unpriced and its group is left out of the table.",
    "Water depth is BSEE's maximum block depth in metres, not the depth of the asset.",
    "Deepwater leases only (block depth greater than 1,000 ft, 304.8 m); shallow-water leases are not in the table.",
    "BSEE gives lease totals: a lease with several field codes is listed once per group and its amount is never "
    "summed or allocated across fields.",
)


class McpInputError(ValueError):
    """Refused tool input; ``field`` names the offending payload field."""

    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field


def load_abex_observations(
    path: Path | str = DEFAULT_TABLE, manifest_path: Path | str | None = None
) -> tuple[list[dict[str, str]], dict]:
    """BSEE (GoM) rows of the curated table and its manifest; the table must match its sha256."""
    path = Path(path)
    manifest_path = (
        Path(manifest_path) if manifest_path else path.with_suffix(".manifest.json")
    )
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if hashlib.sha256(raw).hexdigest() != manifest["sha256"]:
        raise ValueError(
            f"{path.name} does not match the sha256 in {manifest_path.name}"
        )
    rows = [
        r
        for r in csv.DictReader(io.StringIO(raw.decode("utf-8")))
        if r["REGION"] == "GoM"
    ]
    if len(rows) != manifest["bsee_row_count"]:
        raise ValueError(
            f"{path.name}: BSEE row count differs from {manifest_path.name}"
        )
    return rows, manifest


def _lease(value: str) -> str:
    match = _LEASE.fullmatch(value)
    if not match:
        raise McpInputError(
            "lease", f"{value!r} is not a BOEM lease number (such as G02638)"
        )
    return f"G{int(match.group(1)):05d}"


def _field(value: str) -> str:
    match = _FIELD.fullmatch(value)
    if not match:
        raise McpInputError(
            "field", f"{value!r} is not a BOEM field name code (such as MC194)"
        )
    return (match.group(1) + match.group(2)).upper()


def _number(value: str) -> float | int | None:
    if value == "":
        return None
    number = float(value)
    return int(number) if number.is_integer() else number


def lookup(
    rows: list[dict[str, str]],
    *,
    lease: str | None = None,
    field: str | None = None,
    asset_class: str | None = None,
    scope: str | None = None,
    percentile: str | None = None,
) -> dict:
    """Estimates per lease, asset class and scope, in lease, class and scope order.

    Exactly one of ``lease`` and ``field``. Raises :class:`McpInputError` when
    nothing matches, naming the input to change.
    """
    if (lease is None) == (field is None):
        raise McpInputError(
            "lease", "give either lease or field" + (", not both" if lease else "")
        )
    for name, value, allowed in (
        ("asset_class", asset_class, ASSET_CLASSES),
        ("scope", scope, SCOPES),
        ("percentile", percentile, PERCENTILES),
    ):
        if value is not None and value not in allowed:
            raise McpInputError(name, f"{value!r} must be one of {', '.join(allowed)}")
    if lease is not None:
        code = _lease(lease)
        selected = [r for r in rows if r["ASSET_OR_LEASE"] == code]
        if not selected:
            raise McpInputError(
                "lease",
                f"{code} is not in the BSEE deepwater table: it holds leases with a block depth greater than "
                "1,000 ft and a priced estimate; a shallow-water or unpriced lease is not in it",
            )
    else:
        code = _field(field)
        selected = [r for r in rows if code in r["FIELD"].split("|")]
        if not selected:
            raise McpInputError(
                "field", f"no lease in the BSEE deepwater table lists field {code}"
            )
    filtered = [
        r
        for r in selected
        if (asset_class is None or r["ASSET_CLASS"] == asset_class)
        and (scope is None or r["SCOPE"] == scope)
    ]
    if not filtered:
        have = sorted({f"{r['ASSET_CLASS']} {r['SCOPE']}" for r in selected})
        raise McpInputError(
            "scope" if scope else "asset_class",
            f"no estimate for {code} with this asset class and scope; it has: {', '.join(have)}",
        )
    groups: dict[tuple[str, str, str], dict] = {}
    for r in filtered:
        key = (
            r["ASSET_OR_LEASE"],
            ASSET_CLASSES.index(r["ASSET_CLASS"]),
            SCOPES.index(r["SCOPE"]),
        )
        g = groups.setdefault(
            key,
            {
                "lease": r["ASSET_OR_LEASE"],
                "asset_class": r["ASSET_CLASS"],
                "scope": r["SCOPE"],
                "usd_mm": {},
                "deterministic_usd_mm": _number(r["DETERMINISTIC_USD_MM"]),
                "asset_count": _number(r["ASSET_COUNT"]),
                "block_water_depth_m": _number(r["WATER_DEPTH_M"]),
                "structure_type": r["STRUCTURE_TYPE"] or None,
                "pipeline_km": _number(r["PIPELINE_KM"]),
                "field_codes": [c for c in r["FIELD"].split("|") if c],
                "bsee_columns": {},
            },
        )
        if percentile is None or r["PERCENTILE"] == percentile:
            g["usd_mm"][r["PERCENTILE"]] = _number(r["ESTIMATE_USD_MM"])
            g["bsee_columns"][r["PERCENTILE"]] = r["TABLE_REFERENCE"]
    ordered = [groups[k] for k in sorted(groups)]
    for g in ordered:
        g["usd_mm"] = {p: g["usd_mm"][p] for p in PERCENTILES if p in g["usd_mm"]}
        g["bsee_columns"] = {
            p: g["bsee_columns"][p] for p in PERCENTILES if p in g["bsee_columns"]
        }
    return {"leases": sorted({g["lease"] for g in ordered}), "groups": ordered}


def _refusal(field: str, message: str) -> dict:
    return {
        "tool": TOOL,
        "version": VERSION,
        "error": {"field": field, "message": message},
    }


def mcp_tool(
    payload: dict,
    *,
    rows: list[dict[str, str]] | None = None,
    manifest: dict | None = None,
    today: date | None = None,
) -> dict:
    """JSON in, JSON out wrapper for :func:`lookup` (``bsee_decommissioning_estimate``).

    ``rows`` and ``manifest`` default to the curated table. Bad input is refused
    with the field name; nothing is guessed, clipped or summed.
    """
    if not isinstance(payload, dict):
        return _refusal("payload", "payload must be a JSON object")
    for name in sorted(map(str, payload)):
        if name not in ABEX_LOOKUP_INPUT_SCHEMA["properties"]:
            accepted = ", ".join(ABEX_LOOKUP_INPUT_SCHEMA["properties"])
            return _refusal(name, f"unknown field {name!r}; accepted: {accepted}")
    for name, value in payload.items():
        if not isinstance(value, str):
            return _refusal(name, f"{name} must be a string")
    if rows is None or manifest is None:
        rows, manifest = load_abex_observations()
    try:
        result = lookup(rows, **payload)
    except McpInputError as exc:
        return _refusal(exc.field, str(exc).split(": ", 1)[1])
    retrieved = manifest["retrieved_date"]
    age = ((today or date.today()) - date.fromisoformat(retrieved)).days
    return {
        "tool": TOOL,
        "version": VERSION,
        "query": dict(payload),
        **result,
        "units": {
            "usd_mm": "USD million, price basis undisclosed",
            "block_water_depth_m": "m",
            "pipeline_km": "km",
        },
        "notes": list(NOTES),
        "source": {
            "dataset": "BSEE Decommissioning Cost Estimates (mv_decom_cost_totals and related tables)",
            "address": ADDRESS,
            "archive_sha256": manifest["sources"]["decomcost"]["sha256"],
            "query_rules": QUERY_RULES,
            "terms_url": TERMS,
            "licence": "US Government work (BSEE, US Department of the Interior); 17 U.S.C. 105.",
            "retrieved": retrieved,
            "table": "data/modules/cost/curated/abex_observations.csv",
            "table_sha256": manifest["sha256"],
            "snapshot_age_days": age,
            "stale": age > STALE_AFTER_DAYS,
        },
    }
