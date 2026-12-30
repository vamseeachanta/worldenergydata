#!/usr/bin/env python3
"""Build the public 2014 world field and facility tables and their depth check.

Inputs are supplied as paths; nothing is read from a default private location.

    python scripts/field_development/build_world_fields_2014.py \\
        --source DIR --sodir-facilities facility_fixed.csv \\
        --sodir-wellbores wellbore_exploration_all.csv \\
        --atlas-sands 2024sands.csv --retrieved YYYY-MM-DD

``DIR`` holds the compiled ``fields.csv``, ``facilities.csv`` and ``links.csv``.
The Sodir files are the FactPages CSV exports ``facility_fixed`` and
``wellbore_exploration_all``; the sands file is the ``2024sands`` export of the
BSEE 2024 Atlas (``scripts/bsee/fetch_sands_atlas.py --manifest-only``).

Only fact columns are written. Descriptive text, capacities, development cost,
pictures and person names are never copied.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/modules/offshore_assets/curated"
SNAPSHOT = "2014-08-07"
SOURCE_PREFIX = "http://www.subseaiq.com/"
FT_TO_M = 0.3048
SODIR_FACILITIES_URL = "https://factpages.sodir.no/en/facility/TableView/Fixed"
SODIR_WELLBORES_URL = "https://factpages.sodir.no/en/wellbore/TableView/Exploration/All"
ATLAS_URL = "https://www.data.bsee.gov/GGStudies/Files/2024%20Atlas%20Update.zip"

FIELD_COLUMNS = [
    "FIELD_KEY",
    "SOURCE_PROJECT_ID",
    "FIELD_NAME",
    "OTHER_NAMES",
    "COUNTRY",
    "COUNTRY_CODE",
    "BLOCK",
    "WATER_DEPTH_M",
    "FLUID",
    "STATUS",
    "STATUS_AS_OF",
    "DISCOVERY_YEAR",
    "FIRST_PRODUCTION_YEAR",
    "HOST_TYPE",
    "CONFIRMATION",
    "CONFIRMED_BY",
    "SODIR_FIELD_ID",
    "SODIR_DISCOVERY_ID",
    "BOEM_FIELD_CODE",
    "SOURCE_URL",
    "SNAPSHOT_DATE",
]
FACILITY_COLUMNS = [
    "FACILITY_KEY",
    "SOURCE_PROJECT_ID",
    "FACILITY_NAME",
    "HOST_TYPE",
    "OPERATOR",
    "COUNTRY",
    "COUNTRY_CODE",
    "BLOCK",
    "WATER_DEPTH_M",
    "FLUID",
    "STATUS",
    "STATUS_SINCE_YEAR",
    "STATUS_AS_OF",
    "SOURCE_URL",
    "SNAPSHOT_DATE",
]
CHECK_COLUMNS = [
    "FIELD_KEY",
    "FIELD_NAME",
    "COUNTRY_CODE",
    "REGULATOR",
    "REGULATOR_IDS",
    "REGULATOR_BASIS",
    "CATALOGUE_DEPTH_M",
    "REGULATOR_DEPTH_M",
    "DIFFERENCE_M",
    "DIFFERENCE_PCT",
    "WITHIN_5_PCT",
    "REGULATOR_SOURCE_URL",
    "REGULATOR_RETRIEVED",
]
#: Order of precedence when a field has links of several kinds.
CONFIRMATION_ORDER = ("confirmed", "later_phase_only", "doubtful", "not_confirmed")
LIST_NAMES = {
    "sodir_field": "Sodir field",
    "sodir_discovery": "Sodir discovery",
    "boem_field": "BOEM field",
    "world_project": "world projects table",
}


def _read(path: Path, **kwargs) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, **kwargs)


def _join(values) -> str:
    return ";".join(sorted({v for v in values if v}))


def confirmation(links: pd.DataFrame, keys: pd.Series) -> pd.DataFrame:
    """One CONFIRMATION per field from its candidate links to public lists."""
    rows = []
    grouped = {k: g for k, g in links.groupby("FIELD_KEY")}
    for key in keys:
        group = grouped.get(key)
        if group is None:
            rows.append({"FIELD_KEY": key, "CONFIRMATION": "not_confirmed"})
            continue
        matched = group[group.STATUS == "matched"]
        if len(matched):
            state = "confirmed"
        elif (group.STATUS == "phase").any():
            state = "later_phase_only"
        elif (group.STATUS == "doubtful").any():
            state = "doubtful"
        else:
            state = "not_confirmed"
        ids = {
            name: _join(matched.PUBLIC_ID[matched.PUBLIC_LIST == name])
            for name in ("sodir_field", "sodir_discovery", "boem_field")
        }
        rows.append(
            {
                "FIELD_KEY": key,
                "CONFIRMATION": state,
                "CONFIRMED_BY": _join(LIST_NAMES[n] for n in matched.PUBLIC_LIST),
                "SODIR_FIELD_ID": ids["sodir_field"],
                "SODIR_DISCOVERY_ID": ids["sodir_discovery"],
                "BOEM_FIELD_CODE": ids["boem_field"],
            }
        )
    return pd.DataFrame(rows).fillna("")


def build_fields(fields: pd.DataFrame, links: pd.DataFrame) -> pd.DataFrame:
    unknown = set(links.STATUS) - {"matched", "phase", "doubtful"}
    if unknown:
        raise ValueError(f"unknown link status: {sorted(unknown)}")
    out = pd.DataFrame(
        {
            "FIELD_KEY": fields.FIELD_KEY,
            "SOURCE_PROJECT_ID": fields.FIELD_ID,
            "FIELD_NAME": fields.FIELD_NAME,
            "OTHER_NAMES": fields.OTHER_NAMES,
            "COUNTRY": fields.COUNTRY,
            "COUNTRY_CODE": fields.COUNTRY_CODE,
            "BLOCK": fields.BLOCK,
            "WATER_DEPTH_M": fields.WATER_DEPTH_M,
            "FLUID": fields.FLUID,
            "STATUS": fields.CURRENT_STATUS,
            "STATUS_AS_OF": fields.STATUS_AS_OF,
            "DISCOVERY_YEAR": fields.DISCOVERY_YEAR,
            "FIRST_PRODUCTION_YEAR": fields.FIRST_PRODUCTION_YEAR,
            "HOST_TYPE": fields.PROJECT_HOST_TYPES,
            "SOURCE_URL": fields.SOURCE_URL,
            "SNAPSHOT_DATE": fields.SNAPSHOT_DATE,
        }
    )
    out = out.merge(confirmation(links, out.FIELD_KEY), on="FIELD_KEY", how="left")
    return out.fillna("")[FIELD_COLUMNS]


def build_facilities(facilities: pd.DataFrame) -> pd.DataFrame:
    if (facilities.FACILITY_ID != facilities.SERVED_PROJECT_ID).any():
        raise ValueError("facility rows must carry their own project id")
    return pd.DataFrame(
        {
            "FACILITY_KEY": facilities.FACILITY_KEY,
            "SOURCE_PROJECT_ID": facilities.FACILITY_ID,
            "FACILITY_NAME": facilities.FACILITY_NAME,
            "HOST_TYPE": facilities.HOST_TYPE,
            "OPERATOR": facilities.OPERATOR,
            "COUNTRY": facilities.COUNTRY,
            "COUNTRY_CODE": facilities.COUNTRY_CODE,
            "BLOCK": facilities.LOCATION,
            "WATER_DEPTH_M": facilities.WATER_DEPTH_M,
            "FLUID": facilities.FLUID,
            "STATUS": facilities.CURRENT_STATUS,
            "STATUS_SINCE_YEAR": facilities.STATUS_SINCE_YEAR,
            "STATUS_AS_OF": facilities.STATUS_AS_OF,
            "SOURCE_URL": facilities.SOURCE_URL,
            "SNAPSHOT_DATE": facilities.SNAPSHOT_DATE,
        }
    )[FACILITY_COLUMNS]


def _positive(series: pd.Series) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce")
    return values[values > 0]


def regulator_depths(
    sodir_facilities: pd.DataFrame,
    sodir_wellbores: pd.DataFrame,
    sands: pd.DataFrame,
) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
    """Field depths in metres keyed by Sodir field id, discovery id and BOEM code."""
    fixed = sodir_facilities[sodir_facilities.fclBelongsToKind == "FIELD"].copy()
    fixed["depth"] = pd.to_numeric(fixed.fclWaterDepth, errors="coerce")
    fixed = fixed[fixed.depth > 0]
    by_field = fixed.groupby("fclBelongsToS").depth.median().to_dict()
    wells = sodir_wellbores[sodir_wellbores.wlbDiscoveryWellbore == "YES"].copy()
    wells["depth"] = pd.to_numeric(wells.wlbWaterDepth, errors="coerce")
    wells = wells[(wells.depth > 0) & (wells.dscNpdidDiscovery != "")]
    by_discovery = wells.groupby("dscNpdidDiscovery").depth.median().to_dict()
    sand = sands.copy()
    sand["depth"] = pd.to_numeric(sand.WDEP, errors="coerce")
    sand = sand[(sand.depth > 0) & (sand.BOEM_FIELD != "")]
    by_code = (sand.groupby("BOEM_FIELD").depth.median() * FT_TO_M).to_dict()
    return by_field, by_discovery, by_code


def depth_check(
    table: pd.DataFrame,
    depths: tuple[dict[str, float], dict[str, float], dict[str, float]],
    retrieved: str,
) -> pd.DataFrame:
    """One row per confirmed field with depth in both the catalogue and a regulator."""
    by_field, by_discovery, by_code = depths
    rows = []
    for row in table.itertuples(index=False):
        if row.CONFIRMATION != "confirmed" or not row.WATER_DEPTH_M:
            continue
        candidates = [
            (
                "Sodir",
                row.SODIR_FIELD_ID,
                by_field,
                "median water depth of the field's fixed facilities",
                SODIR_FACILITIES_URL,
            ),
            (
                "Sodir",
                row.SODIR_DISCOVERY_ID,
                by_discovery,
                "water depth of the discovery wellbore",
                SODIR_WELLBORES_URL,
            ),
            (
                "BOEM",
                row.BOEM_FIELD_CODE,
                by_code,
                "Atlas 2024 WDEP, average water depth of the field's wells, ft to m",
                ATLAS_URL,
            ),
        ]
        for regulator, ids, lookup, basis, url in candidates:
            found = [lookup[i] for i in ids.split(";") if i and i in lookup]
            if not found:
                continue
            reg = float(pd.Series(found).median())
            cat = float(row.WATER_DEPTH_M)
            diff = cat - reg
            rows.append(
                {
                    "FIELD_KEY": row.FIELD_KEY,
                    "FIELD_NAME": row.FIELD_NAME,
                    "COUNTRY_CODE": row.COUNTRY_CODE,
                    "REGULATOR": regulator,
                    "REGULATOR_IDS": ids,
                    "REGULATOR_BASIS": basis,
                    "CATALOGUE_DEPTH_M": f"{cat:g}",
                    "REGULATOR_DEPTH_M": f"{reg:.1f}",
                    "DIFFERENCE_M": f"{diff:.1f}",
                    "DIFFERENCE_PCT": f"{100 * diff / reg:.1f}",
                    "WITHIN_5_PCT": "Y" if abs(diff) <= 0.05 * reg else "N",
                    "REGULATOR_SOURCE_URL": url,
                    "REGULATOR_RETRIEVED": retrieved,
                }
            )
            break  # one regulator value per field: field facilities, then discovery well
    return pd.DataFrame(rows, columns=CHECK_COLUMNS)


def validate(fields: pd.DataFrame, facilities: pd.DataFrame) -> None:
    for name, table, key in (
        ("fields", fields, "FIELD_KEY"),
        ("facilities", facilities, "FACILITY_KEY"),
    ):
        if not table[key].is_unique:
            raise ValueError(f"{name}: duplicate {key}")
        if set(table.SNAPSHOT_DATE) != {SNAPSHOT}:
            raise ValueError(f"{name}: every row must carry snapshot {SNAPSHOT}")
        if not table.SOURCE_URL.str.startswith(SOURCE_PREFIX).all():
            raise ValueError(f"{name}: every row must cite {SOURCE_PREFIX}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--sodir-facilities", type=Path, required=True)
    parser.add_argument("--sodir-wellbores", type=Path, required=True)
    parser.add_argument("--atlas-sands", type=Path, required=True)
    parser.add_argument("--retrieved", required=True, help="YYYY-MM-DD")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)

    fields = build_fields(
        _read(args.source / "fields.csv"), _read(args.source / "links.csv")
    )
    facilities = build_facilities(_read(args.source / "facilities.csv"))
    validate(fields, facilities)
    depths = regulator_depths(
        _read(args.sodir_facilities, encoding="utf-8-sig"),
        _read(args.sodir_wellbores, encoding="utf-8-sig"),
        _read(args.atlas_sands, usecols=["BOEM_FIELD", "WDEP"]),
    )
    check = depth_check(fields, depths, args.retrieved)
    args.out.mkdir(parents=True, exist_ok=True)
    fields.to_csv(args.out / "world_fields_2014.csv", index=False, lineterminator="\n")
    facilities.to_csv(
        args.out / "world_facilities_2014.csv", index=False, lineterminator="\n"
    )
    check.to_csv(
        args.out / "world_fields_2014_depth_check.csv",
        index=False,
        lineterminator="\n",
    )
    within = (check.WITHIN_5_PCT == "Y").sum()
    print(
        f"fields={len(fields)} with_depth={(fields.WATER_DEPTH_M != '').sum()} "
        f"facilities={len(facilities)} "
        + " ".join(
            f"{s}={(fields.CONFIRMATION == s).sum()}" for s in CONFIRMATION_ORDER
        )
        + f" depth_checked={len(check)} within_5_pct={within}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
