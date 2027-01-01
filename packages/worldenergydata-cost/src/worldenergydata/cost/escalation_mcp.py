"""MCP-ready ``cost_escalation_factor`` tool over the public BLS PPI path only.

Restates a USD amount from one money year to another with
``CostEscalator.factor(..., public_only=True)``: the assumed 50:50 blend of the
BLS oil and gas field machinery PPI (PCU333132333132) and drilling PPI
(PCU213111213111), as held in
``data/modules/cost/curated/cost_component_timeseries.csv``.

Only those two public series are loaded; UCCI and every other component are
dropped before the calculator is built, so no UCCI value can reach a result or
a bundled snapshot. Years outside the held PPI coverage are refused with the
covered range; nothing is clipped or extrapolated. JSON in, JSON out, no
network access. Method notes: ``docs/modules/cost/ESCALATION.md``.

Reciprocity. ``CostEscalator.factor(a, b)`` averages two endpoint growth
ratios, so ``factor(a, b) * factor(b, a)`` exceeds 1 whenever the two PPIs
grow at different rates (arithmetic versus harmonic mean). The tool therefore
anchors both money years on the module reference year ``R`` (2026):
``factor = F(base, R) / F(target, R)``, where ``F`` is the unchanged
``CostEscalator.factor(..., public_only=True)``. This equals the module factor
whenever ``target_year == R``, is exactly 1 for equal years and is reciprocal.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
from numbers import Integral, Real
from pathlib import Path
from typing import Mapping

import numpy as np

from worldenergydata.cost.escalation import (
    METHOD,
    TARGET_YEAR,
    CostEscalator,
)
from worldenergydata.cost.timeseries.dataset import read_timeseries_csv

TOOL_NAME = "cost_escalation_factor"
TOOL_VERSION = "1.0.0"
FUNCTION = "worldenergydata.cost.escalation.CostEscalator.factor"
REFERENCE_YEAR = TARGET_YEAR
LICENCE = "US Government work, public domain"
PUBLISHER = "U.S. Bureau of Labor Statistics via FRED"
PUBLIC_COMPONENTS = ("index_ppi_machinery", "index_ppi_drilling")
AMOUNT_MAX_USD = 1e12
DATASET = Path("data/modules/cost/curated/cost_component_timeseries.csv")
# Held coverage of both public PPI components; a test keeps it equal to the data.
HELD_COVERAGE = (1998, 2026)
_MISSING_DATE = "not recorded in held data"
_PARTIAL = "PARTIAL YEAR"
_FIELDS = ("amount_usd", "base_year", "target_year")

_YEAR_NOTE = (
    "Integer calendar year (money year, yr). Must lie within the held coverage "
    f"of both BLS PPI series, {HELD_COVERAGE[0]}-{HELD_COVERAGE[1]} in the "
    "current snapshot; years outside coverage are refused, never extrapolated."
)

MCP_INPUT_SCHEMA: dict = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": TOOL_NAME,
    "description": (
        "Restate a USD amount from base_year money to target_year money with "
        "the public BLS oil and gas PPI blend (dimensionless factor)."
    ),
    "type": "object",
    "properties": {
        "amount_usd": {
            "type": "number",
            "minimum": 0,
            "maximum": AMOUNT_MAX_USD,
            "description": (
                "Amount to restate, in nominal US dollars (USD) of base_year; "
                "0 to 1e12 USD inclusive."
            ),
        },
        "base_year": {
            "type": "integer",
            "minimum": HELD_COVERAGE[0],
            "maximum": HELD_COVERAGE[1],
            "description": "Money year of amount_usd (yr). " + _YEAR_NOTE,
        },
        "target_year": {
            "type": "integer",
            "minimum": HELD_COVERAGE[0],
            "maximum": HELD_COVERAGE[1],
            "description": "Money year to restate into (yr). " + _YEAR_NOTE,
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
    # packages/worldenergydata-cost/src/worldenergydata/cost/<this file>
    return Path(__file__).resolve().parents[5]


def public_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Header and the raw held rows of the two public BLS PPI components only."""
    with Path(path).open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = [row for row in reader if row["COMPONENT"] in PUBLIC_COMPONENTS]
        return list(reader.fieldnames or []), rows


