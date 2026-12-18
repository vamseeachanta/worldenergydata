"""
ABOUTME: LNG export terminal reference class and map layers, built from the cited public tables.
ABOUTME: Feeds the digitalmodel LNG terminal cost method and the article maps; no figure is invented here.

Inputs, all under ``data/modules/cost/curated/``:

* ``megaprojects_lng_export_terminals.csv`` (and its sources table), loaded and
  validated by :mod:`worldenergydata.cost.megaprojects`.
* ``megaprojects_lng_sites.csv``: one site coordinate per project in that table,
  each with its own source, licence and verification flag.
* ``lng_operating_plants.csv``: every operating liquefaction plant worldwide,
  with capacity and coordinates from cited sources (the table above covers only
  projects with FID from 2005, so it cannot draw an operating map by itself).
* ``lng_pre_fid_projects.csv``: projects in active development without an FID.
  Its key columns are ``PRE_FID_ID`` and ``PRE_FID_PROJECT``, not ``PROJECT``,
  so the cost project crosswalk does not treat these rows as cost projects.
* ``cost_component_timeseries.csv``: public BLS PPI anchors used by
  :mod:`worldenergydata.cost.escalation` to restate costs in 2026 USD.

Outputs (``export`` writes both):

* ``lng_cost_reference_class.csv``: one row per project with a USD cost,
  the covariates the cost method uses and the escalation factor to 2026.
* ``lng_map_layers.csv``: one row per bubble, layer ``operating``,
  ``post_fid`` or ``pre_fid``.

Run ``python -m worldenergydata.cost.lng_reference_class OUTPUT_DIR``.
"""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

from worldenergydata.cost import megaprojects as mp

__all__ = [
    "MAP_COLUMNS",
    "OPERATING_COLUMNS",
    "PRE_FID_COLUMNS",
    "REFERENCE_COLUMNS",
    "SITE_COLUMNS",
    "export",
    "load_operating_plants",
    "load_pre_fid_projects",
    "load_sites",
    "map_layers",
    "reference_class",
    "region_of",
]

SITE_COLUMNS = (
    "LNG_PROJECT_ID",
    "LAT",
    "LON",
    "SITE",
    "SOURCE_URL",
    "PUBLISHER",
    "ACCESSED_DATE",
    "LICENCE",
    "VERIFIED",
    "NOTE",
)
OPERATING_COLUMNS = (
    "PLANT_ID",
    "PLANT",
    "COUNTRY",
    "STATUS",
    "OPERATING_MTPA",
    "START_YEAR",
    "LAT",
    "LON",
    "CAP_SOURCE_URL",
    "CAP_SOURCE_LOCATOR",
    "COORD_SOURCE_URL",
    "LICENCE",
    "ACCESSED_DATE",
    "VERIFIED",
    "NOTE",
)
PRE_FID_COLUMNS = (
    "PRE_FID_ID",
    "PRE_FID_PROJECT",
    "COUNTRY",
    "DEVELOPER",
    "CAPACITY_MTPA",
    "CONCEPT",
    "BROWNFIELD",
    "FID_TARGET",
    "LAST_STATUS",
    "LAT",
    "LON",
    "SOURCE_URL",
    "SOURCE_DATE",
    "ACCESSED_DATE",
    "LICENCE",
    "VERIFIED",
    "NOTE",
)
REFERENCE_COLUMNS = (
    "LNG_PROJECT_ID",
    "LNG_PROJECT",
    "COUNTRY",
    "REGION",
    "STATUS",
    "FID_YEAR",
    "CAPACITY_MTPA",
    "TRAINS",
    "DEVELOPMENT_TYPE",
    "CONCEPT",
    "COST_SCOPE_CLASS",
    "FID_COST_USD_MM",
    "FID_COST_YEAR",
    "LATEST_COST_USD_MM",
    "ESCALATION_TO_2026",
    "ESCALATION_INDEX",
    "COST_GROWTH_PCT",
    "COST_GROWTH_BASIS",
    "SCHEDULE_SLIP_MONTHS",
    "LAT",
    "LON",
)
MAP_COLUMNS = (
    "LAYER",
    "ID",
    "NAME",
    "COUNTRY",
    "CAPACITY_MTPA",
    "LAT",
    "LON",
    "STATUS",
    "YEAR",
    "TIMING",
    "COORD_VERIFIED",
    "SOURCE",
)

