#!/usr/bin/env python3
"""Per-bore drilling and completion days for the Lower Tertiary fields, from BSEE WAR.

Every input is public BSEE data, downloaded by the user:

* ``BoreholeRawData.zip`` -> ``mv_boreholes_all.txt`` (population, spud, TD, depths)
* ``eWellWARRawData.zip`` -> ``mv_war_main.txt`` and ``mv_war_main_prop.txt``
  (weekly Well Activity Reports and their activity codes)

Both are published at https://www.data.bsee.gov/Main/RawData.aspx.

Population: every borehole whose surface lease is one of the field's leases in
``config/ong_field_development/fields_registry.yml``. Days: the repository's own
WAR rig-day counter, ``worldenergydata.bsee.analysis.war_rig_days.rig_days_by_bore``
on its default ``BASIS_DRL_COM`` basis. A bore with no WAR week coded to a phase
gets an empty value, never a zero.

Usage::

    python scripts/lower_tertiary/build_lt_war_dc_days.py --raw-dir DIR

where ``DIR`` holds the unzipped ``BoreholeRawData/`` and ``eWellWARRawData/``
folders. Writes ``reports/lower_tertiary/data/lt_war_dc_days.csv``.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import pandas as pd
import yaml

from worldenergydata.bsee.analysis.war_rig_days import BASIS_DRL_COM, rig_days_by_bore

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "config/ong_field_development/fields_registry.yml"
OUT = REPO / "reports/lower_tertiary/data/lt_war_dc_days.csv"

COLUMNS = [
    "field_id",
    "surf_lease",
    "api12",
    "well_name",
    "spud",
    "td",
    "drilling_days",
    "completion_days",
    "md_ft",
    "tvd_ft",
    "days_status",
]


def _date(value) -> str:
    ts = pd.to_datetime(value, errors="coerce", format="mixed")
    return ts.strftime("%Y-%m-%d") if pd.notna(ts) else ""


def _number(value) -> str:
    v = pd.to_numeric(value, errors="coerce")
    return "" if pd.isna(v) else f"{float(v):g}"


def field_leases(registry_path: Path = REGISTRY) -> dict[str, set[str]]:
    """Field id -> upper-case surface leases, from the public field registry."""
    fields = yaml.safe_load(registry_path.read_text(encoding="utf-8"))["fields"]
    return {fid: {str(x).strip().upper() for x in reg["leases"]} for fid, reg in fields.items()}


def build_rows(boreholes: pd.DataFrame, war_main: pd.DataFrame, war_prop: pd.DataFrame,
               leases: dict[str, set[str]]) -> list[dict]:
    """One row per (field, bore) with WAR drilling and completion days."""
    lease_to_field = {lease: fid for fid, ls in leases.items() for lease in ls}
    bh = boreholes.copy()
    bh["surf_lease"] = bh["SURF_LEASE_NUMBER"].astype(str).str.strip().str.upper()
    bh = bh[bh["surf_lease"].isin(lease_to_field)]
    bh = bh.assign(api12=bh["API_WELL_NUMBER"].astype(str).str.strip())
    population = sorted(bh["api12"].unique())

    war = war_main[war_main["API_WELL_NUMBER"].astype(str).str.strip().isin(population)]
    joined = war.merge(war_prop[["SN_WAR", "WELL_ACTIVITY_CD"]], on="SN_WAR", how="left")
    days = rig_days_by_bore(joined, basis=BASIS_DRL_COM, population=population)
    days = days.set_index("api12")

    rows = []
    for rec in bh.sort_values(["surf_lease", "api12"]).itertuples(index=False):
        d = days.loc[rec.api12] if rec.api12 in days.index else None

        def day(col):
            if d is None:
                return ""
            v = d[col]
            return "" if pd.isna(v) else str(int(v))

        rows.append({
            "field_id": lease_to_field[rec.surf_lease],
            "surf_lease": rec.surf_lease,
            "api12": rec.api12,
            "well_name": str(rec.WELL_NAME).strip(),
            "spud": _date(rec.WELL_SPUD_DATE),
            "td": _date(rec.TOTAL_DEPTH_DATE),
            "drilling_days": day("drilling_days"),
            "completion_days": day("completion_days"),
            "md_ft": _number(rec.BH_TOTAL_MD),
            "tvd_ft": _number(rec.WELL_BORE_TVD),
            "days_status": "" if d is None else str(d["days_status"]),
        })
    rows.sort(key=lambda r: (r["field_id"], r["spud"] or "9999", r["api12"]))
    return rows


def write_rows(rows: list[dict], out: Path = OUT) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raw-dir", required=True, type=Path,
                    help="folder with unzipped BoreholeRawData/ and eWellWARRawData/")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    read = dict(dtype=str, encoding="latin-1", keep_default_na=False)
    boreholes = pd.read_csv(args.raw_dir / "BoreholeRawData/mv_boreholes_all.txt", **read)
    war_main = pd.read_csv(
        args.raw_dir / "eWellWARRawData/mv_war_main.txt",
        usecols=["SN_WAR", "WAR_START_DT", "WAR_END_DT", "API_WELL_NUMBER"], **read)
    war_prop = pd.read_csv(
        args.raw_dir / "eWellWARRawData/mv_war_main_prop.txt",
        usecols=["SN_WAR", "WELL_ACTIVITY_CD"], **read)
    rows = build_rows(boreholes, war_main, war_prop, field_leases())
    write_rows(rows, args.out)
    print(f"wrote {len(rows)} bores to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