def public_rows_csv(path: Path) -> str:
    """Canonical UTF-8/LF CSV text of the public PPI rows, all held columns kept.

    Its SHA-256 identifies the data behind a result, so the full curated CSV
    and a bundled snapshot of it yield identical tool output.
    """
    header, rows = public_rows(path)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=header, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def public_rows_sha256(path: Path) -> str:
    return hashlib.sha256(public_rows_csv(path).encode("utf-8")).hexdigest()


def _series_id(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def series_sources(rows: list[dict[str, str]]) -> list[dict]:
    """Per-component source identity taken verbatim from the held rows."""
    out = []
    for component in PUBLIC_COMPONENTS:
        held = [row for row in rows if row["COMPONENT"] == component]
        urls = sorted({row["SOURCE_URL"] for row in held})
        titles = sorted({row["SOURCE_TITLE"] for row in held})
        units = sorted({row["UNIT"] for row in held})
        if len(urls) != 1 or len(titles) != 1 or len(units) != 1:
            raise ValueError(f"{component}: expected one held source, title and unit")
        dates = sorted({row["ACCESSED_DATE"].strip() for row in held})
        out.append(
            dict(
                component=component,
                series_id=_series_id(urls[0]),
                title=titles[0],
                url=urls[0],
                unit=units[0],
                publisher=PUBLISHER,
                retrieval_dates=[date or _MISSING_DATE for date in dates],
            )
        )
    return out


def coverage(rows: list[dict[str, str]]) -> tuple[int, int]:
    """First and last year held by *both* public PPI components."""
    spans = []
    for component in PUBLIC_COMPONENTS:
        years = [int(row["YEAR"]) for row in rows if row["COMPONENT"] == component]
        if not years:
            raise ValueError(f"{component}: no held rows")
        spans.append((min(years), max(years)))
    return max(span[0] for span in spans), min(span[1] for span in spans)


def _check_payload(payload: object, first: int, last: int) -> tuple[float, int, int]:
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
    # NumPy scalars are Real/Integral; bool and timedelta64 stay refused.
    amount = payload["amount_usd"]
    if isinstance(amount, (bool, np.timedelta64)) or not isinstance(amount, Real):
        raise McpInputError("amount_usd", "must be a number in USD")
    try:  # a huge int or Fraction overflows float conversion: refuse it
        finite = math.isfinite(amount)
    except OverflowError:
        finite = False
    if not finite or not 0 <= amount <= AMOUNT_MAX_USD:
        raise McpInputError(
            "amount_usd", f"must be finite and within 0 to 1e12 USD, got {amount!r}"
        )
    years = []
    for field in ("base_year", "target_year"):
        year = payload[field]
        if isinstance(year, (bool, np.timedelta64)) or not isinstance(year, Integral):
            raise McpInputError(field, "must be an integer calendar year")
        year = int(year)
        if not first <= year <= last:
            raise McpInputError(
                field,
                f"{year} is outside the held BLS PPI coverage {first}-{last}; "
                "refused, not extrapolated",
            )
        years.append(year)
    return float(amount), years[0], years[1]


def mcp_tool(payload: dict, *, data_path: Path | None = None) -> dict:
    """Run ``cost_escalation_factor``; refuse invalid input with ``McpInputError``.

    ``amount_usd`` is any finite real and the years are integers, Python or
    NumPy scalars alike; booleans, ``timedelta64``, complex values, masked
    entries and text are refused. The result echoes plain ``float``/``int``.

    ``data_path`` defaults to the held curated CSV; a bundled snapshot written
    by ``scripts/mcp/build_cost_escalation_snapshot.py`` gives the same result.
    """
    path = Path(data_path) if data_path is not None else _repo_root() / DATASET
    _, rows = public_rows(path)
    first, last = coverage(rows)
    amount, base, target = _check_payload(payload, first, last)
    if not first <= REFERENCE_YEAR <= last:
        raise ValueError(
            f"reference year {REFERENCE_YEAR} outside coverage {first}-{last}"
        )
    observations = [
        row
        for row in read_timeseries_csv(path)
        if row.component.value in PUBLIC_COMPONENTS
    ]
    escalator = CostEscalator(observations)
    legs = [
        escalator.factor(year, REFERENCE_YEAR, public_only=True)
        for year in (base, target)
    ]
    expected = "(0.5*index_ppi_machinery[{0}:{1}]+0.5*index_ppi_drilling[{0}:{1}])"
    for year, leg in zip((base, target), legs):
        if leg.index_used != expected.format(year, REFERENCE_YEAR):
            raise ValueError(f"unexpected index path {leg.index_used}")
    factor = 1.0 if base == target else legs[0].factor / legs[1].factor
    restated = amount * factor
    if not math.isfinite(factor) or factor <= 0 or not math.isfinite(restated):
        raise ValueError("escalation factor must be finite and positive")

    points: dict[tuple[str, int], dict] = {}
    for leg in legs:
        for step in leg.trace:
            key = (step["component"], step["year"])
            points[key] = dict(
                component=step["component"],
                year=step["year"],
                value=step["value"],
                method=step["method"],
                anchor_years=[anchor["year"] for anchor in step["anchors"]],
            )
    ordered = [points[key] for key in sorted(points)]
    held = {(row["COMPONENT"], int(row["YEAR"])): row for row in rows}
    provisional = sorted(
        {
            year
            for point in ordered
            for year in point["anchor_years"]
            if _PARTIAL in held[(point["component"], year)]["NOTES"]
        }
    )
    notes = [
        "Assumed 50:50 endpoint-ratio blend of the two BLS PPIs; weights are a "
        "method assumption, not measured cost shares.",
        f"Both money years are anchored on reference year {REFERENCE_YEAR}: "
        f"factor = F(base_year,{REFERENCE_YEAR}) / F(target_year,{REFERENCE_YEAR}).",
        "US producer prices; no FX conversion and no project-specific escalation.",
    ]
    if provisional:
        notes.append(
            f"Provisional partial-year index means used for {provisional}; "
            "re-pull on next refresh."
        )
    return dict(
        tool=TOOL_NAME,
        tool_version=TOOL_VERSION,
        function=FUNCTION,
        escalation_method=METHOD,
        public_only=True,
        input=dict(amount_usd=amount, base_year=base, target_year=target),
        factor=factor,
        factor_unit="dimensionless",
        amount_usd=restated,
        amount_unit=f"USD of {target}",
        reference_year=REFERENCE_YEAR,
        index_path=(
            f"{legs[0].index_used} / {legs[1].index_used}"
            if base != target
            else "identity (base_year == target_year)"
        ),
        index_series=[
            dict(
                component=item["component"],
                series_id=item["series_id"],
                unit=item["unit"],
            )
            for item in series_sources(rows)
        ],
        index_points=ordered,
        years_used=sorted(
            {year for point in ordered for year in point["anchor_years"]}
        ),
        coverage=dict(first_year=first, last_year=last),
        extrapolated=any(point["method"] == "extrapolated" for point in ordered),
        interpolated=any(point["method"] == "interpolated" for point in ordered),
        provisional_years=provisional,
        notes=notes,
        source=dict(
            publisher=PUBLISHER,
            series=series_sources(rows),
            dataset=DATASET.as_posix(),
            dataset_rows="public BLS PPI rows only: " + ", ".join(PUBLIC_COMPONENTS),
            public_rows_sha256=public_rows_sha256(path),
            licence=LICENCE,
        ),
    )