SITES_CSV = "megaprojects_lng_sites.csv"
OPERATING_CSV = "lng_operating_plants.csv"
PRE_FID_CSV = "lng_pre_fid_projects.csv"
TIMESERIES_CSV = "cost_component_timeseries.csv"

NORTH_AMERICA = {"United States", "Canada", "Mexico"}
POST_FID = {"partially_operating", "under_construction", "sanctioned", "suspended"}
YES_NO = {"yes", "partial", "no"}


def region_of(country: str) -> str:
    """Three regions, enough for the cost method: north_america, australia, other."""
    if country in NORTH_AMERICA:
        return "north_america"
    if country == "Australia":
        return "australia"
    return "other"


def _read(path: Path, columns: tuple[str, ...]) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != columns:
            raise ValueError(f"{path.name}: header does not match schema")
        rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise ValueError(f"{path.name}: incorrect field count")
    for row in rows:
        for value in row.values():
            if any(ch in value for ch in mp.FORBIDDEN_TEXT):
                raise ValueError(f"{path.name}: en or em dash in {value!r}")
    return rows


def _coord(row: dict[str, str], name: str) -> tuple[float, float]:
    lat, lon = float(row["LAT"]), float(row["LON"])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"{name}: coordinate out of range")
    return lat, lon


def _sourced(row: dict[str, str], url_key: str, name: str) -> None:
    if not row[url_key].startswith("https://") and not row[url_key].startswith("http://"):
        raise ValueError(f"{name}: source URL required")
    if not row["LICENCE"].strip():
        raise ValueError(f"{name}: licence required")
    if row["VERIFIED"] not in YES_NO:
        raise ValueError(f"{name}: VERIFIED must be yes or no")
    mp._check_date(row["ACCESSED_DATE"])


def load_sites(root: Path | None = None) -> dict[str, dict[str, str]]:
    """Site coordinates keyed by project id; every table project must have one."""
    rows = _read(mp.curated_dir(root) / SITES_CSV, SITE_COLUMNS)
    sites: dict[str, dict[str, str]] = {}
    for row in rows:
        key = row["LNG_PROJECT_ID"]
        if key in sites:
            raise ValueError(f"{SITES_CSV}: duplicate {key}")
        _coord(row, key)
        _sourced(row, "SOURCE_URL", key)
        sites[key] = row
    return sites


def load_operating_plants(root: Path | None = None) -> list[dict[str, str]]:
    rows = _read(mp.curated_dir(root) / OPERATING_CSV, OPERATING_COLUMNS)
    seen = set()
    for row in rows:
        key = row["PLANT_ID"]
        if key in seen:
            raise ValueError(f"{OPERATING_CSV}: duplicate {key}")
        seen.add(key)
        if row["STATUS"] not in {"operating", "idle", "shut"}:
            raise ValueError(f"{key}: bad status {row['STATUS']!r}")
        if not float(row["OPERATING_MTPA"]) > 0:
            raise ValueError(f"{key}: capacity must be positive")
        _coord(row, key)
        _sourced(row, "CAP_SOURCE_URL", key)
    return rows


def load_pre_fid_projects(root: Path | None = None) -> list[dict[str, str]]:
    rows = _read(mp.curated_dir(root) / PRE_FID_CSV, PRE_FID_COLUMNS)
    seen = set()
    for row in rows:
        key = row["PRE_FID_ID"]
        if key in seen:
            raise ValueError(f"{PRE_FID_CSV}: duplicate {key}")
        seen.add(key)
        if row["CAPACITY_MTPA"] and not float(row["CAPACITY_MTPA"]) > 0:
            raise ValueError(f"{key}: capacity must be positive")
        if row["CONCEPT"] not in {"onshore", "nearshore", "floating"}:
            raise ValueError(f"{key}: bad concept {row['CONCEPT']!r}")
        _coord(row, key)
        _sourced(row, "SOURCE_URL", key)
        mp._check_date(row["SOURCE_DATE"])
    return rows


