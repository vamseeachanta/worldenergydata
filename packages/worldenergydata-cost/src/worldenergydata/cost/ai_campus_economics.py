"""
ABOUTME: Cited inputs for the NPV and IRR of a representative 1 GW AI campus.
ABOUTME: Loader and validator only; the cash-flow model is in digitalmodel.

Inputs, under ``data/modules/cost/curated/``:

* ``ai_campus_economics_inputs.csv``: one input per row. ``PROVENANCE`` is
  ``sourced`` (read off the cited page), ``derived`` (arithmetic on a cited
  figure, with the method in ``NOTE``) or ``judgement`` (no public source, with
  the reason in ``NOTE``). A list value is separated by ``;``.
* ``ai_campus_economics_sources.csv``: one row per source.

Run ``python -m worldenergydata.cost.ai_campus_economics`` to validate.
"""

from __future__ import annotations

import csv
from pathlib import Path

from worldenergydata.cost import megaprojects as mp

__all__ = ["load_inputs", "load_sources", "values"]

INPUTS_CSV = "ai_campus_economics_inputs.csv"
SOURCES_CSV = "ai_campus_economics_sources.csv"
INPUT_COLUMNS = ("KEY", "VALUE", "UNIT", "PROVENANCE", "SOURCE_ID", "NOTE")
SOURCE_COLUMNS = ("SOURCE_ID", "PUBLISHER", "TITLE", "PUBLISHED_DATE", "URL", "ACCESSED_DATE", "QUOTE")
PROVENANCE = {"sourced", "derived", "judgement"}


def _read(path: Path, columns: tuple[str, ...]) -> dict[str, dict[str, str]]:
    """Rows keyed by the first column."""
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != columns:
            raise ValueError(f"{path.name}: header does not match schema")
        out: dict[str, dict[str, str]] = {}
        for row in reader:
            key = row[columns[0]]
            if None in row or None in row.values():
                raise ValueError(f"{path.name}: incorrect field count at {key!r}")
            if not key or key in out:
                raise ValueError(f"{path.name}: blank or duplicate key {key!r}")
            out[key] = row
    return out


def load_sources(root: Path | None = None) -> dict[str, dict[str, str]]:
    """Sources by id; each needs a publisher, a title, an https URL and the date it was read."""
    out = _read(mp.curated_dir(root) / SOURCES_CSV, SOURCE_COLUMNS)
    for key, row in out.items():
        if not row["URL"].startswith("https://") or not row["PUBLISHER"] or not row["TITLE"]:
            raise ValueError(f"{key}: publisher, title and https URL required")
        mp._check_date(row["ACCESSED_DATE"])
    return out


def load_inputs(root: Path | None = None) -> dict[str, dict[str, str]]:
    """Inputs by key, each with a source or a stated judgement."""
    sources = load_sources(root)
    out = _read(mp.curated_dir(root) / INPUTS_CSV, INPUT_COLUMNS)
    for key, row in out.items():
        for part in row["VALUE"].split(";"):
            float(part)
        if row["PROVENANCE"] not in PROVENANCE or not row["UNIT"]:
            raise ValueError(f"{key}: unit and a known provenance required")
        if row["PROVENANCE"] == "judgement":
            if row["SOURCE_ID"]:
                raise ValueError(f"{key}: a judgement carries no source")
        elif row["SOURCE_ID"] not in sources:
            raise ValueError(f"{key}: unknown source {row['SOURCE_ID']!r}")
        if row["PROVENANCE"] != "sourced" and not row["NOTE"]:
            raise ValueError(f"{key}: the method or the reason must be in NOTE")
    unused = set(sources) - {row["SOURCE_ID"] for row in out.values()}
    if unused:
        raise ValueError(f"{SOURCES_CSV}: unused {sorted(unused)}")
    return out


def values(root: Path | None = None) -> dict[str, float | tuple[float, ...]]:
    """``{KEY: number or tuple}``."""
    out: dict[str, float | tuple[float, ...]] = {}
    for key, row in load_inputs(root).items():
        parts = tuple(float(v) for v in row["VALUE"].split(";"))
        out[key] = parts if len(parts) > 1 else parts[0]
    return out


if __name__ == "__main__":
    print(f"{len(load_inputs())} inputs, {len(load_sources())} sources: valid")
