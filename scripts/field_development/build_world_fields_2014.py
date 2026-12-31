#!/usr/bin/env python3
"""Build the public 2014 world field list and its depth check.

Inputs are supplied as paths; nothing is read from a default private location.

    python scripts/field_development/build_world_fields_2014.py \\
        --source DIR --sodir-facilities facility_fixed.csv \\
        --sodir-wellbores wellbore_exploration_all.csv \\
        --atlas-sands 2024sands.csv --retrieved YYYY-MM-DD

``DIR`` holds the compiled ``fields.csv`` and ``links.csv``.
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

from worldenergydata.field_development.catalog_validation_common import require
from worldenergydata.field_development.catalog_validation_evidence import validate_date
from worldenergydata.field_development.site_environment import _has_text
from worldenergydata.field_development.subseaiq import _float

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/modules/offshore_assets/curated"
SNAPSHOT = "2014-08-07"
SOURCE_PREFIX = "http://www.subseaiq.com/"
FT_TO_M = 0.3048
BOEM_CODE = re.compile(r"[A-Z]{2}[0-9A-Z]*[0-9][0-9A-Z]*")
SODIR_FACILITIES_URL = "https://factpages.sodir.no/en/facility/TableView/Fixed"
SODIR_WELLBORES_URL = "https://factpages.sodir.no/en/wellbore/TableView/Exploration/All"
ATLAS_URL = "https://www.data.bsee.gov/GGStudies/Files/2024%20Atlas%20Update.zip"

# Snapshot-specific decisions and evidence are in WORLD_FIELDS_2014.md.
# An unverified value must not reach either the loader or the depth comparison.
QUARANTINED_DEPTHS = {
    "OGF-0022",  # Aje
    "OGF-0058",  # Alvheim
    "OGF-0234",  # Benjarong
    "OGF-0264",  # Blackbird
    "OGF-0410",  # Causeway
    "OGF-0414",  # Ceiba
    "OGF-0445",  # Cladhan
    "OGF-0469",  # Columbus
    "OGF-0480",  # Corallina
    "OGF-0531",  # Dahoma
    "OGF-0760",  # Fyne
    "OGF-1032",  # Kaliakra
    "OGF-1082",  # Kina
    "OGF-1241",  # Lupalupa (SNE-1)
    "OGF-1246",  # Maari
    "OGF-1485",  # Oki East
    "OGF-1544",  # Papa
    "OGF-1703",  # San Marcos
    "OGF-1764",  # Shwe Phyu
    "OGF-1836",  # St. Malo
    "OGF-2122",  # Yosemite
}
#: Countries corrected from regulator or operator records.
COUNTRY_FIXES = {
    "OGF-0022": ("Nigeria", "NG"),  # Aje
    "OGF-0158": ("Congo", "CG"),  # Azurite
    "OGF-0327": ("Norway", "NO"),  # Brynhild (Nemo), PL148
    "OGF-0596": ("Tunisia", "TN"),  # Dougga
    "OGF-0597": ("Tunisia", "TN"),  # Dougga West
    "OGF-0943": ("Brazil", "BR"),  # Huna
    "OGF-1150": ("Tunisia", "TN"),  # Lambouka, Kerkouane Permit
    "OGF-1305": ("UK", "GB"),  # Marram
    "OGF-1453": ("UK", "GB"),  # North Morecambe
    "OGF-1995": ("Congo", "CG"),  # Turquoise Marine
    "OGF-2041": ("Congo", "CG"),  # Viodo
    "OGF-2095": ("UK", "GB"),  # Whitbeck
    "OGF-2134": ("Norway", "NO"),  # Zapffe
}
DISPUTED_MATCHES = {
    "OGF-0254",  # Biotitt
    "OGF-0574",  # Diamond
    "OGF-0859",  # Gyda Sor
    "OGF-0894",  # Hassel
    "OGF-2031",  # Verdande
}
LINK_COLUMNS = [
    "CONFIRMATION",
    "CONFIRMED_BY",
    "SODIR_FIELD_ID",
    "SODIR_DISCOVERY_ID",
    "BOEM_FIELD_CODE",
]
FIELD_COLUMNS = [
    "FIELD_KEY",
    "SOURCE_PROJECT_ID",
    "FIELD_NAME",
    "OTHER_NAMES",
    "COUNTRY",
    "COUNTRY_CODE",
    "BLOCK",
    "WATER_DEPTH_M",
    "STATUS",
    "STATUS_AS_OF",
    "HOST_TYPE",
    *LINK_COLUMNS,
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
MISSING_PROJECT_IDS = {
    "nan",
    "none",
    "null",
    "n/a",
    "na",
    "nat",
    "inf",
    "infinity",
    "true",
    "false",
}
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
    """Classify nonblank text keys from a link frame, including header-only CSVs.

    Matched IDs are positive Sodir integers, BOEM codes or project names
    (printable text starting with a letter) or positive project numbers.
    """
    require(
        isinstance(keys, pd.Series) and isinstance(links, pd.DataFrame),
        "expected keys and links",
    )
    require(
        {"FIELD_KEY", "PUBLIC_LIST", "PUBLIC_ID", "STATUS"} <= set(links),
        "expected link columns including PUBLIC_ID",
    )
    require(
        all(
            _has_text(v) and v.isprintable()
            for series in (keys, links.FIELD_KEY)
            for v in series
        ),
        "missing field key",
    )
    for link in links[links.STATUS == "matched"].itertuples(index=False):
        require(
            _has_text(link.PUBLIC_LIST) and link.PUBLIC_LIST in LIST_NAMES,
            "unknown public list",
        )
        if link.PUBLIC_LIST == "world_project":
            project = link.PUBLIC_ID
            if pd.api.types.is_integer(project) and str(project).isdecimal():
                project = str(project)
            require(_has_text(project), "missing world project ID")
            project = project.strip()
            require(
                project.isprintable()
                and ";" not in project
                and project.casefold() not in MISSING_PROJECT_IDS
                and (
                    project[0].isalpha() or (project.isdecimal() and int(project) > 0)
                ),
                "invalid world project ID",
            )
        if link.PUBLIC_LIST.startswith("sodir"):
            require(
                (_has_text(link.PUBLIC_ID) or pd.api.types.is_integer(link.PUBLIC_ID))
                and str(link.PUBLIC_ID).isdecimal()
                and int(link.PUBLIC_ID) > 0,
                "invalid Sodir ID",
            )
        if link.PUBLIC_LIST == "boem_field":
            require(
                _has_text(link.PUBLIC_ID) and BOEM_CODE.fullmatch(link.PUBLIC_ID),
                "invalid BOEM field code",
            )
    require(
        links.STATUS.isin(["matched", "phase", "doubtful"]).all(), "unknown link status"
    )
    rows = []
    grouped = {k: g for k, g in links.groupby("FIELD_KEY")}
    for key in keys:
        group = grouped.get(key)
        if key in DISPUTED_MATCHES:
            # All candidates refer to another block or licence, including
            # the later world project named Verdande. They stay doubtful
            # when a later compile drops the rejected candidates.
            rows.append({"FIELD_KEY": key, "CONFIRMATION": "doubtful"})
            continue
        if group is None:
            rows.append({"FIELD_KEY": key, "CONFIRMATION": "not_confirmed"})
            continue
        matched = group[group.STATUS == "matched"]
        if key == "OGF-0326" and len(matched):
            # Brynhild (15/3-9, 2010) was not the 1992 field at 7/7-2.
            matched = pd.DataFrame(
                [{"PUBLIC_LIST": "sodir_discovery", "PUBLIC_ID": "18212532"}]
            )
        if len(matched):
            state = "confirmed"
        elif (group.STATUS == "phase").any():
            state = "later_phase_only"
        elif (group.STATUS == "doubtful").any():
            state = "doubtful"
        else:
            state = "not_confirmed"
        ids = {
            name: _join(matched.PUBLIC_ID[matched.PUBLIC_LIST == name].astype(str))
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
    return pd.DataFrame(rows, columns=["FIELD_KEY", *LINK_COLUMNS]).fillna("")


def build_fields(fields: pd.DataFrame, links: pd.DataFrame) -> pd.DataFrame:
    """Read compiled CSV frames, with optional finite positive metre depths.

    Project IDs are positive integers (including NumPy integers or decimal
    text). Other published source columns are printable CSV strings. Source
    FLUID, DISCOVERY_YEAR and FIRST_PRODUCTION_YEAR are withheld, not
    validated: reviews found oil fields labelled gas and production dates in
    both chronology columns, and the rest cannot all be checked.
    """
    require(isinstance(fields, pd.DataFrame), "expected a field table")
    out = fields.rename(
        columns={
            "FIELD_ID": "SOURCE_PROJECT_ID",
            "CURRENT_STATUS": "STATUS",
            "PROJECT_HOST_TYPES": "HOST_TYPE",
        }
    )
    columns = [c for c in FIELD_COLUMNS if c not in LINK_COLUMNS]
    require(
        out.columns.is_unique and set(columns) - {"WATER_DEPTH_M"} <= set(out),
        "missing or duplicate field column",
    )
    out = out.reindex(columns=columns, fill_value="")
    for column in columns:
        if column in {"SOURCE_PROJECT_ID", "WATER_DEPTH_M"}:
            continue
        require(
            all(isinstance(v, str) and v.isprintable() for v in out[column]),
            f"invalid {column}",
        )
    require(
        all(
            (_has_text(v) or pd.api.types.is_integer(v))
            and str(v).isdecimal()
            and int(v) > 0
            for v in out.SOURCE_PROJECT_ID
        ),
        "invalid field project ID",
    )
    for key, country in COUNTRY_FIXES.items():
        out.loc[out.FIELD_KEY == key, ["COUNTRY", "COUNTRY_CODE"]] = list(country)
    out["WATER_DEPTH_M"] = out.WATER_DEPTH_M.where(
        out.WATER_DEPTH_M.map(_float).notna() & ~out.FIELD_KEY.isin(QUARANTINED_DEPTHS),
        "",
    )
    out = out.merge(confirmation(links, out.FIELD_KEY), on="FIELD_KEY", how="left")
    return out.fillna("")[FIELD_COLUMNS]


def _positive(series: pd.Series) -> pd.Series:
    """Keep the indices of positive finite CSV or real scalar depths only."""
    return series.map(_float).dropna().astype(float)


def regulator_depths(
    sodir_facilities: pd.DataFrame,
    sodir_wellbores: pd.DataFrame,
    sands: pd.DataFrame,
) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
    """Read Sodir and Atlas export frames with text IDs and optional depth columns.

    Ignore missing, non-real or nonpositive depths before taking any median.
    Atlas WDEP is in feet. All three output maps are in metres.
    """
    maps = []
    for frame, key, column, flag, required in (
        (
            sodir_facilities,
            "fclBelongsToS",
            "fclWaterDepth",
            "fclBelongsToKind",
            "FIELD",
        ),
        (
            sodir_wellbores,
            "dscNpdidDiscovery",
            "wlbWaterDepth",
            "wlbDiscoveryWellbore",
            "YES",
        ),
        (sands, "BOEM_FIELD", "WDEP", None, None),
    ):
        if column not in frame:
            maps.append({})
            continue
        rows = frame if flag is None else frame[frame[flag] == required]
        ids = rows[key]
        if column == "WDEP":
            valid = ids.map(_has_text) & ids.astype(str).str.fullmatch(BOEM_CODE)
        else:
            valid = ids.map(_has_text) | ids.map(pd.api.types.is_integer)
            valid &= ids.astype(str).str.fullmatch(r"[1-9][0-9]*")
        values = _positive(rows.loc[valid, column])
        medians = values.groupby(ids.astype(str)).median()
        if column == "WDEP":
            medians *= FT_TO_M
        maps.append(medians.to_dict())
    return maps[0], maps[1], maps[2]


def depth_check(
    table: pd.DataFrame,
    depths: tuple[dict[str, float], dict[str, float], dict[str, float]],
    retrieved: str,
) -> pd.DataFrame:
    """Compare confirmed CSV rows with three text-keyed maps on an ISO retrieval day.

    Both sides must pass the loader's positive finite depth check.
    """
    require(_has_text(retrieved), "missing retrieval date")
    validate_date({"precision": "day", "event_date": retrieved})
    by_field, by_discovery, by_code = depths
    rows = []
    for row in table.itertuples(index=False):
        cat = _float(getattr(row, "WATER_DEPTH_M", None))
        if cat is None or row.CONFIRMATION != "confirmed":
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
                value
                for i in ids.split(";")
                if i and (value := _float(lookup.get(i))) is not None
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


def validate(fields: pd.DataFrame) -> None:
    """Require nonempty rows with unique printable keys, snapshot and project URLs."""
    require(
        isinstance(fields, pd.DataFrame) and not fields.empty, "expected field rows"
    )
    require(
        {"FIELD_KEY", "SNAPSHOT_DATE", "SOURCE_URL"} <= set(fields),
        "missing field provenance",
    )
    require(
        all(_has_text(v) and v.isprintable() for v in fields.FIELD_KEY)
        and fields.FIELD_KEY.is_unique,
        "missing or duplicate FIELD_KEY",
    )
    require(
        fields.SNAPSHOT_DATE.map(_has_text).all()
        and fields.SNAPSHOT_DATE.eq(SNAPSHOT).all(),
        f"expected snapshot {SNAPSHOT}",
    )
    require(
        fields.SOURCE_URL.map(_has_text).all()
        and fields.SOURCE_URL.str.fullmatch(
            re.escape(SOURCE_PREFIX) + r"data/Project\.aspx\?project_id=[1-9][0-9]*"
        ).all(),
        f"every row must cite {SOURCE_PREFIX}",
    )


def main(argv: list[str] | None = None) -> int:
    """Accept nonblank CLI strings without NULs, or None for process arguments."""
    require(
        argv is None
        or (
            isinstance(argv, list)
            and all(_has_text(arg) and "\x00" not in arg for arg in argv)
        ),
        "expected CLI arguments",
    )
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
    validate(fields)
    depths = regulator_depths(
        _read(args.sodir_facilities, encoding="utf-8-sig"),
        _read(args.sodir_wellbores, encoding="utf-8-sig"),
        _read(args.atlas_sands, usecols=["BOEM_FIELD", "WDEP"]),
    )
    check = depth_check(fields, depths, args.retrieved)
    args.out.mkdir(parents=True, exist_ok=True)
    fields.to_csv(args.out / "world_fields_2014.csv", index=False, lineterminator="\n")
    check.to_csv(
        args.out / "world_fields_2014_depth_check.csv",
        index=False,
        lineterminator="\n",
    )
    within = (check.WITHIN_5_PCT == "Y").sum()
    print(
        f"fields={len(fields)} with_depth={(fields.WATER_DEPTH_M != '').sum()} "
        + " ".join(
            f"{s}={(fields.CONFIRMATION == s).sum()}" for s in CONFIRMATION_ORDER
        )
        + f" depth_checked={len(check)} within_5_pct={within}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
