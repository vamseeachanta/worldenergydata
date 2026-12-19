"""One EIA weekly series between two dates: lookup and MCP tool ``eia_weekly_series``.

The tool reads a bundled snapshot of EIA's open bulk files (no API key, no
network at call time). ``scripts/eia/build_weekly_snapshot.py`` writes it with
:func:`worldenergydata.eia.bulk.weekly_feed_records`. Issue 2384.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

TOOL = "eia_weekly_series"
VERSION = "1.0.0"
SIDECAR = "_metadata.json"
DATE_COLUMN = "week_ending"
MAX_WEEKS = 530  # just over ten years
WEEK = timedelta(days=7)

_STOCK = "Thousand Barrels"
_RATE = "Thousand Barrels per Day"
_BCF = "Billion Cubic Feet"

# feed -> series id -> (EIA series name, EIA unit), as printed in the bulk files
# of 16 and 17 December 2026. The snapshot builder stops if EIA changes either.
SERIES: Dict[str, Dict[str, Tuple[str, str]]] = {
    "petroleum_weekly": {
        "WCESTUS1": ("U.S. Ending Stocks excluding SPR of Crude Oil, Weekly", _STOCK),
        "WCSSTUS1": ("U.S. Ending Stocks of Crude Oil in SPR, Weekly", _STOCK),
        "W_EPC0_SAX_YCUOK_MBBL": (
            "Cushing, OK Ending Stocks excluding SPR of Crude Oil, Weekly",
            _STOCK,
        ),
        "WCESTP31": (
            "Gulf Coast (PADD 3) Ending Stocks excluding SPR of Crude Oil, Weekly",
            _STOCK,
        ),
        "WGTSTUS1": ("U.S. Ending Stocks of Total Gasoline, Weekly", _STOCK),
        "WDISTUS1": ("U.S. Ending Stocks of Distillate Fuel Oil, Weekly", _STOCK),
        "WKJSTUS1": ("U.S. Ending Stocks of Kerosene-Type Jet Fuel, Weekly", _STOCK),
        "WRESTUS1": ("U.S. Ending Stocks of Residual Fuel Oil, Weekly", _STOCK),
        "WPRSTUS1": (
            "U.S. Propane and Propylene Ending Stocks Excluding Propylene at "
            "Terminal, Weekly",
            _STOCK,
        ),
        "WTTSTUS1": (
            "U.S. Ending Stocks of Crude Oil and Petroleum Products, Weekly",
            _STOCK,
        ),
        "WCRFPUS2": ("U.S. Field Production of Crude Oil, Weekly", _RATE),
        "WCRRIUS2": ("U.S. Refiner Net Input of Crude Oil, Weekly", _RATE),
        "WGIRIUS2": ("U.S. Gross Inputs into Refineries, Weekly", _RATE),
        "WPULEUS3": (
            "U.S. Percent Utilization of Refinery Operable Capacity, Weekly",
            "Percent",
        ),
        "WGFRPUS2": (
            "U.S. Refiner and Blender Adjusted Net Production of Finished Motor "
            "Gasoline, Weekly",
            _RATE,
        ),
        "WDIRPUS2": (
            "U.S. Refiner and Blender Net Production of Distillate Fuel Oil, Weekly",
            _RATE,
        ),
        "WCRIMUS2": ("U.S. Imports of Crude Oil, Weekly", _RATE),
        "WCREXUS2": ("U.S. Exports of Crude Oil, Weekly", _RATE),
        "WTTNTUS2": (
            "U.S. Net Imports of Crude Oil and Petroleum Products, Weekly",
            _RATE,
        ),
        "WRPUPUS2": ("U.S. Product Supplied of Petroleum Products, Weekly", _RATE),
        "WGFUPUS2": (
            "U.S. Product Supplied of Finished Motor Gasoline, Weekly",
            _RATE,
        ),
        "WDIUPUS2": ("U.S. Product Supplied of Distillate Fuel Oil, Weekly", _RATE),
        "WKJUPUS2": (
            "U.S. Product Supplied of Kerosene-Type Jet Fuel, Weekly",
            _RATE,
        ),
    },
    "gas_storage_weekly": {
        f"NW2_EPG0_{code}_BCF": (
            f"Weekly {region} Natural Gas Working Underground Storage, Weekly",
            _BCF,
        )
        for code, region in (
            ("SWO_R48", "Lower 48 States"),
            ("SWO_R31", "East Region"),
            ("SWO_R32", "Midwest Region"),
            ("SWO_R33", "South Central Region"),
            ("SSO_R33", "Salt Region"),
            ("SNO_R33", "Nonsalt Region"),
            ("SWO_R34", "Mountain Region"),
            ("SWO_R35", "Pacific Region"),
        )
    },
}

_DATE_PATTERN = "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
INPUT_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": False,
    "required": ["feed", "series", "start_date", "end_date"],
    "properties": {
        "feed": {
            "type": "string",
            "enum": list(SERIES),
            "description": (
                "EIA weekly feed, no units: petroleum_weekly (stocks, refinery runs, "
                "supply) or gas_storage_weekly (working gas in underground storage)."
            ),
        },
        "series": {
            "type": "string",
            "enum": [s for feed in SERIES.values() for s in feed],
            "description": "EIA series id; the result is in the unit in brackets. "
            + "; ".join(
                f"{key}: {name.removesuffix(', Weekly')} [{unit}]"
                for feed in SERIES.values()
                for key, (name, unit) in feed.items()
            )
            + ".",
        },
        "start_date": {
            "type": "string",
            "pattern": _DATE_PATTERN,
            "description": "First day of the range, ISO date (YYYY-MM-DD), inclusive.",
        },
        "end_date": {
            "type": "string",
            "pattern": _DATE_PATTERN,
            "description": (
                "Last day of the range, ISO date (YYYY-MM-DD), inclusive. At most "
                f"{MAX_WEEKS} weeks after start_date."
            ),
        },
    },
}


class RequestRefused(ValueError):
    """A request that cannot be answered; ``field`` names the input at fault."""

    def __init__(self, field: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.field, self.extra = field, extra


@dataclass(frozen=True)
class Snapshot:
    """Bundled weekly values: feed -> series id -> week ending -> value."""

    values: Mapping[str, Mapping[str, Mapping[date, float]]]
    sidecar: Mapping[str, Any]


def _clean(name: Any) -> str:
    return " ".join(str(name).split())


def snapshot_table(records: List[Dict[str, Any]], feed: str) -> bytes:
    """CSV bytes of one feed: a row per week, a column per listed series.

    ``records`` come from :func:`worldenergydata.eia.bulk.weekly_feed_records`.
    Stops if a listed series is missing, renamed, in another unit, ended before
    the feed's last week, or dated off the weekly cycle. Values are unchanged; a
    blank cell means that EIA lists no value for that week.
    """
    table: Dict[str, Dict[str, float]] = {}
    for series_id, (name, unit) in SERIES[feed].items():
        rows = [r for r in records if r["series"] == series_id]
        if not rows:
            raise ValueError(f"{feed}: series {series_id} is not in the EIA file")
        found = {(_clean(r["series-description"]), r["units"]) for r in rows}
        if found != {(name, unit)}:
            raise ValueError(f"{feed}: {series_id} is now {sorted(found)}")
        values = {r["period"]: r["value"] for r in rows if r["value"] is not None}
        if len({r["period"] for r in rows}) != len(rows):
            raise ValueError(f"{feed}: {series_id} repeats a week")
        table[series_id] = values
    weeks = sorted({w for values in table.values() for w in values})
    off_cycle = [
        w
        for w in weeks
        if (date.fromisoformat(w) - date.fromisoformat(weeks[-1])) % WEEK
    ]
    if off_cycle:
        raise ValueError(f"{feed}: weeks off the weekly cycle: {off_cycle[:5]}")
    ended = [s for s, values in table.items() if max(values, default="") != weeks[-1]]
    if ended:
        raise ValueError(f"{feed}: no value for {weeks[-1]} in {ended}")
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow([DATE_COLUMN, *table])
    for week in weeks:
        cells = (values.get(week) for values in table.values())
        writer.writerow([week, *("" if c is None else _number(c) for c in cells)])
    return stream.getvalue().encode("utf-8")


def _number(value: float) -> float | int:
    return int(value) if float(value).is_integer() else float(value)


def load_snapshot(directory: Path) -> Snapshot:
    """Read the snapshot; refuse it if a digest, row count or column differs."""
    root = Path(directory)
    sidecar = json.loads((root / SIDECAR).read_text(encoding="utf-8"))
    values: Dict[str, Dict[str, Dict[date, float]]] = {}
    for feed, listed in SERIES.items():
        entry = sidecar["feeds"][feed]
        raw = (root / entry["csv"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry["csv_sha256"]:
            raise ValueError(f"{entry['csv']} digest differs from {SIDECAR}")
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
        if len(rows) != entry["rows"] or list(rows[0]) != [DATE_COLUMN, *listed]:
            raise ValueError(f"{entry['csv']} rows or columns differ from {SIDECAR}")
        values[feed] = {
            series_id: {
                date.fromisoformat(row[DATE_COLUMN]): float(row[series_id])
                for row in rows
                if row[series_id] != ""
            }
            for series_id in listed
        }
    return Snapshot(values, sidecar)


def weekly_series(
    snapshot: Snapshot, feed: str, series: str, start: date, end: date
) -> Dict[str, Any]:
    """Rows of one series with the week ending in ``start`` to ``end``, oldest first.

    Raises :class:`RequestRefused` for an unknown feed or series, or a range that
    is reversed, too long, holds no week, or leaves the weeks held.
    """
    if feed not in SERIES:
        raise RequestRefused("feed", f"feed must be one of: {', '.join(SERIES)}")
    if series not in SERIES[feed]:
        raise RequestRefused(
            "series",
            f"series {series!r} is not held for {feed}",
            available=list(SERIES[feed]),
        )
    held = snapshot.values[feed][series]
    first, last = min(held), max(held)
    covered = {
        "first_week_ending": first.isoformat(),
        "last_week_ending": last.isoformat(),
    }
    if end < start:
        raise RequestRefused("end_date", "end_date is before start_date")
    for field, day in (("start_date", start), ("end_date", end)):
        if not first <= day <= last:
            raise RequestRefused(
                field,
                f"{field} {day} is outside the weeks held for {series}: {first} to {last}",
                covered=covered,
            )
    if (end - start) > MAX_WEEKS * WEEK:
        raise RequestRefused("end_date", f"range is longer than {MAX_WEEKS} weeks")
    # Week-ending days step back from the last one in whole weeks.
    day = last - ((last - start) // WEEK) * WEEK
    rows, gaps = [], []
    while day <= end:
        if day in held:
            rows.append({DATE_COLUMN: day.isoformat(), "value": _number(held[day])})
        else:
            gaps.append(day.isoformat())
        day += WEEK
    if not rows:
        raise RequestRefused(
            "end_date", "the range holds no published week", covered=covered
        )
    name, unit = SERIES[feed][series]
    return {
        "name": name,
        "unit": unit,
        "covered": covered,
        "row_count": len(rows),
        "rows": rows,
        "weeks_without_value": gaps,
    }


def _refusal(field: str, message: str, **extra: Any) -> Dict[str, Any]:
    return {
        "tool": TOOL,
        "version": VERSION,
        "error": {"field": field, "message": message, **extra},
    }


def _iso_day(field: str, value: str) -> date:
    import re

    if not re.fullmatch(_DATE_PATTERN, value):
        raise RequestRefused(field, f"{field} must be an ISO date (YYYY-MM-DD)")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise RequestRefused(
            field, f"{field} {value!r} is not a calendar date"
        ) from None


def mcp_tool(
    payload: Dict[str, Any], *, snapshot: Snapshot, today: Optional[date] = None
) -> Dict[str, Any]:
    """JSON in, JSON out wrapper for :func:`weekly_series`; nothing is fetched.

    Bad input is refused with the field name, never clipped. ``today`` (default:
    the system date) sets the stated age of the snapshot.
    """
    if not isinstance(payload, dict):
        return _refusal("payload", "payload must be a JSON object")
    accepted = INPUT_SCHEMA["properties"]
    for name in sorted(map(str, payload)):
        if name not in accepted:
            return _refusal(
                name, f"unknown field {name!r}; accepted: {', '.join(accepted)}"
            )
    for name in INPUT_SCHEMA["required"]:
        if name not in payload:
            return _refusal(name, f"{name} is required")
        if not isinstance(payload[name], str):
            return _refusal(name, f"{name} must be a string")
    try:
        result = weekly_series(
            snapshot,
            payload["feed"],
            payload["series"],
            _iso_day("start_date", payload["start_date"]),
            _iso_day("end_date", payload["end_date"]),
        )
    except RequestRefused as refused:
        return _refusal(refused.field, str(refused), **refused.extra)
    entry = snapshot.sidecar["feeds"][payload["feed"]]
    retrieved = entry["retrieved_at_utc"]
    age = ((today or date.today()) - date.fromisoformat(retrieved[:10])).days
    return {
        "tool": TOOL,
        "version": VERSION,
        "query": dict(payload),
        **result,
        "snapshot_age_days": age,
        "notes": [
            "Values are as EIA published them on the release date; EIA may revise "
            "earlier weeks later.",
            f"The snapshot was retrieved {age} days before this call. EIA publishes "
            "new weekly values after that date.",
        ],
        "source": {
            "publisher": snapshot.sidecar["source_authority"],
            "address": entry["source_url"],
            "release_date": entry["released_at"],
            "retrieved_utc": retrieved,
            "file_sha256": entry["source_sha256"],
            "licence": snapshot.sidecar["licence"],
            "licence_url": snapshot.sidecar["licence_url"],
        },
    }
