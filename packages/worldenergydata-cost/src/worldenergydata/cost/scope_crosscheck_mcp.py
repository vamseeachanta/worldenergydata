"""MCP-ready wrapper for the scope cost cross-check (#2377).

``mcp_tool(payload)`` takes the same JSON scope as
:func:`worldenergydata.cost.scope_crosscheck.cross_check` and returns its JSON
result, plus a ``source`` block (table path, SHA-256, source addresses, retrieval
dates and licence notes for each curated table read) and the tool version.

Input rules:

* The payload is checked against :data:`MCP_INPUT_SCHEMA` before the function
  runs. Every field description states its unit.
* Input outside a field's range, of the wrong type or with an unknown key is
  **refused**: :class:`ScopeInputError` (a ``ValueError``) is raised with the
  field path in ``error.field`` and at the start of the message. Values are
  never clipped. A number is any finite real, NumPy scalars included; booleans,
  ``timedelta64``, complex values and masked entries are refused.
* Escalation is the public BLS PPI path only (``public_only=True`` inside
  ``cross_check``). The result is checked after the call: an index path naming
  anything other than the two BLS PPI series raises ``RuntimeError``.

The output is deterministic: keys are sorted and no call-time timestamp is
written. Retrieval dates come from each table's ``ACCESSED_DATE`` column or the
reference-series manifest; where a cited row has no date, the count of such
rows is reported instead of a date.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
from math import isfinite
from numbers import Real
from pathlib import Path

import numpy as np

from worldenergydata.common.artifact_snapshot import build_artifacts, publish_artifacts
from worldenergydata.common.validation.validators import validate_date_format

from . import scope_crosscheck as xc
from .escalation import TARGET_YEAR
from .field_opex import COST_SCOPES

__all__ = [
    "MCP_INPUT_SCHEMA",
    "PUBLIC_INDEX_COMPONENTS",
    "ScopeInputError",
    "TOOL_NAME",
    "TOOL_VERSION",
    "build_snapshot",
    "mcp_tool",
    "validate_payload",
]

TOOL_NAME = "cost_scope_crosscheck"
#: Version of this wrapper's contract (input schema, ``source`` block, output keys).
TOOL_VERSION = "1.0.0"
FUNCTION = "worldenergydata.cost.scope_crosscheck.cross_check"
REPO_URL = "https://github.com/vamseeachanta/worldenergydata/blob/main/"

#: The only index series a result may be restated with (BLS PPI via FRED).
PUBLIC_INDEX_COMPONENTS = ("index_ppi_drilling", "index_ppi_machinery")
#: First year both PPI series are held in ``cost_component_timeseries.csv``.
PUBLIC_INDEX_FIRST_YEAR = 1998
MANIFEST = Path("data/modules/cost/curated/reference_series.manifest.json")
#: Field prefix that :class:`ScopeInputError` names for a refused manifest.
MANIFEST_FIELD = "reference_series.manifest"
_MANIFEST_TEXT = {"type": "string", "minLength": 1}
#: Shape a reference-series manifest must have before any series is published
#: (written by :mod:`worldenergydata.cost.timeseries.refresh`). Other keys are
#: allowed and not read.
MANIFEST_SCHEMA = {
    "type": "object",
    "required": ["schema", "retrieved_date", "series"],
    "properties": {
        "schema": {
            "type": "string",
            "pattern": r"cost_reference_series_manifest\.v1",
        },
        "retrieved_date": {"type": "string", "pattern": r"[0-9]{4}-[0-9]{2}-[0-9]{2}"},
        "series": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "component",
                    "series_id",
                    "publisher",
                    "title",
                    "source_url",
                ],
                "properties": {
                    key: _MANIFEST_TEXT
                    for key in (
                        "component",
                        "series_id",
                        "publisher",
                        "title",
                        "source_url",
                    )
                },
            },
        },
    },
}
#: Text form of an ``out_dir`` or ``root`` path: nonblank, no NUL byte.
_PATH_TEXT = {"type": "string", "minLength": 1, "pattern": r"[^\x00]+"}

# ----------------------------------------------------------------------- schema
#
# Upper bounds on quantities and quotes are plausibility limits for one field
# development scope. They are not taken from data; they catch unit slips (metres
# typed as km, USD typed as USD million) and are well above the largest value in
# the held register (55 wells, 40 trees, 4 manifolds, 142 km SURF, 150 km
# tieback, USD 18,000 million CAPEX).

_TEXT = "Text; no unit."


def _num(description: str, maximum: float, *, integer: bool = False) -> dict:
    return {
        "type": "integer" if integer else "number",
        "minimum": 0,
        "maximum": maximum,
        "description": description,
    }


def _quote(value_description: str, value_max: float) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["value", "currency", "money_year"],
        "properties": {
            "value": _num(value_description, value_max),
            "currency": {
                "type": "string",
                "pattern": "^[A-Z]{3}$",
                "description": "ISO 4217 code; no unit. Only USD quotes are compared "
                "(no exchange rate is applied).",
            },
            "money_year": {
                "type": "integer",
                "minimum": PUBLIC_INDEX_FIRST_YEAR,
                "maximum": TARGET_YEAR,
                "description": "Money year of the quote (year). Range is the span of "
                "the held BLS PPI series used to restate it to USD "
                f"{TARGET_YEAR}.",
            },
        },
    }


_ELEMENT_QUOTE = (
    "Quoted cost for the whole element, in millions of the quote currency "
    "(USD million when currency is USD)."
)
_OPEX_QUOTE = _quote(
    "Quoted operating cost per barrel of oil equivalent, in units of the quote "
    "currency per boe (USD/boe when currency is USD).",
    1000,
)
_OPEX_QUOTE["required"] = ["value", "currency", "money_year", "cost_scope"]
_OPEX_QUOTE["properties"]["cost_scope"] = {
    "enum": list(COST_SCOPES),
    "description": "OPEX cost scope label from field_opex_observations.csv; no unit.",
}

MCP_INPUT_SCHEMA: dict = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "cost_scope_crosscheck.input.schema.json",
    "title": "cost_scope_crosscheck input",
    "description": "A subsea or field-development scope. At least one quantity or "
    "quote is required. Values outside a field's range are refused, never clipped.",
    "type": "object",
    "additionalProperties": False,
    "anyOf": [{"required": ["quantities"]}, {"required": ["quotes"]}],
    "properties": {
        "name": {"type": "string", "minLength": 1, "description": _TEXT},
        "invented": {
            "type": "boolean",
            "description": "True when the scope is invented for a demo; no unit.",
        },
        "development_type": {
            "type": "string",
            "minLength": 1,
            "description": "Register DEVELOPMENT_TYPE label, for example "
            "subsea_tieback; the only key register rows are matched on. Text; no unit.",
        },
        "region": {
            "type": "string",
            "minLength": 1,
            "description": "Recorded, not a matching key. Text; no unit.",
        },
        "host_type": {
            "type": "string",
            "minLength": 1,
            "description": "Recorded, not a matching key. Text; no unit.",
        },
        "water_depth_m": _num("Water depth (m). Recorded, not a matching key.", 11000),
        "fid_year": {
            "type": "integer",
            "minimum": 1900,
            "maximum": 2200,
            "description": "Final investment decision year (year). Recorded only.",
        },
        "award_year": {
            "type": "integer",
            "minimum": 1900,
            "maximum": 2200,
            "description": "Contract award year (year). Recorded only.",
        },
        "quantities": {
            "type": "object",
            "additionalProperties": False,
            "description": "Scope quantities; units per field.",
            "properties": {
                "wells": _num("Number of wells (count).", 500, integer=True),
                "trees": _num("Number of subsea trees (count).", 500, integer=True),
                "manifolds": _num("Number of manifolds (count).", 100, integer=True),
                "risers": _num("Number of risers (count).", 200, integer=True),
                "surf_km": _num("SURF flowline length (km).", 1000),
                "umbilical_km": _num("Control umbilical length (km).", 1000),
                "tieback_km": _num("Tieback distance to host (km).", 1000),
                "host_tonnes": _num(
                    "Host hull and topsides weight (t, metric tonnes).", 1_000_000
                ),
            },
        },
        "quotes": {
            "type": "object",
            "additionalProperties": False,
            "description": "Optional quoted costs; each element quote is USD million "
            "(or million of its currency), opex_per_boe is USD/boe.",
            "properties": {
                **{
                    key: _quote(_ELEMENT_QUOTE, 100_000)
                    for key in (
                        "project_capex",
                        "surf_km",
                        "trees",
                        "manifolds",
                        "umbilical_km",
                        "risers",
                        "host_tonnes",
                    )
                },
                "opex_per_boe": _OPEX_QUOTE,
            },
        },
    },
}


class ScopeInputError(ValueError):
    """Input refused; ``field`` is the dotted path of the offending field."""

    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field


def _check(value, schema: dict, path: str) -> None:
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            raise ScopeInputError(path, "must be a JSON object")
        props = schema.get("properties", {})
        for key in sorted(value):
            if key not in props and schema.get("additionalProperties") is False:
                raise ScopeInputError(_join(path, key), "unsupported field")
        for key in schema.get("required", []):
            if key not in value:
                raise ScopeInputError(_join(path, key), "required field is missing")
        for key in sorted(value):
            if key in props:
                _check(value[key], props[key], _join(path, key))
        return
    if kind == "string":
        if not isinstance(value, str) or len(value.strip()) < schema.get(
            "minLength", 0
        ):
            raise ScopeInputError(path, "must be a nonempty string")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            raise ScopeInputError(path, f"must match {schema['pattern']}")
        return
    if kind == "array":
        if not isinstance(value, list):
            raise ScopeInputError(path, "must be a JSON array")
        for index, item in enumerate(value):
            _check(item, schema["items"], f"{path}[{index}]")
        return
    if kind == "boolean":
        if not isinstance(value, bool):
            raise ScopeInputError(path, "must be true or false")
        return
    if kind in ("number", "integer"):
        if isinstance(value, (bool, np.timedelta64)) or not isinstance(value, Real):
            raise ScopeInputError(path, "must be a finite number")
        try:  # a huge int or Fraction overflows float conversion: refuse it
            finite = isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise ScopeInputError(path, "must be a finite number")
        if kind == "integer" and value != int(value):
            raise ScopeInputError(path, "must be a whole number")
        low, high = schema.get("minimum"), schema.get("maximum")
        if (low is not None and value < low) or (high is not None and value > high):
            raise ScopeInputError(
                path,
                f"{value} is outside the allowed range [{low}, {high}]; not clipped",
            )
        return
    if "enum" in schema:
        if value not in schema["enum"]:
            raise ScopeInputError(path, f"must be one of {schema['enum']}")
        return
    raise AssertionError(
        f"schema node at {path} has no handled type"
    )  # pragma: no cover


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def validate_payload(payload) -> dict:
    """Check ``payload`` against :data:`MCP_INPUT_SCHEMA`; raise :class:`ScopeInputError`."""
    _check(payload, MCP_INPUT_SCHEMA, "")
    if not payload.get("quantities") and not payload.get("quotes"):
        raise ScopeInputError(
            "quantities", "at least one quantity or quote is required"
        )
    return payload


# ----------------------------------------------------------------------- source

_DATA_TERMS = (
    "Facts with citation from public company and regulator disclosures; each row "
    "carries its source address (SOURCE_URL). No third-party table is copied."
)
_NO_TERMS = (
    "Reuse terms of the cited sources are not recorded in the repository. The "
    "repository's MIT licence covers its code; it does not extend to source data "
    "(data/modules/cost/curated/ABEX.md, 'Terms of use')."
)
TABLES: dict[str, dict] = {
    "unit_rates": {
        "doc": "data/modules/cost/curated/UNIT_RATES.md",
        "id_column": "RATE_ID",
        "licence_note": f"{_DATA_TERMS} {_NO_TERMS}",
    },
    "sanctioned_register": {
        "doc": "docs/modules/cost/SANCTIONED_REGISTER_2016_2026.md",
        "id_column": "PROJECT",
        "licence_note": f"{_DATA_TERMS} {_NO_TERMS}",
    },
    "field_opex": {
        "doc": "data/modules/cost/curated/FIELD_OPEX.md",
        "id_column": "OBSERVATION_ID",
        "licence_note": f"{_DATA_TERMS} {_NO_TERMS} FIELD_OPEX.md 'Terms of use': "
        "not yet checked for the candidate sources.",
    },
    "cost_indices": {
        "doc": "docs/modules/cost/ESCALATION.md",
        "id_column": None,
        "licence_note": "U.S. Bureau of Labor Statistics PPI series retrieved via FRED "
        "(reference_series.manifest.json); reuse terms are not recorded in the "
        "repository. Escalation is public_only=True: the UCCI index, which is not "
        "redistributable, is never used.",
    },
}


def _default_root() -> Path:
    cwd = Path.cwd()
    if (cwd / xc.CURATED).is_dir():
        return cwd
    checkout = Path(__file__).resolve().parents[5]
    return checkout if (checkout / xc.CURATED).is_dir() else cwd


def _read_rows(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _cited(result: dict) -> dict[str, set[str]]:
    """Row ids each dataset contributes to the result (source, candidate, pending rows)."""
    cited: dict[str, set[str]] = {}

    def walk(node, dataset=None):
        if isinstance(node, dict):
            dataset = node.get("dataset", dataset)
            if "id" in node and dataset:
                cited.setdefault(dataset, set()).add(str(node["id"]))
            for key in ("candidate_rows", "pending_sources"):
                for item in node.get(key) or []:
                    if isinstance(item, str) and dataset:
                        cited.setdefault(dataset, set()).add(item)
            for child in node.values():
                walk(child, dataset)
        elif isinstance(node, list):
            for child in node:
                walk(child, dataset)

    walk(result.get("elements", []))
    walk(result.get("quantity_checks", []))
    return cited


def _index_components(result: dict) -> set[str]:
    text = json.dumps(result.get("elements", []))
    used = set()
    for path in re.findall(r'"index_used": "([^"]*)"', text):
        used |= set(re.findall(r"index_[a-z_]+", path))
    return used


def _assert_public_escalation(result: dict) -> None:
    method = result.get("money_basis", {}).get("method", "")
    if "public_only=True" not in method:
        raise RuntimeError(f"escalation is not the public-only path: {method!r}")
    other = _index_components(result) - set(PUBLIC_INDEX_COMPONENTS)
    if other:
        raise RuntimeError(
            f"escalation used non-public or non-PPI series: {sorted(other)}"
        )


def _dates(rows: list[dict[str, str]]) -> dict:
    dates = sorted({r.get("ACCESSED_DATE", "").strip() for r in rows} - {""})
    missing = sum(not r.get("ACCESSED_DATE", "").strip() for r in rows)
    out = {"retrieval_dates": dates, "rows_without_retrieval_date": missing}
    if missing:
        out["retrieval_date_note"] = (
            f"ACCESSED_DATE is not recorded for {missing} row(s); "
            "no date is supplied for them."
        )
    return out


def _manifest_series(root: Path, components) -> list[dict]:
    path = root / MANIFEST
    if not path.is_file():
        return []
    return _series(_parse_manifest(path.read_bytes()), components)


def _parse_manifest(raw: bytes) -> dict:
    """Parse the bytes of a manifest file that is present; refuse a bad one.

    Accepted: UTF-8 JSON matching :data:`MANIFEST_SCHEMA` whose
    ``retrieved_date`` is a real ``YYYY-MM-DD`` date. Anything else (``null``,
    ``[]``, ``{}``, a missing or non-list ``series``, a non-text or blank series
    field, ``NaN``, ``true`` or a number where text is due, an impossible date,
    bytes that are not UTF-8 JSON) raises :class:`ScopeInputError` naming the
    field. An absent manifest is decided by the caller from the file's
    absence, never from a parsed value.
    """
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except ValueError as error:
        raise ScopeInputError(MANIFEST_FIELD, f"not UTF-8 JSON: {error}") from error
    _check(manifest, MANIFEST_SCHEMA, MANIFEST_FIELD)
    valid, message = validate_date_format(manifest["retrieved_date"], "%Y-%m-%d")
    if not valid:
        raise ScopeInputError(_join(MANIFEST_FIELD, "retrieved_date"), message)
    return manifest


def _series(manifest: dict, components) -> list[dict]:
    """Series of a manifest already checked by :func:`_parse_manifest`."""
    return [
        {
            "component": s["component"],
            "series_id": s.get("series_id"),
            "publisher": s.get("publisher"),
            "title": s.get("title"),
            "source_url": s.get("source_url"),
            "retrieval_date": manifest["retrieved_date"],
        }
        for s in sorted(manifest["series"], key=lambda s: s["component"])
        if s["component"] in components
    ]


def _repo_path(label: str) -> str:
    """Repository-relative path of a dataset label.

    ``scope_crosscheck`` labels start at the first ``data`` path component, so a
    checkout under e.g. ``/srv/data/repo`` gives ``data/repo/data/modules/...``.
    Cut at the last ``data/modules/`` instead of treating the label as a path.
    """
    index = label.rfind("data/modules/")
    return label[index:] if index >= 0 else label


def _source_block(result: dict, root: Path) -> dict:
    cited = _cited(result)
    tables = []
    for name, spec in TABLES.items():
        status = result.get("datasets", {}).get(name, {})
        files = status.get("files", {})
        entry = {
            "table": name,
            "status": status.get("status", "not read"),
            "files": [
                {
                    "path": _repo_path(label),
                    "sha256": digest,
                    "address": REPO_URL + _repo_path(label),
                }
                for label, digest in sorted(files.items())
            ],
            "doc": spec["doc"],
            "licence": None,
            "licence_note": spec["licence_note"],
        }
        if name == "cost_indices":
            series = _manifest_series(root, _index_components(result))
            entry["series_used"] = series
            entry["source_addresses"] = sorted({s["source_url"] for s in series})
            entry["retrieval_dates"] = sorted(
                {s["retrieval_date"] for s in series if s["retrieval_date"]}
            )
        else:
            ids = cited.get(name, set())
            rows = [
                row
                for label in sorted(files)
                for row in _read_rows(root / _repo_path(label))
                if row.get(spec["id_column"], "") in ids
            ]
            entry["rows_cited"] = len(rows)
            entry["source_addresses"] = sorted(
                {r["SOURCE_URL"].strip() for r in rows} - {""}
            )
            entry.update(_dates(rows))
        tables.append(entry)
    return {
        "licence": {
            "code": "MIT (repository LICENSE)",
            "data": f"{_DATA_TERMS} {_NO_TERMS}",
        },
        "tables": tables,
    }


# ------------------------------------------------------------------------- tool


def _canonical(value):
    return json.loads(json.dumps(value, sort_keys=True, allow_nan=False))


def mcp_tool(payload: dict, *, root: Path | str | None = None) -> dict:
    """Run ``cross_check`` on a JSON scope and return deterministic JSON with sources.

    Raises :class:`ScopeInputError` (a ``ValueError`` naming the field) for input
    the schema or ``cross_check`` refuses, and ``RuntimeError`` if any restatement
    used a series other than the public BLS PPI blend.
    """
    validate_payload(payload)
    base = Path(root) if root is not None else _default_root()
    try:
        result = xc.cross_check(payload, root=base)
    except ScopeInputError:
        raise
    except ValueError as error:
        message = str(error)
        match = re.match(r"(quotes\.[a-z_]+|quantities\.[a-z_]+|[a-z_]+)", message)
        raise ScopeInputError(match.group(1) if match else "", message) from error
    _assert_public_escalation(result)
    result = dict(result)
    result["tool"] = TOOL_NAME
    result["tool_version"] = TOOL_VERSION
    result["function"] = {"name": FUNCTION, "schema_version": xc.SCHEMA_VERSION}
    result["source"] = _source_block(result, base)
    return _canonical(result)


# --------------------------------------------------------------------- snapshot

_SNAPSHOT_CSVS = {
    "unit_rates": [xc.CURATED / "unit_rates.csv"],
    "field_opex": [xc.CURATED / "field_opex_observations.csv"],
    "sanctioned_register": [
        Path("data/modules/cost/staging") / name
        for name in (
            "africa-middle-east-2016-2026.csv",
            "americas-2016-2026.csv",
            "asia-pacific-caspian-2016-2026.csv",
            "europe-2016-2026.csv",
        )
    ],
}
PUBLIC_INDEX_CSV = "cost_component_timeseries.public_ppi.csv"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows(raw: bytes) -> tuple[list[str] | None, list[dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
    rows = list(reader)
    return reader.fieldnames, rows


def build_snapshot(out_dir: Path | str, root: Path | str | None = None) -> dict:
    """Write the curated CSVs the tool reads plus ``snapshot.json``; return the sidecar.

    The cost index table is written filtered to the public BLS PPI rows the tool
    may use; UCCI and other rows are left out. No network access.

    ``out_dir`` and ``root`` are paths (``str`` or ``os.PathLike``); ``root``
    ``None`` means the checkout. Every input (the six CSVs, the cost index
    table and, when present, the reference-series manifest) is frozen by
    :func:`~worldenergydata.common.artifact_snapshot.build_artifacts` before it
    is parsed; copies, row counts, dates and digests all come from those bytes.
    The outputs are staged and published together only after every input is
    re-hashed unchanged, so a missing or changed input raises
    :class:`~worldenergydata.common.input_snapshot.InputIntegrityError` and
    leaves the files already in ``out_dir`` as they were.

    Accepted ``out_dir`` and ``root``: ``str`` or ``os.PathLike`` giving a
    nonblank text path with no NUL byte. A bool, number (NumPy types included,
    and ``np.timedelta64``), NaN, masked value, complex, ``datetime``,
    ``timedelta`` or ``bytes`` raises ``TypeError`` before anything is read or
    written; blank or NUL-bearing text raises :class:`ScopeInputError`. A
    reference-series manifest that is present must pass :func:`_parse_manifest`
    or the run raises :class:`ScopeInputError` and writes nothing.
    """
    for field, value in (("out_dir", out_dir), ("root", root)):
        if value is None and field == "root":
            continue
        if not isinstance(value, (str, os.PathLike)):
            raise TypeError(f"{field} must be a path, not {type(value).__name__}")
        text = os.fspath(value)
        if not isinstance(text, str):
            raise TypeError(f"{field} must be a text path, not {type(text).__name__}")
        _check(text, _PATH_TEXT, field)
    base = Path(root) if root is not None else _default_root()
    out = Path(out_dir)
    sources = [(name, rel) for name, paths in _SNAPSHOT_CSVS.items() for rel in paths]
    inputs = {rel.as_posix(): base / rel for _, rel in sources}
    inputs[xc.INDICES.as_posix()] = base / xc.INDICES
    if (base / MANIFEST).is_file():
        inputs[MANIFEST.as_posix()] = base / MANIFEST
    output_ids = [rel.name for _, rel in sources] + [PUBLIC_INDEX_CSV, "snapshot.json"]
    sidecar = {}

    def render(frozen, stage):
        files = []
        for name, rel in sources:
            raw = frozen.bytes[rel.as_posix()]
            stage.write(rel.name, raw)
            _, rows = _rows(raw)
            files.append(
                {
                    "path": rel.name,
                    "table": name,
                    "source_path": rel.as_posix(),
                    "address": REPO_URL + rel.as_posix(),
                    "sha256": stage.sha256[rel.name],
                    "rows": len(rows),
                    "source_addresses": sorted(
                        {r.get("SOURCE_URL", "").strip() for r in rows} - {""}
                    ),
                    **_dates(rows),
                    "licence": None,
                    "licence_note": TABLES[name]["licence_note"],
                }
            )
        fieldnames, rows = _rows(frozen.bytes[xc.INDICES.as_posix()])
        index_rows = [r for r in rows if r["COMPONENT"] in PUBLIC_INDEX_COMPONENTS]
        text = io.StringIO(newline="")
        writer = csv.DictWriter(text, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(index_rows)
        stage.write(PUBLIC_INDEX_CSV, text.getvalue().encode("utf-8"))
        manifest = frozen.bytes.get(MANIFEST.as_posix())
        series = (
            []
            if manifest is None
            else _series(_parse_manifest(manifest), PUBLIC_INDEX_COMPONENTS)
        )
        files.append(
            {
                "path": PUBLIC_INDEX_CSV,
                "table": "cost_indices",
                "source_path": xc.INDICES.as_posix(),
                "source_sha256": frozen.sha256[xc.INDICES.as_posix()],
                "address": REPO_URL + xc.INDICES.as_posix(),
                "filter": f"COMPONENT in {list(PUBLIC_INDEX_COMPONENTS)}",
                "sha256": stage.sha256[PUBLIC_INDEX_CSV],
                "rows": len(index_rows),
                "source_addresses": sorted(
                    {r["SOURCE_URL"].strip() for r in index_rows}
                ),
                **_dates(index_rows),
                "series": series,
                "licence": None,
                "licence_note": TABLES["cost_indices"]["licence_note"],
            }
        )
        sidecar.update(
            _canonical(
                {
                    "tool": TOOL_NAME,
                    "tool_version": TOOL_VERSION,
                    "function": {
                        "name": FUNCTION,
                        "schema_version": xc.SCHEMA_VERSION,
                    },
                    "licence": {
                        "code": "MIT (repository LICENSE)",
                        "data": f"{_DATA_TERMS} {_NO_TERMS}",
                    },
                    "files": sorted(files, key=lambda f: f["path"]),
                }
            )
        )
        text = json.dumps(sidecar, indent=2, sort_keys=True) + "\n"
        stage.write("snapshot.json", text.encode("utf-8"))

    snapshot = build_artifacts(inputs, output_ids, render)
    publish_artifacts(snapshot, {identity: out / identity for identity in output_ids})
    return sidecar
