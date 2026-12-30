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
import re
import sys
from pathlib import Path

import pandas as pd

from worldenergydata.common.validation.validators import validate_date_format
from worldenergydata.field_development.catalog_inputs import require
from worldenergydata.field_development.site_environment import _has_text
from worldenergydata.field_development.subseaiq import _float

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
    """Accept text field keys and zero or more candidate CSV rows per field."""
    require(
        isinstance(keys, pd.Series) and keys.map(_has_text).all(), "invalid field keys"
    )
    require(isinstance(links, pd.DataFrame), "expected candidate links")
    links = links[links.FIELD_KEY.isin(keys)].copy()
    require(
        links.STATUS.isin(["matched", "phase", "doubtful"]).all(), "unknown link status"
    )
    matched = links[links.STATUS == "matched"]
    require(
        matched.PUBLIC_LIST.isin(LIST_NAMES).all()
        and matched.PUBLIC_ID.map(_has_text).all(),
        "invalid matched link",
    )
    # The 2014 Verdande prospect predates the like-named discovery, field
    # and development project. Diamond is in Lloyd Ridge, not MC445.
    rejected = (links.FIELD_KEY == "OGF-2031") | (
        (links.FIELD_KEY == "OGF-0574")
        & (links.PUBLIC_LIST == "boem_field")
        & (links.PUBLIC_ID == "MC445")
    )
    links.loc[rejected, "STATUS"] = "doubtful"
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
    columns = [
        "FIELD_KEY",
        "CONFIRMATION",
        "CONFIRMED_BY",
        "SODIR_FIELD_ID",
        "SODIR_DISCOVERY_ID",
        "BOEM_FIELD_CODE",
    ]
    return pd.DataFrame(rows, columns=columns).fillna("")