def _escalator(root: Path | None):
    from worldenergydata.cost.escalation import CostEscalator
    from worldenergydata.cost.timeseries.dataset import read_timeseries_csv

    return CostEscalator(read_timeseries_csv(mp.curated_dir(root) / TIMESERIES_CSV))


def reference_class(root: Path | None = None) -> list[dict[str, str]]:
    """Projects with a USD cost at FID or later, with covariates and escalation.

    Costs stay nominal in the columns that carry them. ``ESCALATION_TO_2026``
    is the public-series (BLS PPI blend) factor from the FID cost's money year
    to 2026, from :mod:`worldenergydata.cost.escalation`; the cost method
    decides whether to apply it. Non-USD costs are left out, not converted;
    a non-USD project with a same-currency cost growth is kept for its growth.
    """
    table = mp.load_lng_export_terminals(root)
    sites = load_sites(root)
    escalator = _escalator(root)
    out = []
    for row in table:
        fid_usd = row["ANNOUNCED_COST_MM"] if row["ANNOUNCED_COST_CURRENCY"] == "USD" else ""
        latest_usd = row["LATEST_COST_MM"] if row["LATEST_COST_CURRENCY"] == "USD" else ""
        # Growth is a ratio in one currency, so a non-USD project still
        # belongs in the overrun record even though its cost cannot enter the fit.
        if not (fid_usd or latest_usd or row["COST_GROWTH_PCT"]) or not row["CAPACITY_MTPA"]:
            continue
        year = row["ANNOUNCED_COST_MONEY_YEAR"] or row["FID_YEAR"]
        factor = index = ""
        if fid_usd and year:
            escalation = escalator.factor(int(year[:4]), 2026, public_only=True)
            factor, index = f"{escalation.factor:.4f}", escalation.index_used
        site = sites.get(row["LNG_PROJECT_ID"], {})
        out.append(
            {
                "LNG_PROJECT_ID": row["LNG_PROJECT_ID"],
                "LNG_PROJECT": row["LNG_PROJECT"],
                "COUNTRY": row["COUNTRY"],
                "REGION": region_of(row["COUNTRY"]),
                "STATUS": row["STATUS"],
                "FID_YEAR": row["FID_YEAR"],
                "CAPACITY_MTPA": row["CAPACITY_MTPA"],
                "TRAINS": row["TRAINS"],
                "DEVELOPMENT_TYPE": row["DEVELOPMENT_TYPE"],
                "CONCEPT": row["CONCEPT"],
                "COST_SCOPE_CLASS": row["COST_SCOPE_CLASS"],
                "FID_COST_USD_MM": fid_usd,
                "FID_COST_YEAR": year[:4] if fid_usd else "",
                "LATEST_COST_USD_MM": latest_usd,
                "ESCALATION_TO_2026": factor,
                "ESCALATION_INDEX": index,
                "COST_GROWTH_PCT": row["COST_GROWTH_PCT"],
                "COST_GROWTH_BASIS": row["COST_GROWTH_BASIS"],
                "SCHEDULE_SLIP_MONTHS": row["SCHEDULE_SLIP_MONTHS"],
                "LAT": site.get("LAT", ""),
                "LON": site.get("LON", ""),
            }
        )
    return out


