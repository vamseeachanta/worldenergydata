"""Annual API10 event cohorts and durations from a passing drilling refresh."""

import csv
import hashlib
import io
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from .annual_duration_summary import annual_duration_summary
from .completion_intervention.activity import Parameters, depth_band
from .public_charts import chart, publish, read_tables
from .war_rig_days import BASIS_DRL_COM

YEAR_FLOOR = 2004  # Reporting coverage caveat in #1686, not a completeness claim.


def _index(rows, column, expected):
    result = {r[column]: r for r in rows}
    if len(result) != len(rows) or result.keys() != expected:
        raise ValueError(f"Missing, duplicate or unexpected {column}")
    return result


def _product(folder, name, qa, kind, column, expected):
    meta = json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
    data = (folder / f"{name}.csv").read_bytes()
    if (
        qa.get("product_sha256", {}).get(name) != hashlib.sha256(data).hexdigest()
        or meta["synthetic"] != (kind == "synthetic")
        or meta["basis"] != BASIS_DRL_COM.describe()
        or any(
            meta[key] != qa[key]
            for key in ("population_sha256", "sources", "per_bore", "coverage")
        )
    ):
        raise ValueError(f"{name} does not match the drilling receipt")
    stream = io.StringIO(data.decode("utf-8"), newline="")
    return _index(list(csv.DictReader(stream, strict=True)), column, expected)


def refresh_inputs(folder: Path, extra: Path):
    """Match the selected bores to public well attributes and completion events."""
    qa = json.loads((folder / "qa.json").read_text(encoding="utf-8"))
    if qa["status"] != "pass" or qa["failures"] or qa["basis"] != "DRL+COM":
        raise ValueError("A passing DRL+COM refresh is required")
    kind, tables = read_tables(extra, "boreholes.csv", "completions.csv")
    bores = set(qa["per_bore"])
    calendar = _product(folder, "calendar", qa, kind, "api12 [identifier]", bores)
    [archive] = qa["sources"]
    retrieved = date.fromisoformat(archive["downloaded_at"][:10])
    for row in calendar.values():
        if row["status [category]"] == "evaluated":
            start = date.fromisoformat(row["spud_date [date]"])
            if start + timedelta(days=int(row["calendar_days [day]"])) > retrieved:
                raise ValueError("Well milestone after retrieval")
    bore_source, rows = tables["boreholes.csv"]
    attributes = _index(rows, "api12", bores)
    completion_source, events = tables["completions.csv"]
    seen = set()
    for event in events:
        key = event["completion_id"]
        if (
            not key.strip()
            or key != key.strip()
            or key in seen
            or event["api12"] not in bores
        ):
            raise ValueError("Invalid completion identity or unselected bore")
        seen.add(key)
    receipt = {
        "source_kind": kind,
        "population_sha256": qa["population_sha256"],
        "sources": [*qa["sources"], bore_source, completion_source],
        "coverage": qa["coverage"],
    }
    return qa, calendar, attributes, events, receipt


def _cohorts(calendar, attributes, events, unions, parameters):
    siblings = defaultdict(list)
    for api in calendar:
        siblings[api[:10]].append(api)
    completed = defaultdict(list)
    for event in events:
        completed[event["api12"][:10]].append(
            date.fromisoformat(event["completion_date"])
        )
    for well, bores in sorted(siblings.items()):
        bands = {
            depth_band(attributes[api]["water_depth_ft"], parameters) for api in bores
        }
        band = bands.pop() if len(bands) == 1 else "unknown"
        spans = []
        for api in bores:
            row = calendar[api]
            if row["status [category]"] == "evaluated":
                start = date.fromisoformat(row["spud_date [date]"])
                days = int(row["calendar_days [day]"])
                if days < 0:
                    raise ValueError("Negative calendar days")
                spans.append((start, start + timedelta(days=days)))
        if len(spans) == len(bores):
            start = min(s for s, _ in spans)
            elapsed = (max(e for _, e in spans) - start).days
            yield well, band, start.year, "spud", elapsed, unions[well][
                "drilling_days_union [day]"
            ]
        if completed[well]:
            yield well, band, min(completed[well]).year, "completion", None, unions[
                well
            ]["completion_days_union [day]"]


def export_well_charts(
    folder: Path,
    extra: Path,
    output: Path,
    *,
    min_cell_size: int,
    parameters=Parameters(),
):
    """One observation per well per event, retaining the API10 WAR union."""
    qa, calendar, attributes, events, receipt = refresh_inputs(folder, extra)
    wells = {api[:10] for api in calendar}
    unions = _product(
        folder, "rig_day_basis", qa, receipt["source_kind"], "api10 [identifier]", wells
    )
    rows = []
    excluded = {"spud": len(wells), "completion": len(wells)}
    for well, band, year, event, elapsed, rig in _cohorts(
        calendar, attributes, events, unions, parameters
    ):
        if year >= YEAR_FLOOR:
            rows.append(
                dict(
                    well_id=well,
                    water_depth_band=band,
                    year=year,
                    basis=event,
                    calendar_days=elapsed,
                    rig_days=float(rig) if rig else None,
                )
            )
            excluded[event] -= 1
    summary = annual_duration_summary(
        rows,
        min_cell_size,
        year_floor=YEAR_FLOOR,
        year_floor_caveat="Events before 2004 excluded. Later coverage can be partial.",
        quantization_caveat="Inclusive WAR unions reflect weekly reporting. PND excluded.",
    )
    cells = summary["cells"]
    keys = sorted({(c["year"], c["water_depth_band"]) for c in cells})
    if not keys:
        raise ValueError("No dated events at or above the reporting floor")
    counts, days, flags = {}, {}, {}
    for event, phase in (("spud", "DRL"), ("completion", "COM")):
        group = {
            (c["year"], c["water_depth_band"]): c for c in cells if c["basis"] == event
        }
        counts[f"{event} [wells]"] = [
            group[k]["well_count"] if k in group else None for k in keys
        ]
        flags[f"{event} small [flag]"] = [
            int(group[k]["small_cell"]) if k in group else None for k in keys
        ]
        for metric, label in (("calendar_days", "calendar"), ("rig_days", phase)):
            if event == "completion" and metric == "calendar_days":
                continue
            flags[f"{label} small sample [flag]"] = [
                (
                    int(group[k][metric]["valid_count"] < min_cell_size)
                    if k in group
                    else None
                )
                for k in keys
            ]
            for q in ("q1", "median", "q3"):
                days[f"{event} {label} {q} [day]"] = [
                    group[k][metric][q] if k in group else None for k in keys
                ]
    [archive] = qa["sources"]
    labels = [f"{year} | {band}" for year, band in keys]
    axis = "event year | water depth [ft]"
    kind = receipt["source_kind"]
    bundles = [
        chart(
            archive,
            kind,
            "well_counts",
            "Wells by first observed event",
            "wells",
            axis,
            labels,
            counts,
        ),
        chart(
            archive,
            kind,
            "well_flags",
            f"Samples below {min_cell_size} wells",
            "flag",
            axis,
            labels,
            flags,
        ),
        chart(
            archive,
            kind,
            "well_days",
            "Elapsed drilling days and weekly WAR unions by well",
            "day",
            axis,
            labels,
            days,
        ),
    ]
    publish(
        output,
        bundles,
        {
            **receipt,
            **summary["metadata"],
            "cells": cells,
            "excluded_missing_or_before_floor": excluded,
            "depth_edges_ft": parameters.depth_edges,
            "basis": "API10 earliest selected spud to latest TD, DRL union by spud year, COM union by first recorded completion year.",
        },
    )