def build_fields(fields: pd.DataFrame, links: pd.DataFrame) -> pd.DataFrame:
    """Project snapshot CSV rows and candidate links onto the public field schema.

    Optional depths accept positive real scalars or decimal text. Unusable
    depths are blank. Corrections by snapshot key are in WORLD_FIELDS_2014.md.
    """
    require(isinstance(fields, pd.DataFrame), "expected field rows")
    out = pd.DataFrame(
        {
            "FIELD_KEY": fields.FIELD_KEY,
            "SOURCE_PROJECT_ID": fields.FIELD_ID,
            "FIELD_NAME": fields.FIELD_NAME,
            "OTHER_NAMES": fields.OTHER_NAMES,
            "COUNTRY": fields.COUNTRY,
            "COUNTRY_CODE": fields.COUNTRY_CODE,
            "BLOCK": fields.BLOCK,
            "WATER_DEPTH_M": _positive(fields.get("WATER_DEPTH_M"))
            .astype(str)
            .str.removesuffix(".0"),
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
    out.loc[out.FIELD_KEY == "OGF-0022", ["COUNTRY", "COUNTRY_CODE"]] = [
        "Nigeria",
        "NG",
    ]
    out.loc[out.FIELD_KEY == "OGF-0943", ["COUNTRY", "COUNTRY_CODE"]] = ["Brazil", "BR"]
    out.loc[out.FIELD_KEY == "OGF-0502", "DISCOVERY_YEAR"] = "1975"
    # Correct only the original transcriptions, never impute a missing depth.
    for key, original, corrected in (
        ("OGF-0531", "4390", "1564"),
        ("OGF-1485", "3840", "2072.64"),
        ("OGF-0058", "410", ""),
    ):
        mask = (out.FIELD_KEY == key) & (out.WATER_DEPTH_M == original)
        out.loc[mask, "WATER_DEPTH_M"] = corrected
    out = out.merge(confirmation(links, out.FIELD_KEY), on="FIELD_KEY", how="left")
    return out.fillna("")[FIELD_COLUMNS]


def build_facilities(facilities: pd.DataFrame) -> pd.DataFrame:
    """Accept snapshot facility CSV rows with equal project IDs and optional depths."""
    require(isinstance(facilities, pd.DataFrame), "expected facility rows")
    if (facilities.FACILITY_ID != facilities.SERVED_PROJECT_ID).any():
        raise ValueError("facility rows must carry their own project id")
    out = pd.DataFrame(
        {
            "FACILITY_KEY": facilities.FACILITY_KEY,
            "SOURCE_PROJECT_ID": facilities.FACILITY_ID,
            "FACILITY_NAME": facilities.FACILITY_NAME,
            "HOST_TYPE": facilities.HOST_TYPE,
            "OPERATOR": facilities.OPERATOR,
            "COUNTRY": facilities.COUNTRY,
            "COUNTRY_CODE": facilities.COUNTRY_CODE,
            "BLOCK": facilities.LOCATION,
            "WATER_DEPTH_M": _positive(facilities.get("WATER_DEPTH_M"))
            .astype(str)
            .str.removesuffix(".0"),
            "FLUID": facilities.FLUID,
            "STATUS": facilities.CURRENT_STATUS,
            "STATUS_SINCE_YEAR": facilities.STATUS_SINCE_YEAR,
            "STATUS_AS_OF": facilities.STATUS_AS_OF,
            "SOURCE_URL": facilities.SOURCE_URL,
            "SNAPSHOT_DATE": facilities.SNAPSHOT_DATE,
        }
    )[FACILITY_COLUMNS]
    out.loc[out.FACILITY_KEY == "OGP-0006", ["COUNTRY", "COUNTRY_CODE"]] = [
        "Nigeria",
        "NG",
    ]
    return out.fillna("")


def _positive(series: pd.Series | None) -> pd.Series:
    """Keep positive finite decimals or real scalars at their original row indices."""
    if series is None:
        return pd.Series(dtype=float)
    values = series.map(_float).astype(float)
    return values.dropna()


def regulator_depths(
    sodir_facilities: pd.DataFrame,
    sodir_wellbores: pd.DataFrame,
    sands: pd.DataFrame,
) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
    """Sodir and Atlas CSV frames with text IDs and positive decimal depths.

    Return medians in metres. A missing depth column supplies no measurements.
    """
    require(
        all(
            isinstance(frame, pd.DataFrame)
            for frame in (sodir_facilities, sodir_wellbores, sands)
        ),
        "expected regulator tables",
    )
    fixed = sodir_facilities[sodir_facilities.fclBelongsToKind == "FIELD"].copy()
    fixed["depth"] = _positive(fixed.get("fclWaterDepth"))
    fixed = fixed[fixed.depth.notna() & fixed.fclBelongsToS.map(_has_text)]
    by_field = fixed.groupby("fclBelongsToS").depth.median().to_dict()
    wells = sodir_wellbores[sodir_wellbores.wlbDiscoveryWellbore == "YES"].copy()
    wells["depth"] = _positive(wells.get("wlbWaterDepth"))
    wells = wells[wells.depth.notna() & wells.dscNpdidDiscovery.map(_has_text)]
    by_discovery = wells.groupby("dscNpdidDiscovery").depth.median().to_dict()
    sand = sands.copy()
    sand["depth"] = _positive(sand.get("WDEP"))
    sand = sand[sand.depth.notna() & sand.BOEM_FIELD.map(_has_text)]
    by_code = (sand.groupby("BOEM_FIELD").depth.median() * FT_TO_M).to_dict()
    return by_field, by_discovery, by_code


def depth_check(
    table: pd.DataFrame,
    depths: tuple[dict[str, float], dict[str, float], dict[str, float]],
    retrieved: str,
) -> pd.DataFrame:
    """Compare confirmed table rows with three text-ID depth maps, dated YYYY-MM-DD.

    Both sides require positive finite scalars or decimal text. Skip missing
    measurements before selecting the regulator and testing the 5% tolerance.
    """
    require(isinstance(table, pd.DataFrame), "expected field table")
    require(
        isinstance(depths, tuple)
        and len(depths) == 3
        and all(isinstance(d, dict) for d in depths),
        "expected three depth maps",
    )
    require(
        isinstance(retrieved, str)
        and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", retrieved)
        and validate_date_format(retrieved, "%Y-%m-%d")[0],
        "invalid retrieved date",
    )
    by_field, by_discovery, by_code = depths
    rows = []
    for row in table.itertuples(index=False):
        cat = _float(getattr(row, "WATER_DEPTH_M", None))
        if row.CONFIRMATION != "confirmed" or cat is None:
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
            if not _has_text(ids):
                continue
            found = [
                v
                for i in ids.split(";")
                if i and (v := _float(lookup.get(i))) is not None
            ]
            if not found:
                continue
            reg = float(pd.Series(found).median())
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
    """Read CSV paths and an ISO retrieval date from CLI text arguments."""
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
        _read(args.atlas_sands, usecols=lambda name: name in {"BOEM_FIELD", "WDEP"}),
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
