"""
ABOUTME: LNG exports after the terminal: volumes, destinations, prices, shipping and fees from cited public tables.
ABOUTME: Feeds the digitalmodel export economics and the LNG terminals article; no figure is invented here.

Inputs, under ``data/modules/cost/curated/``:

* ``lng_trade_observations.csv``: one cited figure per row, keyed by
  ``SERIES``, ``SCOPE`` and ``PERIOD``. ``PROVENANCE`` is ``sourced`` (read off
  the cited page) or ``derived`` (arithmetic on a cited table, with the method
  in ``NOTE``). Every row names a ``SOURCE_ID``.
* ``lng_trade_sources.csv``: one row per source with publisher, title, date,
  URL, date read and a short quote.
* ``megaprojects_lng_export_terminals.csv``: read for build times (months from
  FID to first LNG), via :mod:`worldenergydata.cost.megaprojects`.

Output: ``export`` writes ``lng_trade.json`` for the article.

Run ``python -m worldenergydata.cost.lng_trade OUTPUT_DIR``.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from worldenergydata.cost import megaprojects as mp

__all__ = [
    "OBSERVATION_COLUMNS",
    "SOURCE_COLUMNS",
    "build_times",
    "export",
    "load_observations",
    "load_sources",
    "series",
    "summary",
    "us_exports_bcfd",
]

OBSERVATIONS_CSV = "lng_trade_observations.csv"
SOURCES_CSV = "lng_trade_sources.csv"
OBSERVATION_COLUMNS = ("SERIES", "SCOPE", "PERIOD", "VALUE", "UNIT", "PROVENANCE", "SOURCE_ID", "NOTE")
SOURCE_COLUMNS = ("SOURCE_ID", "PUBLISHER", "TITLE", "PUBLISHED_DATE", "URL", "ACCESSED_DATE", "QUOTE")
PROVENANCE = {"sourced", "derived"}


def _read(path: Path, columns: tuple[str, ...]) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != columns:
            raise ValueError(f"{path.name}: header does not match schema")
        rows = list(reader)
    for row in rows:
        if None in row or None in row.values():
            raise ValueError(f"{path.name}: incorrect field count")
        for value in row.values():
            if any(ch in value for ch in mp.FORBIDDEN_TEXT):
                raise ValueError(f"{path.name}: en or em dash in {value!r}")
    return rows


def load_sources(root: Path | None = None) -> dict[str, dict[str, str]]:
    """Sources keyed by id; each needs a URL, a publisher and the date it was read."""
    out: dict[str, dict[str, str]] = {}
    for row in _read(mp.curated_dir(root) / SOURCES_CSV, SOURCE_COLUMNS):
        key = row["SOURCE_ID"]
        if key in out:
            raise ValueError(f"{SOURCES_CSV}: duplicate {key}")
        if not row["URL"].startswith("https://"):
            raise ValueError(f"{key}: https source URL required")
        if not row["PUBLISHER"].strip() or not row["TITLE"].strip():
            raise ValueError(f"{key}: publisher and title required")
        mp._check_date(row["ACCESSED_DATE"])
        out[key] = row
    return out


def load_observations(root: Path | None = None) -> list[dict[str, str]]:
    """Observations, validated: a number, a unit, a known provenance and a known source."""
    sources = load_sources(root)
    rows = _read(mp.curated_dir(root) / OBSERVATIONS_CSV, OBSERVATION_COLUMNS)
    seen = set()
    for row in rows:
        key = (row["SERIES"], row["SCOPE"], row["PERIOD"], row["SOURCE_ID"])
        if key in seen:
            raise ValueError(f"{OBSERVATIONS_CSV}: duplicate {key}")
        seen.add(key)
        float(row["VALUE"])
        if not row["UNIT"].strip():
            raise ValueError(f"{key}: unit required")
        if row["PROVENANCE"] not in PROVENANCE:
            raise ValueError(f"{key}: provenance must be one of {sorted(PROVENANCE)}")
        if row["PROVENANCE"] == "derived" and not row["NOTE"].strip():
            raise ValueError(f"{key}: a derived row must state its method in NOTE")
        if row["SOURCE_ID"] not in sources:
            raise ValueError(f"{key}: unknown source {row['SOURCE_ID']!r}")
    return rows


def series(rows: list[dict[str, str]], name: str, scope: str | None = None, source: str | None = None) -> dict[str, float]:
    """``{PERIOD: VALUE}`` for one series, optionally one scope and one source."""
    out: dict[str, float] = {}
    for r in rows:
        if r["SERIES"] != name or (scope and r["SCOPE"] != scope) or (source and r["SOURCE_ID"] != source):
            continue
        if r["PERIOD"] in out:
            raise ValueError(f"{name}/{scope}: two values for {r['PERIOD']}; pass a source")
        out[r["PERIOD"]] = float(r["VALUE"])
    return out


def _days(year: int) -> int:
    return 366 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 365


def us_exports_bcfd(rows: list[dict[str, str]]) -> dict[str, float]:
    """Annual US LNG exports in Bcf/d from EIA's annual MMcf series."""
    volumes = series(rows, "exports_volume", "United States", "eia_n9133us2")
    return {y: v / 1e3 / _days(int(y)) for y, v in volumes.items()}


