"""MCP tool ``bsee_lease_history``: BOEM lease ownership and assignments (#2379).

:func:`mcp_tool` takes a JSON object and returns a JSON object: the rows of
:func:`worldenergydata.bsee.boem_lease_history.lease_history` for one lease or
for every lease on a block, with the source files (BOEM addresses, SHA-256,
retrieval date, licence) and the tool and function versions.

The data comes from a local folder, never from the network at call time. The
folder is either a bundled snapshot written by :func:`build_snapshot`
(``scripts/mcp/build_bsee_lease_history_snapshot.py``) or a folder of BOEM raw
lease files as :class:`~worldenergydata.bsee.boem_lease_history.BoemLeaseSource`
reads them. The default is the snapshot under
``<data root>/modules/bsee/boem_lease_history_snapshot``.

Input is checked against :data:`MCP_INPUT_SCHEMA`; invalid or out-of-range input
raises :class:`McpInputError` naming the field. Nothing is clipped. Output is
deterministic: no call-time timestamps, rows in the order ``lease_history``
gives them.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from worldenergydata.bsee.boem_lease_history import (
    COLUMNS,
    LEASE_HISTORY_VERSION,
    MEMBER_COLUMNS,
    BoemLeaseSource,
    _block,
    _Builder,
    _sort_key,
    lease_history,
    normalize_lease_number,
)

TOOL_NAME = "bsee_lease_history"
TOOL_VERSION = "1.0.0"
FUNCTION = "worldenergydata.bsee.boem_lease_history.lease_history"

LICENCE = "US Government work, public domain"
PUBLISHER = "Bureau of Ocean Energy Management (BOEM)"
CREDIT = "Source: Bureau of Ocean Energy Management (BOEM)."
# Same addresses as worldenergydata.bsee.boem_lease_fetch (kept here so the
# tool does not import the HTTP client).
ARCHIVE_URLS: dict[str, str] = {
    "LeaseOwnerRawData": "https://www.data.boem.gov/Leasing/Files/LeaseOwnerRawData.zip",
    "SerialRegRawData": "https://www.data.boem.gov/Leasing/Files/SerialRegRawData.zip",
    "LABRawData": "https://www.data.boem.gov/Leasing/Files/LABRawData.zip",
    "DeepQualRawData": "https://www.data.boem.gov/Other/Files/DeepQualRawData.zip",
}
TERMS_URLS = [
    "https://www.boem.gov/about-boem/disclaimer-liability-and-endorsement",
    "https://www.data.boem.gov/Main/HtmlPage.aspx?page=Disclaimer",
]
NO_RETRIEVAL_NOTE = (
    "No retrieval date is recorded alongside these files "
    "(no manifest.json or provenance.json in the source folder)."
)

SNAPSHOT_ROWS = "bsee_lease_history.csv"
SNAPSHOT_BLOCKS = "bsee_lease_history_blocks.csv"
SNAPSHOT_SIDECAR = "bsee_lease_history.json"
BLOCK_COLUMNS = ["area_code", "block_number", "lease_number"]

BLOCK_MIN, BLOCK_MAX = 1, 99999
AS_OF_MIN, AS_OF_MAX = date(1900, 1, 1), date(2099, 12, 31)
_DATE_COLUMNS = (
    "event_date",
    "effective_date",
    "approval_date",
    "end_date",
    "sale_date",
)
_AREA_RE = re.compile(r"^[A-Za-z]{2}$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

MCP_INPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": TOOL_NAME,
    "description": (
        "Owners, working-interest shares and assignment dates of a US Gulf "
        "offshore lease, or of every lease BOEM lists on a block, from the BOEM "
        "raw lease files. Give either `lease`, or `area` with `block`."
    ),
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "lease": {
            "type": "string",
            "minLength": 1,
            "maxLength": 16,
            "pattern": r"^(?:[Oo][Cc][Ss][- ]?)?[A-Za-z]?[- ]?0*\d{1,6}$",
            "description": (
                "BOEM lease number, dimensionless identifier, e.g. 'G28148' "
                "(also accepted: 'OCS-G 28148', '28148' which means G28148). "
                "Not allowed with `area`/`block`."
            ),
        },
        "area": {
            "type": "string",
            "pattern": "^[A-Za-z]{2}$",
            "description": (
                "BOEM two-letter protraction area code, dimensionless, e.g. "
                "'MC' (Mississippi Canyon), 'GC' (Green Canyon), 'WR' (Walker "
                "Ridge). Case-insensitive. Requires `block`."
            ),
        },
        "block": {
            "type": "integer",
            "minimum": BLOCK_MIN,
            "maximum": BLOCK_MAX,
            "description": (
                "BOEM block number within `area`, dimensionless positive integer "
                f"({BLOCK_MIN} to {BLOCK_MAX}; the upper bound is a sanity "
                "bound). Requires `area`. A block on which BOEM lists no lease "
                "is refused."
            ),
        },
        "as_of": {
            "type": "string",
            "format": "date",
            "pattern": r"^\d{4}-\d{2}-\d{2}$",
            "description": (
                "ISO 8601 calendar date YYYY-MM-DD (UTC calendar day), "
                f"{AS_OF_MIN.isoformat()} to {AS_OF_MAX.isoformat()}. Keeps only "
                "rows whose event_date is on or before this date (the recorded "
                "history up to that day); undated rows, such as the status at "
                "retrieval, are dropped. It does not compute the holders on that "
                "date: serial-register owner rows carry no end date."
            ),
        },
    },
    "oneOf": [
        {
            "required": ["lease"],
            "not": {"anyOf": [{"required": ["area"]}, {"required": ["block"]}]},
        },
        {"required": ["area", "block"], "not": {"required": ["lease"]}},
    ],
}  # fmt: skip

ROW_UNITS = {
    "share_pct": "percent of the lease or aliquot held, 0 to 100",
    "block_number": "BOEM block number, dimensionless",
    "event_date": "ISO 8601 date",
    "effective_date": "ISO 8601 date",
    "approval_date": "ISO 8601 date",
    "end_date": "ISO 8601 date",
    "sale_date": "ISO 8601 date",
    "source_record": "1-based data record in source_file, header excluded",
}


class McpInputError(ValueError):
    """Input refused; ``field`` names the offending input field."""

    def __init__(self, field: str, message: str) -> None:
        self.field = field
        super().__init__(f"{field}: {message}")


# -- input --------------------------------------------------------------------
def validate_input(payload: Any) -> dict[str, Any]:
    """Check ``payload`` against :data:`MCP_INPUT_SCHEMA`; return the normalized query."""
    if not isinstance(payload, Mapping):
        raise McpInputError("payload", "must be a JSON object")
    allowed = set(MCP_INPUT_SCHEMA["properties"])
    for key in sorted(payload, key=str):
        if key not in allowed:
            raise McpInputError(str(key), f"unknown field; allowed: {sorted(allowed)}")

    query: dict[str, Any] = {}
    has_lease = "lease" in payload
    if has_lease and ("area" in payload or "block" in payload):
        raise McpInputError(
            "lease", "give either `lease` or `area` with `block`, not both"
        )
    if has_lease:
        raw = payload["lease"]
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 16:
            raise McpInputError("lease", "must be a BOEM lease number such as 'G28148'")
        try:
            query["lease"] = normalize_lease_number(raw)
        except ValueError:
            raise McpInputError(
                "lease", f"{raw!r} is not a BOEM lease number such as 'G28148'"
            ) from None
    else:
        if "area" not in payload:
            if "block" in payload:
                raise McpInputError("area", "required with `block`")
            raise McpInputError("lease", "give `lease`, or `area` with `block`")
        area = payload["area"]
        if not isinstance(area, str) or not _AREA_RE.match(area):
            raise McpInputError(
                "area",
                f"{area!r} is not a two-letter protraction area code such as 'MC'",
            )
        if "block" not in payload:
            raise McpInputError("block", "required with `area`")
        block = payload["block"]
        if isinstance(block, bool) or not isinstance(block, int):
            raise McpInputError("block", f"{block!r} is not an integer")
        if not BLOCK_MIN <= block <= BLOCK_MAX:
            raise McpInputError(
                "block", f"{block} is outside {BLOCK_MIN} to {BLOCK_MAX}"
            )
        query["area"] = area.upper()
        query["block"] = block

    if "as_of" in payload:
        raw = payload["as_of"]
        if not isinstance(raw, str) or not _ISO_DATE_RE.match(raw):
            raise McpInputError("as_of", f"{raw!r} is not an ISO date YYYY-MM-DD")
        try:
            when = date.fromisoformat(raw)
        except ValueError:
            raise McpInputError("as_of", f"{raw!r} is not a calendar date") from None
        if not AS_OF_MIN <= when <= AS_OF_MAX:
            raise McpInputError(
                "as_of",
                f"{raw} is outside {AS_OF_MIN.isoformat()} to {AS_OF_MAX.isoformat()}",
            )
        query["as_of"] = when.isoformat()
    return query


# -- values -------------------------------------------------------------------
def _json_value(value: Any) -> Any:
    """One cell as JSON: ISO dates, plain numbers, None for missing or empty."""
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, date):
        return value.isoformat()
    if hasattr(value, "item"):  # numpy scalar
        return _json_value(value.item())
    if isinstance(value, str) and value == "":
        return None
    return value


def _rows_from_frame(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return [
        {column: _json_value(record[column]) for column in COLUMNS}
        for record in frame.to_dict(orient="records")
    ]


def _typed_from_csv(raw: dict[str, str]) -> dict[str, Any]:
    """Snapshot CSV row back to the Python types ``lease_history`` builds."""
    record: dict[str, Any] = {}
    for column in COLUMNS:
        text = raw[column]
        if text == "":
            record[column] = None
        elif column in _DATE_COLUMNS:
            record[column] = date.fromisoformat(text)
        elif column in ("block_number", "source_record"):
            record[column] = int(text)
        elif column == "share_pct":
            record[column] = float(text)
        else:
            record[column] = text
    return record


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# -- source description ---------------------------------------------------------
def _retrieval_metadata(root: Path) -> dict[str, dict[str, Any]]:
    """Per-member URL, retrieval time and upstream digest from local metadata."""
    found: dict[str, dict[str, Any]] = {}
    manifest = root / "manifest.json"
    provenance = root / "provenance.json"
    if manifest.is_file():  # written by boem_lease_fetch.fetch_boem_lease_archives
        data = json.loads(manifest.read_text())
        for archive, entry in data.get("archives", {}).items():
            for member, info in entry.get("members", {}).items():
                found[member] = {
                    "archive_url": entry.get("source_url"),
                    "retrieved_utc": data.get("retrieved_utc"),
                    "upstream_sha256": info.get("sha256"),
                }
    elif provenance.is_file():  # committed excerpt fixtures
        data = json.loads(provenance.read_text())
        for member, info in data.get("members", {}).items():
            found[member] = {
                "archive_url": info.get("source_url"),
                "retrieved_utc": info.get("retrieved_utc"),
                "upstream_sha256": info.get("member_sha256"),
            }
    return found


def describe_raw_source(src: BoemLeaseSource) -> dict[str, Any]:
    """The ``source`` block for a folder of BOEM raw lease files."""
    metadata = _retrieval_metadata(src.root)
    files = []
    for member in MEMBER_COLUMNS:
        digest = src.digest(member)
        if digest is None:
            continue
        archive, name = member.split("/", 1)
        meta = metadata.get(member, {})
        retrieved = meta.get("retrieved_utc")
        entry = {
            "member": member,
            "archive_url": meta.get("archive_url") or ARCHIVE_URLS[archive],
            "file": name,
            "sha256": digest,
            "retrieved_utc": retrieved,
            "retrieval_date": retrieved[:10] if retrieved else None,
            "retrieval_note": None if retrieved else NO_RETRIEVAL_NOTE,
        }
        upstream = meta.get("upstream_sha256")
        if upstream and upstream != digest:
            entry["upstream_member_sha256"] = upstream
            entry["retrieval_note"] = (
                "Excerpt of the BOEM member; upstream_member_sha256 is the "
                "digest of the full member as retrieved."
            )
        files.append(entry)
    return {
        "publisher": PUBLISHER,
        "licence": LICENCE,
        "credit": CREDIT,
        "terms_urls": TERMS_URLS,
        "files": files,
        "missing_members": src.missing_members(),
    }


# -- snapshot -------------------------------------------------------------------
def build_snapshot(source: BoemLeaseSource | str | Path, out_dir: str | Path) -> dict:
    """Write the bundled snapshot of every lease in ``source`` to ``out_dir``.

    Files: ``bsee_lease_history.csv`` (every ``lease_history`` row, lease by
    lease), ``bsee_lease_history_blocks.csv`` (area, block, lease as the block
    lookup sees them) and the sidecar ``bsee_lease_history.json`` (source files
    with BOEM addresses, SHA-256 and retrieval dates; SHA-256 of both CSVs).
    Returns the sidecar. Reads local files only.
    """
    src = source if isinstance(source, BoemLeaseSource) else BoemLeaseSource(source)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    leases = sorted(
        {lease for member in MEMBER_COLUMNS for lease in src.by_lease(member)}
    )
    builder = _Builder(src)
    records: list[dict] = []
    for lease in leases:
        records.extend(sorted(builder.build(lease), key=_sort_key))
    rows_path = out / SNAPSHOT_ROWS
    _write_csv(
        rows_path,
        COLUMNS,
        [{c: _csv_cell(r[c]) for c in COLUMNS} for r in records],
    )

    blocks: set[tuple[str, int, str]] = set()
    for member, area_key, block_key in (
        ("LABRawData/mv_lease_area_block.txt", "AREA_CODE", "BLOCK_NUM"),
        ("DeepQualRawData/mv_deep_water_field_leases.txt", "AREA_CODE", "BLOCK_NUMBER"),
    ):
        for row in src.rows(member) or []:
            number = _block(row.values[block_key])
            area = row.values[area_key].strip().upper()
            lease = row.values["LEASE_NUMBER"].strip()
            if number is not None and area and lease:
                blocks.add((area, number, lease))
    blocks_path = out / SNAPSHOT_BLOCKS
    _write_csv(
        blocks_path,
        BLOCK_COLUMNS,
        [dict(zip(BLOCK_COLUMNS, map(str, b))) for b in sorted(blocks)],
    )

    sidecar = {
        "tool": TOOL_NAME,
        "tool_version": TOOL_VERSION,
        "function": FUNCTION,
        "function_version": LEASE_HISTORY_VERSION,
        "source": describe_raw_source(src),
        "outputs": {
            SNAPSHOT_ROWS: {
                "sha256": _sha256(rows_path),
                "rows": len(records),
                "leases": len(leases),
                "columns": COLUMNS,
            },
            SNAPSHOT_BLOCKS: {
                "sha256": _sha256(blocks_path),
                "rows": len(blocks),
                "columns": BLOCK_COLUMNS,
            },
        },
    }
    (out / SNAPSHOT_SIDECAR).write_text(
        json.dumps(sidecar, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return sidecar


def _csv_cell(value: Any) -> str:
    value = _json_value(value)
    return (
        "" if value is None else repr(value) if isinstance(value, float) else str(value)
    )


def _write_csv(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _snapshot_records(root: Path, query: dict[str, Any]) -> tuple[list[dict], dict]:
    sidecar = json.loads((root / SNAPSHOT_SIDECAR).read_text(encoding="utf-8"))
    for name, info in sidecar["outputs"].items():
        if _sha256(root / name) != info["sha256"]:
            raise ValueError(f"Snapshot file {name} does not match its sidecar sha256")
    if "lease" in query:
        wanted = {query["lease"]}
    else:
        wanted = {
            b["lease_number"]
            for b in _read_csv(root / SNAPSHOT_BLOCKS)
            if b["area_code"] == query["area"]
            and int(b["block_number"]) == query["block"]
        }
        if not wanted:
            raise McpInputError(
                "block",
                f"no lease found on {query['area']} {query['block']} in the BOEM lease data",
            )
    records = [
        _typed_from_csv(r)
        for r in _read_csv(root / SNAPSHOT_ROWS)
        if r["lease_number"] in wanted
    ]
    records.sort(key=_sort_key)
    source = dict(sidecar["source"])
    source["snapshot"] = {
        name: {"sha256": info["sha256"]}
        for name, info in sorted(sidecar["outputs"].items())
    }
    return records, source


def default_source() -> Path:
    """``<data root>/modules/bsee/boem_lease_history_snapshot``."""
    from worldenergydata.common.data_resolver import get_data_root

    return get_data_root() / "modules" / "bsee" / "boem_lease_history_snapshot"


# -- tool ---------------------------------------------------------------------
def mcp_tool(
    payload: dict, *, source: BoemLeaseSource | str | Path | None = None
) -> dict:
    """Run ``bsee_lease_history`` on a JSON payload and return a JSON object.

    ``source`` (Python only, not part of the JSON input) is a snapshot folder
    (holding ``bsee_lease_history.json``), a raw BOEM lease folder or a
    :class:`BoemLeaseSource`; the default is :func:`default_source`.
    Raises :class:`McpInputError` for refused input, including a lease or
    block with no record.
    """
    query = validate_input(payload)
    if source is None:
        source = default_source()
        if not (source / SNAPSHOT_SIDECAR).is_file():
            raise FileNotFoundError(
                "No bundled lease-history snapshot; run "
                "scripts/mcp/build_bsee_lease_history_snapshot.py"
            )

    if (
        not isinstance(source, BoemLeaseSource)
        and (Path(source) / SNAPSHOT_SIDECAR).is_file()
    ):
        records, source_block = _snapshot_records(Path(source), query)
        if not records:
            raise McpInputError(
                "lease", f"no record of lease {query['lease']} in the BOEM lease data"
            )
        rows = [{c: _json_value(r[c]) for c in COLUMNS} for r in records]
    else:
        src = source if isinstance(source, BoemLeaseSource) else BoemLeaseSource(source)
        try:
            if "lease" in query:
                frame = lease_history(query["lease"], source=src)
            else:
                frame = lease_history(query["area"], query["block"], source=src)
        except LookupError:
            if "lease" in query:
                raise McpInputError(
                    "lease",
                    f"no record of lease {query['lease']} in the BOEM lease data",
                ) from None
            raise McpInputError(
                "block",
                f"no lease found on {query['area']} {query['block']} in the BOEM lease data",
            ) from None
        rows = _rows_from_frame(frame)
        source_block = describe_raw_source(src)

    notes = [
        "Rows are kept as the source gives them; the same assignment can appear "
        "in more than one owner table (see source_file).",
        "Undated rows (status at retrieval) come last.",
    ]
    if "as_of" in query:
        rows = [
            r for r in rows if r["event_date"] and r["event_date"] <= query["as_of"]
        ]
        notes.append(
            "as_of keeps rows with event_date on or before it; undated rows are "
            "dropped. Holders on that date are not computed."
        )
    return {
        "tool": TOOL_NAME,
        "version": {
            "tool": TOOL_VERSION,
            "function": FUNCTION,
            "function_version": LEASE_HISTORY_VERSION,
        },
        "query": query,
        "leases": sorted({r["lease_number"] for r in rows}),
        "columns": list(COLUMNS),
        "units": ROW_UNITS,
        "row_count": len(rows),
        "rows": rows,
        "notes": notes,
        "source": source_block,
    }
