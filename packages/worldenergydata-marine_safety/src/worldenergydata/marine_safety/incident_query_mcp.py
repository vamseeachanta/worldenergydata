"""MCP-ready ``marine_incident_query`` tool over a held, live-only incident snapshot.

Counts marine casualties per year and incident type for one source
(``maib``, ``ntsb``, ``uscg`` or ``tsb``) between two years, with optional
vessel type, incident type and region filters, and returns up to 50 matching
records. JSON in, JSON out, no network access at call time.

Data path. The tool never reads the importers or the built-in synthetic set.
It reads a snapshot CSV plus a JSON sidecar written by
``scripts/mcp/build_marine_incident_snapshot.py``, which runs
:class:`~worldenergydata.marine_safety.cross_database.CrossDatabaseAnalyzer`
with ``allow_synthetic=False`` over source files downloaded by hand. The tool
refuses to answer when:

- the snapshot is absent (``SnapshotUnavailableError``, naming the builder);
- the CSV SHA-256 differs from the sidecar, or the sidecar does not record
  ``data_kind == "live"``;
- any held record id equals an id of the built-in synthetic set (#2344);
- the requested source is not held, or the years fall outside the years the
  snapshot holds for that source (``McpInputError`` naming the field).

The normalised code lists (vessel type, incident type, region) are those of
``cross_database``; the per-source mappings are approximate and are listed in
``notes`` of every result.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Mapping

TOOL_NAME = "marine_incident_query"
TOOL_VERSION = "1.2.0"
FUNCTION = "worldenergydata.marine_safety.cross_database.CrossDatabaseAnalyzer.query"
MAX_RECORDS = 50
SNAPSHOT_CSV = Path("data/modules/marine_safety/mcp/marine_incident_snapshot.csv")
BUILDER = "scripts/mcp/build_marine_incident_snapshot.py"

SOURCES = ("maib", "ntsb", "uscg", "tsb")
# Unified code lists from cross_database (_INCIDENT_TYPE_MAP, _VESSEL_TYPE_MAP
# and the _normalize_region_* helpers).
INCIDENT_TYPES = (
    "collision",
    "grounding",
    "fire",
    "flooding",
    "capsizing",
    "man_overboard",
    "personnel_injury",
    "machinery_failure",
    "structural",
    "explosion",
    "other",
)
VESSEL_TYPES = (
    "tanker",
    "fishing",
    "passenger",
    "bulk_carrier",
    "general_cargo",
    "container",
    "offshore",
    "tug",
    "other",
)
REGIONS = (
    "north_sea",
    "atlantic",
    "mediterranean",
    "pacific",
    "indian_ocean",
    "gulf_of_mexico",
    "arctic",
    "other",
)

# Publisher, licence and the attribution line each licence requires.
SOURCE_LICENCES: dict[str, dict[str, str]] = {
    "maib": dict(
        publisher="UK Marine Accident Investigation Branch (MAIB)",
        licence="Open Government Licence v3.0",
        attribution=(
            "Contains public sector information licensed under the "
            "Open Government Licence v3.0."
        ),
    ),
    "tsb": dict(
        publisher="Transportation Safety Board of Canada (TSB)",
        licence="Open Government Licence - Canada",
        attribution=(
            "Contains information licensed under the Open Government Licence - Canada."
        ),
    ),
    "ntsb": dict(
        publisher="US National Transportation Safety Board (NTSB)",
        licence="US Government work, public domain",
        attribution="Source: US National Transportation Safety Board.",
    ),
    "uscg": dict(
        publisher="US Coast Guard (USCG)",
        licence="US Government work, public domain",
        attribution="Source: US Coast Guard.",
    ),
}

SNAPSHOT_COLUMNS = (
    "source",
    "incident_id",
    "date",
    "year",
    "incident_type",
    "vessel_type",
    "region",
)

_REQUIRED = ("source", "start_year", "end_year")
_OPTIONAL = {
    "vessel_type": VESSEL_TYPES,
    "incident_type": INCIDENT_TYPES,
    "region": REGIONS,
}
_FIELDS = _REQUIRED + tuple(_OPTIONAL)

MCP_INPUT_SCHEMA: dict = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": TOOL_NAME,
    "description": (
        "Count marine casualties per year and incident type for one source "
        "and return up to 50 matching records (count, dimensionless)."
    ),
    "type": "object",
    "properties": {
        "source": {
            "type": "string",
            "enum": list(SOURCES),
            "description": (
                "Investigating authority (code, no unit): maib (UK), ntsb (US), uscg (US) or "
                "tsb (Canada). A source not held in the snapshot is refused."
            ),
        },
        "start_year": {
            "type": "integer",
            "description": (
                "First calendar year of occurrence, inclusive (yr). Must lie "
                "within the years the snapshot holds for the source; refused, "
                "never clipped."
            ),
        },
        "end_year": {
            "type": "integer",
            "description": (
                "Last calendar year of occurrence, inclusive (yr); not before "
                "start_year and within the held years for the source."
            ),
        },
        "vessel_type": {
            "type": "string",
            "enum": list(VESSEL_TYPES),
            "description": "Optional normalised vessel type (code, no unit).",
        },
        "incident_type": {
            "type": "string",
            "enum": list(INCIDENT_TYPES),
            "description": "Optional normalised incident type (code, no unit).",
        },
        "region": {
            "type": "string",
            "enum": list(REGIONS),
            "description": (
                "Optional normalised sea region (code, no unit). Refused for a "
                "source whose regions are not classified (maib)."
            ),
        },
    },
    "required": list(_REQUIRED),
    "additionalProperties": False,
}


class McpInputError(ValueError):
    """Refused tool input; ``field`` names the offending payload field."""

    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field


class SnapshotUnavailableError(RuntimeError):
    """No usable live snapshot is held; the message names what to build."""


def _repo_root() -> Path:
    # packages/worldenergydata-marine_safety/src/worldenergydata/marine_safety/<file>
    return Path(__file__).resolve().parents[5]


def sidecar_path(csv_path: Path) -> Path:
    return Path(csv_path).with_suffix(".json")


def rows_csv(rows: list[dict]) -> str:
    """Canonical UTF-8/LF CSV text of snapshot rows (sorted, fixed columns)."""
    ordered = sorted(rows, key=lambda r: (r["source"], r["date"], r["incident_id"]))
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=SNAPSHOT_COLUMNS, lineterminator="\n", extrasaction="ignore"
    )
    writer.writeheader()
    writer.writerows(ordered)
    return buffer.getvalue()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def synthetic_ids() -> set[tuple[str, str]]:
    """(source, incident_id) pairs of the built-in synthetic set (#2344)."""
    from worldenergydata.marine_safety._cross_database_data import (
        SYNTHETIC_INCIDENTS,
    )

    return {(str(r["source"]), str(r["incident_id"])) for r in SYNTHETIC_INCIDENTS}


def _snapshot_date(value: object, field: str) -> date:
    """Require the calendar date format written by the snapshot builder."""
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            pass
        else:
            if value == parsed.isoformat():
                return parsed
    raise SnapshotUnavailableError(f"invalid snapshot {field}; expected YYYY-MM-DD")


def load_snapshot(csv_path: Path) -> tuple[list[dict], dict]:
    """Read and verify a snapshot; refuse anything not provably live."""
    csv_path = Path(csv_path)
    meta_path = sidecar_path(csv_path)
    if not csv_path.is_file() or not meta_path.is_file():
        raise SnapshotUnavailableError(
            f"no marine incident snapshot at {csv_path.as_posix()} (+ .json); "
            f"download the source files by hand and run {BUILDER}"
        )
    text = csv_path.read_bytes().decode("utf-8")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if not isinstance(meta, dict) or meta.get("data_kind") != "live":
        raise SnapshotUnavailableError("snapshot sidecar does not record live data")
    if sha256_text(text) != meta.get("csv_sha256"):
        raise SnapshotUnavailableError("snapshot CSV does not match its sidecar sha256")
    rows = list(csv.DictReader(io.StringIO(text)))
    held = meta.get("sources")
    if not isinstance(held, dict) or not held:
        raise SnapshotUnavailableError("snapshot sources must be a nonempty mapping")
    fake = synthetic_ids()
    seen: set[tuple[str, str]] = set()
    years: dict[str, list[int]] = defaultdict(list)
    for row in rows:
        if row["source"] not in held:
            raise SnapshotUnavailableError(
                f"snapshot row of source {row['source']!r} has no sidecar entry"
            )
        key = (row["source"], row["incident_id"])
        if key in fake:
            raise SnapshotUnavailableError(
                f"snapshot holds synthetic record {row['incident_id']}; rebuild it"
            )
        # A repeated record would be counted twice in every total (#2511).
        if key in seen:
            raise SnapshotUnavailableError(
                f"snapshot repeats {row['source']} record {row['incident_id']}; "
                "rebuild it"
            )
        seen.add(key)
        incident_date = _snapshot_date(row.get("date"), "incident date")
        if row.get("year") != row["date"][:4]:
            raise SnapshotUnavailableError(
                f"snapshot record {row['incident_id']} has year {row.get('year')!r} "
                f"for date {row['date']!r}; rebuild it"
            )
        row["year"] = incident_date.year
        years[row["source"]].append(incident_date.year)
    for source, entry in held.items():
        if source not in SOURCE_LICENCES or not isinstance(entry, dict):
            raise SnapshotUnavailableError(f"invalid snapshot source {source!r}")
        for field in ("publisher", "licence", "attribution"):
            if entry.get(field) != SOURCE_LICENCES[source][field]:
                raise SnapshotUnavailableError(
                    f"snapshot {field} does not match {source}; rebuild it"
                )
        address = entry.get("address")
        if not isinstance(address, str) or not address.strip():
            raise SnapshotUnavailableError(f"missing snapshot address for {source}")
        _snapshot_date(entry.get("retrieval_date"), "retrieval_date")
        observed = years[source]
        expected = entry.get("records_held")
        if not observed or type(expected) is not int or len(observed) != expected:
            raise SnapshotUnavailableError(
                f"snapshot holds {len(observed)} {source} rows; its sidecar "
                f"records_held is {expected}; rebuild it"
            )
        # The builder sets coverage from the first and last dated incidents.
        # A wider sidecar would otherwise return false zeros for unheld years.
        for field, actual in (
            ("first_year", min(observed)),
            ("last_year", max(observed)),
        ):
            if type(entry.get(field)) is not int or entry[field] != actual:
                raise SnapshotUnavailableError(
                    f"snapshot {field} does not match {source} records; rebuild it"
                )
    return rows, meta


def _check_payload(payload: object, meta: dict) -> dict:
    if not isinstance(payload, Mapping):
        raise McpInputError("payload", "must be a JSON object")
    for field in payload:
        if field not in _FIELDS:
            raise McpInputError(
                str(field), "unknown field; allowed: " + ", ".join(_FIELDS)
            )
    for field in _REQUIRED:
        if field not in payload:
            raise McpInputError(field, "required field missing")
    source = payload["source"]
    if source not in SOURCES:
        raise McpInputError("source", f"must be one of {', '.join(SOURCES)}")
    held = meta["sources"].get(source)
    if held is None:
        raise McpInputError(
            "source",
            f"{source} is not held in the snapshot (held: "
            f"{', '.join(sorted(meta['sources'])) or 'none'}); refused",
        )
    first, last = int(held["first_year"]), int(held["last_year"])
    years = {}
    for field in ("start_year", "end_year"):
        year = payload[field]
        if isinstance(year, bool) or not isinstance(year, int):
            raise McpInputError(field, "must be an integer calendar year")
        if not first <= year <= last:
            raise McpInputError(
                field,
                f"{year} is outside the {source} years held in the snapshot, "
                f"{first}-{last}; refused, not clipped",
            )
        years[field] = year
    if years["start_year"] > years["end_year"]:
        raise McpInputError("end_year", "must not be before start_year")
    filters = {}
    for field, allowed in _OPTIONAL.items():
        if field in payload:
            if payload[field] not in allowed:
                raise McpInputError(field, f"must be one of {', '.join(allowed)}")
            filters[field] = payload[field]
    if "vessel_type" in filters and not held.get("vessel_types_classified"):
        raise McpInputError(
            "vessel_type",
            f"{source} vessel types are not classified in the snapshot (no "
            "linked vessel file); refused rather than report zero counts",
        )
    if "region" in filters and not held["regions_classified"]:
        raise McpInputError(
            "region",
            f"{source} gives a coastal state, not a sea region; refused rather "
            "than count all UK waters as one sea",
        )
    return dict(source=source, **years, **filters)


def mcp_tool(payload: dict, *, snapshot_path: Path | None = None) -> dict:
    """Run ``marine_incident_query``; refuse invalid input with ``McpInputError``."""
    path = (
        Path(snapshot_path)
        if snapshot_path is not None
        else _repo_root() / SNAPSHOT_CSV
    )
    rows, meta = load_snapshot(path)
    query = _check_payload(payload, meta)
    source = query["source"]
    years = range(query["start_year"], query["end_year"] + 1)
    match = [
        row
        for row in rows
        if row["source"] == source
        and row["year"] in years
        and all(row[f] == query[f] for f in _OPTIONAL if f in query)
    ]
    by_year = Counter(row["year"] for row in match)
    by_year_type = Counter((row["year"], row["incident_type"]) for row in match)
    newest = sorted(match, key=lambda r: (r["date"], r["incident_id"]), reverse=True)
    held = meta["sources"][source]
    return dict(
        tool=TOOL_NAME,
        tool_version=TOOL_VERSION,
        function=FUNCTION,
        input=query,
        count_unit="incidents",
        total=len(match),
        count_by_year=[dict(year=y, count=by_year.get(y, 0)) for y in years],
        count_by_year_and_type=[
            dict(year=y, incident_type=t, count=n)
            for (y, t), n in sorted(by_year_type.items())
        ],
        records=[
            dict(
                source_id=row["incident_id"],
                date=row["date"],
                vessel_type=row["vessel_type"],
                incident_type=row["incident_type"],
                region=row["region"] or None,
                source_address=held["address"],
                licence=held["licence"],
                attribution=held["attribution"],
            )
            for row in newest[:MAX_RECORDS]
        ],
        records_truncated=len(match) > MAX_RECORDS,
        records_order="newest first, at most 50",
        data_kind="live",
        notes=[
            "Incident, vessel and region codes are normalised from the source "
            "classification by cross_database; the mapping is approximate.",
            f"Rows read from the source file: {held['records_read']}; not "
            f"parsed: {held['records_not_parsed']}; without a readable date "
            f"(left out of the snapshot): {held['records_undated']}.",
        ]
        + (
            []
            if held.get("vessel_types_classified")
            else [
                f"{source} vessel types are not classified (no linked vessel "
                "file); every record's vessel_type is 'other'."
            ]
        )
        + list(held["notes"]),
        source=dict(
            publisher=held["publisher"],
            address=held["address"],
            retrieval_date=held["retrieval_date"],
            licence=held["licence"],
            attribution=held["attribution"],
            raw_files=held["raw_files"],
            snapshot=path.name,
            snapshot_label=meta.get("label"),
            snapshot_sha256=meta["csv_sha256"],
            years_held=dict(
                first_year=int(held["first_year"]), last_year=int(held["last_year"])
            ),
        ),
    )