def _month_index(text: str) -> int | None:
    parts = text.split("-")
    if len(parts) < 2:
        return None
    return int(parts[0]) * 12 + int(parts[1]) - 1


def build_times(root: Path | None = None, country: str = "United States") -> list[dict[str, object]]:
    """Months from FID to first LNG, for projects where both are known to the month."""
    out = []
    for r in mp.load_lng_export_terminals(root):
        if r["COUNTRY"] != country:
            continue
        fid, start = _month_index(r["FID_DATE"]), _month_index(r["STARTUP_ACTUAL"])
        if fid is None or start is None:
            continue
        out.append({
            "LNG_PROJECT_ID": r["LNG_PROJECT_ID"],
            "LNG_PROJECT": r["LNG_PROJECT"],
            "FID_DATE": r["FID_DATE"],
            "STARTUP_ACTUAL": r["STARTUP_ACTUAL"],
            "MONTHS": start - fid,
            "CAPACITY_MTPA": float(r["CAPACITY_MTPA"]),
        })
    return sorted(out, key=lambda d: d["FID_DATE"])


def summary(root: Path | None = None) -> dict:
    """Everything the article draws, with the source id behind each block."""
    rows = load_observations(root)
    sources = load_sources(root)
    pick = lambda name, scope=None, source=None: series(rows, name, scope, source)  # noqa: E731
    exporters = {}
    for r in rows:
        if r["SERIES"] == "exports_mass":
            exporters.setdefault(r["PERIOD"], {})[r["SCOPE"]] = float(r["VALUE"])
    destinations = {}
    for r in rows:
        if r["SERIES"] == "exports_by_destination":
            destinations.setdefault(r["PERIOD"], {})[r["SCOPE"]] = float(r["VALUE"])
    regions = {}
    for r in rows:
        if r["SERIES"] == "exports_share_by_region" and r["PROVENANCE"] == "derived":
            regions.setdefault(r["PERIOD"], {})[r["SCOPE"]] = float(r["VALUE"])
    for period, shares in regions.items():
        if abs(sum(shares.values()) - 100) > 0.5:
            raise ValueError(f"region shares for {period} sum to {sum(shares.values()):.1f}%")
    return {
        "us_exports_bcfd": us_exports_bcfd(rows),
        "us_exports_rate": pick("exports_rate", "United States"),
        "us_exports_forecast_bcfd": pick("exports_rate_forecast", "United States"),
        "world_trade_mt": {
            r["PERIOD"]: float(r["VALUE"])
            for r in rows
            if r["SERIES"] == "world_trade" and r["SOURCE_ID"].startswith("igu_")
        },
        "world_trade_giignl_mt": pick("world_trade", "World", "giignl_2026"),
        "exporters_mt": exporters,
        "us_share_of_world_pct": pick("us_share_of_world_exports", "United States"),
        "destinations_mmcf": destinations,
        "region_share_pct": regions,
        "henry_hub": pick("price_henry_hub", "United States"),
        "henry_hub_forecast": pick("price_henry_hub_forecast", "United States"),
        "us_lng_export_price_usd_mcf": pick("price_us_lng_export", "United States"),
        "ttf": pick("price_ttf", "Europe"),
        "jkm": pick("price_jkm", "North East Asia"),
        "lng_japan_cif": pick("price_lng_japan_cif", "Japan"),
        "build_times": build_times(root),
        "observations": rows,
        "sources": sources,
    }


def export(output: Path, root: Path | None = None) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    path = output / "lng_trade.json"
    path.write_text(json.dumps(summary(root), indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path, help="destination directory")
    parser.add_argument("--root", type=Path, default=None, help="repository root")
    args = parser.parse_args(argv)
    path = export(args.output, args.root)
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
