"""Count caller-normalized completions by the dimensions in issue #1704."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from math import isfinite
from pathlib import Path

from ..annual_duration_summary import duration_metric
from ..annual_well_charts import refresh_inputs
from ..public_charts import chart, publish

from .activity import UNKNOWN, Parameters, depth_band


def _completion_year(value: object) -> int:
    message = "completion_date must be a date or an ISO calendar date (YYYY-MM-DD)"
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
        except ValueError as error:
            raise ValueError(message) from error
        if parsed.isoformat() != value:
            raise ValueError(message)
    elif isinstance(value, date) and not isinstance(value, datetime):
        parsed = value
    else:
        raise ValueError(message)
    return parsed.year


def annual_completion_counts(
    rows: Iterable[Mapping[str, object]],
    *,
    grain: str,
    source: str,
    parameters: Parameters,
) -> dict[str, object]:
    """Return observed year/area/depth cells with unit ``completions``.

    Each row declares a unique, nonblank string ``completion_id`` without
    surrounding whitespace and a ``completion_date`` as a date object or an ISO
    calendar date. Datetimes, ambiguous strings and missing dates are rejected;
    years are never inferred.
    ``grain`` must be ``completion`` and ``source`` a nonblank provenance label.
    These declarations describe caller-established identities, not well counts
    or the potentially repeated completion listings consumed by ``analyse``.

    ``planning_area`` is a supplied label, never inferred from other fields.
    It is distinct from the borehole ``BOTM_AREA_CODE`` bottom-area ``area``
    used by ``analyse``; no conversion to a planning area is performed.
    Supplied labels equal to ``unknown`` after stripping whitespace and ignoring
    case are rejected because that label is reserved for missing areas.
    Missing or blank areas and missing/unusable ``water_depth_ft`` values retain
    the existing ``unknown`` label, including boolean depths. Numeric strings
    remain supported. Depth membership and labels use
    ``activity.depth_band`` with explicitly supplied ``Parameters``; boundaries
    are returned in feet. Extra row fields are ignored.

    Validation finishes before grouping. Cells are sorted by year, planning
    area and increasing depth, with unknown area last within each year and
    unknown depth last within each area; empty input has no cells. Inputs are
    not mutated.
    No durations, zero-filled strata or geographic mappings are produced.
    """
    if grain != "completion":
        raise ValueError("grain must be completion: unique completion identities")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be a nonblank provenance label")
    if not isinstance(parameters, Parameters):
        raise ValueError("parameters must declare depth bins using Parameters")

    seen: set[str] = set()
    validated: list[tuple[int, str, str]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("completion rows must be mappings")
        identifier = row.get("completion_id")
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValueError("completion_id must be a nonblank string")
        if identifier != identifier.strip():
            raise ValueError("completion_id must not contain surrounding whitespace")
        if identifier in seen:
            raise ValueError("duplicate completion_id")
        seen.add(identifier)
        validated.append(_cell(row, parameters))

    counts = Counter(validated)
    band_order = {
        depth_band(edge, parameters): index
        for index, edge in enumerate((0, *parameters.depth_edges))
    }
    band_order[UNKNOWN] = len(band_order)
    return {
        "grain": grain,
        "source": source,
        "unit": "completions",
        "depth_edges_ft": list(parameters.depth_edges),
        "counts": [
            {
                "year": year,
                "planning_area": area,
                "water_depth_band": band,
                "count": counts[(year, area, band)],
            }
            for year, area, band in sorted(
                counts,
                key=lambda cell: (
                    cell[0],
                    cell[1] == UNKNOWN,
                    cell[1],
                    band_order[cell[2]],
                ),
            )
        ],
    }


def _cell(row, parameters):
    year = _completion_year(row.get("completion_date"))
    area = row.get("planning_area")
    if area is not None and not isinstance(area, str):
        raise ValueError("planning_area must be a label or None")
    area = area.strip() if isinstance(area, str) else ""
    if area.casefold() == UNKNOWN:
        raise ValueError("planning_area label unknown is reserved for missing areas")
    depth = row.get("water_depth_ft")
    band = UNKNOWN if isinstance(depth, bool) else depth_band(depth, parameters)
    return year, area or UNKNOWN, band


def export_completion_charts(
    folder: Path,
    extra: Path,
    output: Path,
    *,
    min_cell_size: int,
    parameters=Parameters(),
) -> None:
    """Group actual completion events. Never apportion a bore's WAR union."""
    if type(min_cell_size) is not int or min_cell_size < 1:
        raise ValueError("min_cell_size must be a positive integer")
    _, _, attributes, events, receipt = refresh_inputs(folder, extra)
    rows = []
    for event in events:
        bore = attributes[event["api12"]]
        rows.append(
            {
                **event,
                "planning_area": bore["planning_area"],
                "water_depth_ft": bore["water_depth_ft"],
            }
        )
    source = receipt["sources"][-1]
    counts = annual_completion_counts(
        rows, grain="completion", source=source["url"], parameters=parameters
    )
    observations = defaultdict(list)
    for row in rows:
        raw = row.get("completion_days", "").strip()
        if raw:
            try:
                days = float(raw)
            except ValueError as exc:
                raise ValueError("Invalid completion_days") from exc
            if not isfinite(days) or days < 0:
                raise ValueError("Invalid completion_days")
            observations[_cell(row, parameters)].append(days)

    labels, totals, measured, durations = [], [], [], []
    for cell in counts["counts"]:
        key = (cell["year"], cell["planning_area"], cell["water_depth_band"])
        if "|" in cell["planning_area"]:
            raise ValueError("Ambiguous planning_area separator")
        labels.append(" | ".join(map(str, key)))
        totals.append(cell["count"])
        stats = duration_metric(observations[key])
        measured.append(stats["valid_count"])
        durations.append(stats)
    kind = receipt["source_kind"]
    axis = "completion year | planning area | water depth [ft]"
    bundles = [
        chart(
            source,
            kind,
            "completion_counts",
            "Completions by planning area and depth",
            "completions",
            axis,
            labels,
            {"all [count]": totals, "measured [count]": measured},
        ),
        chart(
            source,
            kind,
            "completion_days",
            "Measured completion duration quartiles",
            "day",
            axis,
            labels,
            {f"{q} [day]": [s[q] for s in durations] for q in ("q1", "median", "q3")},
        ),
        chart(
            source,
            kind,
            "completion_flags",
            f"Samples below {min_cell_size} completions",
            "flag",
            axis,
            labels,
            {
                "small cell [flag]": [int(n < min_cell_size) for n in totals],
                "small measured sample [flag]": [
                    int(n < min_cell_size) for n in measured
                ],
            },
        ),
    ]
    publish(
        output,
        bundles,
        {
            **receipt,
            "min_cell_size": min_cell_size,
            "events": len(events),
            "depth_edges_ft": counts["depth_edges_ft"],
            "measured": sum(measured),
            "basis": "Distinct completion IDs by event year. Linear quartiles on reported durations only.",
        },
    )
