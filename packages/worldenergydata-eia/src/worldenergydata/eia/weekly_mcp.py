"""MCP-ready ``eia_weekly_series`` tool over a bundled EIA weekly snapshot.

Returns one EIA weekly series (crude and product stocks, refinery runs, imports,
natural gas working storage) between two dates, oldest week first. The values
come from the EIA bulk files read by
:func:`worldenergydata.eia.bulk.weekly_feed_records`, cut to the documented
series list below and bundled as ``data/modules/eia_weekly/`` (one CSV per
feed plus a JSON sidecar with SHA-256, source addresses, EIA release dates and the retrieval
date). ``scripts/mcp/build_eia_weekly_snapshot.py`` writes that snapshot.

No network access at call time. Input outside the documented lists or the
snapshot coverage is refused with the field name; nothing is clipped. A blank
or withheld EIA value is returned as ``null``, never filled.
Notes: ``docs/modules/eia/WEEKLY_SERIES_MCP.md``.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Optional

from worldenergydata.eia.bulk import BULK_BASE_URL, BULK_FEEDS

TOOL_NAME = "eia_weekly_series"
TOOL_VERSION = "1.0.0"
FUNCTION = "worldenergydata.eia.bulk.weekly_feed_records"
LICENCE = "US Government work, public domain (EIA copyright and reuse policy)"
LICENCE_URL = "https://www.eia.gov/about/copyrights_reuse.php"
PUBLISHER = "U.S. Energy Information Administration (EIA)"
MANIFEST_URL = f"{BULK_BASE_URL}/manifest.txt"
SNAPSHOT_DIR = Path("data/modules/eia_weekly")
CSV_NAMES = {
    "petroleum_weekly": "eia_petroleum_weekly.csv",
    "gas_storage_weekly": "eia_gas_storage_weekly.csv",
}
SIDECAR_NAME = "eia_weekly_series.json"
CSV_HEADER = ("series", "week_ending", "value")

# Documented series list: feed -> EIA series ids (API form, without the
# "PET."/"NG." prefix and ".W" suffix). Names and units are read from the bulk
# file into the sidecar; none are typed here.
SERIES: dict[str, tuple[str, ...]] = {
    "petroleum_weekly": (
        "WCESTUS1",  # U.S. ending stocks excluding SPR of crude oil
        "WCRSTUS1",  # U.S. ending stocks of crude oil (incl. SPR)
        "WCSSTUS1",  # U.S. ending stocks of crude oil in SPR
        "WTESTUS1",  # U.S. ending stocks excl. SPR, crude oil and products
        "WTTSTUS1",  # U.S. ending stocks, crude oil and products
        "WGTSTUS1",  # U.S. ending stocks of total gasoline
        "WDISTUS1",  # U.S. ending stocks of distillate fuel oil
        "WKJSTUS1",  # U.S. ending stocks of kerosene-type jet fuel
        "WCRFPUS2",  # U.S. field production of crude oil
        "WCRRIUS2",  # U.S. refiner net input of crude oil
        "WGIRIUS2",  # U.S. gross inputs into refineries
        "WCRIMUS2",  # U.S. imports of crude oil
        "WCRNTUS2",  # U.S. net imports of crude oil
        "WTTIMUS2",  # U.S. imports of crude oil and products
        "WTTNTUS2",  # U.S. net imports of crude oil and products
        "WGFUPUS2",  # U.S. product supplied of finished motor gasoline
    ),
    "gas_storage_weekly": (
        "NW2_EPG0_SWO_R48_BCF",  # Lower 48 working gas in storage
        "NW2_EPG0_SWO_R31_BCF",  # East region
        "NW2_EPG0_SWO_R32_BCF",  # Midwest region
        "NW2_EPG0_SWO_R33_BCF",  # South Central region
        "NW2_EPG0_SSO_R33_BCF",  # South Central salt
        "NW2_EPG0_SNO_R33_BCF",  # South Central nonsalt
        "NW2_EPG0_SWO_R34_BCF",  # Mountain region
        "NW2_EPG0_SWO_R35_BCF",  # Pacific region
    ),
}
FEED_OF = {series: feed for feed, ids in SERIES.items() for series in ids}
_FIELDS = ("feed", "series", "start_date", "end_date")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_DATE_NOTE = (
    "ISO calendar date YYYY-MM-DD (EIA week-ending date, inclusive). The range "
    "must lie inside the snapshot coverage of the series; a date outside it is "
    "refused with the covered range, never clipped."
)

MCP_INPUT_SCHEMA: dict = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": TOOL_NAME,
    "description": (
        "One EIA weekly series between two week-ending dates, from the bundled "
        "EIA bulk-file snapshot. Units: thousand barrels (stocks), thousand "
        "barrels per day (production, refinery inputs, imports, product "
        "supplied) or billion cubic feet (natural gas working storage)."
    ),
    "type": "object",
    "properties": {
        "feed": {
            "type": "string",
            "enum": list(SERIES),
            "description": (
                "EIA weekly feed (no unit): petroleum_weekly (Weekly Petroleum "
                "Status Report series, thousand barrels or thousand barrels "
                "per day) or gas_storage_weekly (Weekly Natural Gas Storage "
                "Report, billion cubic feet)."
            ),
        },
        "series": {
            "type": "string",
            "enum": sorted(FEED_OF),
            "description": (
                "EIA series id from the documented list of the chosen feed (no "
                "unit; the series unit is returned with the rows)."
            ),
        },
        "start_date": {
            "type": "string",
            "format": "date",
            "description": "First week-ending date (date). " + _DATE_NOTE,
        },
        "end_date": {
            "type": "string",
            "format": "date",
            "description": "Last week-ending date (date), not before start_date. "
            + _DATE_NOTE,
        },
    },
    "required": list(_FIELDS),
    "additionalProperties": False,
}


class McpInputError(ValueError):
    """Refused tool input; ``field`` names the offending payload field."""

    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field


def _repo_root() -> Path:
    # packages/worldenergydata-eia/src/worldenergydata/eia/<this file>
    return Path(__file__).resolve().parents[5]


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def load_snapshot(
    directory: Path, feed: str
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Read the sidecar and one feed's CSV rows; refuse a CSV whose SHA-256 differs."""
    directory = Path(directory)
    sidecar = json.loads((directory / SIDECAR_NAME).read_text(encoding="utf-8"))
    entry = sidecar["feeds"][feed]
    content = (directory / entry["csv"]).read_bytes()
    if sha256_bytes(content) != entry["csv_sha256"]:
        raise ValueError(f"{entry['csv']}: SHA-256 differs from the sidecar")
    reader = csv.DictReader(content.decode("utf-8").splitlines())
    if tuple(reader.fieldnames or ()) != CSV_HEADER:
        raise ValueError(f"{entry['csv']}: unexpected header {reader.fieldnames}")
    return sidecar, list(reader)