def map_layers(root: Path | None = None) -> list[dict[str, str]]:
    """Bubbles for the three maps.

    * ``operating``: the worldwide operating plant list (status ``operating``).
    * ``post_fid``: table projects with an FID that are not yet fully operating.
      Partly operating projects are drawn at their full sanctioned capacity and
      flagged by status, so their operating trains also appear in the operating
      layer if the plant list counts them.
    * ``pre_fid``: table rows with status ``pre_fid`` plus the pre-FID list;
      a pre-FID list entry whose id matches a table row is skipped.
    """
    table = mp.load_lng_export_terminals(root)
    sites = load_sites(root)
    layers: list[dict[str, str]] = []
    for plant in load_operating_plants(root):
        if plant["STATUS"] != "operating":
            continue
        layers.append(
            {
                "LAYER": "operating",
                "ID": plant["PLANT_ID"],
                "NAME": plant["PLANT"],
                "COUNTRY": plant["COUNTRY"],
                "CAPACITY_MTPA": plant["OPERATING_MTPA"],
                "LAT": plant["LAT"],
                "LON": plant["LON"],
                "STATUS": plant["STATUS"],
                "YEAR": plant["START_YEAR"],
                "TIMING": plant["START_YEAR"],
                "COORD_VERIFIED": plant["VERIFIED"],
                "SOURCE": plant["CAP_SOURCE_URL"],
            }
        )
    table_ids = set()
    for row in table:
        table_ids.add(row["LNG_PROJECT_ID"])
        if row["STATUS"] in POST_FID:
            layer, year, timing = "post_fid", row["FID_YEAR"], row["STARTUP_EXPECTED"]
        elif row["STATUS"] == "pre_fid":
            layer, year, timing = "pre_fid", row["TARGET_FID_DATE"][:4], row["TARGET_FID_DATE"]
        else:
            continue
        if not row["CAPACITY_MTPA"]:
            continue
        site = sites.get(row["LNG_PROJECT_ID"])
        if site is None:
            raise ValueError(f"{row['LNG_PROJECT_ID']}: no site coordinate")
        layers.append(
            {
                "LAYER": layer,
                "ID": row["LNG_PROJECT_ID"],
                "NAME": row["LNG_PROJECT"],
                "COUNTRY": row["COUNTRY"],
                "CAPACITY_MTPA": row["CAPACITY_MTPA"],
                "LAT": site["LAT"],
                "LON": site["LON"],
                "STATUS": row["STATUS"],
                "YEAR": year,
                "TIMING": timing,
                "COORD_VERIFIED": site["VERIFIED"],
                "SOURCE": "megaprojects_lng_export_terminals.csv",
            }
        )
    for project in load_pre_fid_projects(root):
        if project["PRE_FID_ID"] in table_ids or not project["CAPACITY_MTPA"]:
            continue
        layers.append(
            {
                "LAYER": "pre_fid",
                "ID": project["PRE_FID_ID"],
                "NAME": project["PRE_FID_PROJECT"],
                "COUNTRY": project["COUNTRY"],
                "CAPACITY_MTPA": project["CAPACITY_MTPA"],
                "LAT": project["LAT"],
                "LON": project["LON"],
                "STATUS": "pre_fid",
                "YEAR": project["FID_TARGET"][:4] if project["FID_TARGET"][:4].isdigit() else "",
                "TIMING": project["FID_TARGET"],
                "COORD_VERIFIED": project["VERIFIED"],
                "SOURCE": project["SOURCE_URL"],
            }
        )
    for item in layers:
        if not math.isfinite(float(item["CAPACITY_MTPA"])):
            raise ValueError(f"{item['ID']}: capacity not finite")
    return layers


def _write(path: Path, rows: list[dict[str, str]], columns: tuple[str, ...]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def export(output: Path, root: Path | None = None) -> dict[str, int]:
    output.mkdir(parents=True, exist_ok=True)
    reference = reference_class(root)
    layers = map_layers(root)
    _write(output / "lng_cost_reference_class.csv", reference, REFERENCE_COLUMNS)
    _write(output / "lng_map_layers.csv", layers, MAP_COLUMNS)
    counts = {"reference_class": len(reference)}
    for name in ("operating", "post_fid", "pre_fid"):
        counts[name] = sum(1 for row in layers if row["LAYER"] == name)
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output", type=Path, help="destination directory")
    parser.add_argument("--root", type=Path, default=None, help="repository root")
    args = parser.parse_args(argv)
    print(export(args.output, args.root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