def _parse_date(field: str, value: object) -> str:
    if not isinstance(value, str) or not _ISO_DATE.match(value):
        raise McpInputError(field, "must be an ISO date string YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise McpInputError(field, f"{value!r} is not a calendar date") from None
    return value


def _check_payload(payload: object) -> tuple[str, str, str, str]:
    if not isinstance(payload, Mapping):
        raise McpInputError("payload", "must be a JSON object")
    for field in payload:
        if field not in _FIELDS:
            raise McpInputError(
                str(field), "unknown field; allowed: " + ", ".join(_FIELDS)
            )
    for field in _FIELDS:
        if field not in payload:
            raise McpInputError(field, "required field missing")
    feed = payload["feed"]
    if feed not in SERIES:
        raise McpInputError("feed", f"must be one of {', '.join(SERIES)}")
    series = payload["series"]
    if series not in SERIES[feed]:
        raise McpInputError(
            "series",
            f"{series!r} is not in the documented {feed} list: "
            + ", ".join(SERIES[feed]),
        )
    start = _parse_date("start_date", payload["start_date"])
    end = _parse_date("end_date", payload["end_date"])
    if end < start:
        raise McpInputError("end_date", f"{end} is before start_date {start}")
    return feed, series, start, end


def _age_days(retrieved_at_utc: str, today: date) -> int:
    return (today - datetime.fromisoformat(retrieved_at_utc).date()).days


def mcp_tool(
    payload: dict,
    *,
    data_dir: Optional[Path] = None,
    today: Optional[date] = None,
) -> dict:
    """Run ``eia_weekly_series``; refuse invalid input with ``McpInputError``.

    ``data_dir`` defaults to the bundled snapshot; ``today`` (default: the
    current date) only sets ``snapshot_age_days``.
    """
    feed, series, start, end = _check_payload(payload)
    directory = Path(data_dir) if data_dir is not None else _repo_root() / SNAPSHOT_DIR
    sidecar, rows = load_snapshot(directory, feed)
    meta = {item["series"]: item for item in sidecar["series"]}
    if series not in meta or meta[series]["feed"] != feed:
        raise ValueError(f"snapshot does not hold {feed} series {series}")
    info = meta[series]
    first, last = info["first_week"], info["last_week"]
    for field, value in (("start_date", start), ("end_date", end)):
        if not first <= value <= last:
            raise McpInputError(
                field,
                f"{value} is outside the snapshot coverage of {series}, "
                f"{first} to {last}; refused, not clipped",
            )
    selected = [
        dict(
            week_ending=row["week_ending"],
            value=float(row["value"]) if row["value"] != "" else None,
        )
        for row in rows
        if row["series"] == series and start <= row["week_ending"] <= end
    ]
    selected.sort(key=lambda row: row["week_ending"])
    source_feed = sidecar["feeds"][feed]
    notes = [
        "Values are as published in the EIA bulk file; blank or withheld "
        "observations are null and are not filled.",
        "EIA revises recent weeks; a later bulk release can differ.",
    ]
    if any(row["value"] is None for row in selected):
        notes.append("This range holds null (blank or withheld) observations.")
    return dict(
        tool=TOOL_NAME,
        tool_version=TOOL_VERSION,
        function=FUNCTION,
        input=dict(feed=feed, series=series, start_date=start, end_date=end),
        series=series,
        series_name=info["name"],
        unit=info["units"],
        frequency="weekly (week-ending date)",
        rows=selected,
        row_count=len(selected),
        coverage=dict(first_week=first, last_week=last),
        release_date=source_feed["release_date"],
        snapshot_age_days=_age_days(
            sidecar["retrieved_at_utc"], today or date.today()
        ),
        notes=notes,
        source=dict(
            publisher=PUBLISHER,
            address=source_feed["url"],
            bulk_series_id=info["bulk_series_id"],
            category=source_feed["category"],
            manifest=MANIFEST_URL,
            release_date=source_feed["release_date"],
            retrieval_date=sidecar["retrieved_at_utc"][:10],
            source_sha256=source_feed["sha256"],
            snapshot=(SNAPSHOT_DIR / source_feed["csv"]).as_posix(),
            snapshot_sha256=source_feed["csv_sha256"],
            licence=LICENCE,
            licence_url=LICENCE_URL,
        ),
    )
