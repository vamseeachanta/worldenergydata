"""All-fields Lower Tertiary economics: portfolio + by-field/block/well, public basis.

Inputs are public BSEE OGOR-A production, the committed WTI snapshot, our WAR
drilling and completion day counts, and the fields engine's stated default
assumptions. See ``worldenergydata.lower_tertiary.public_economics`` for the
method. These are screening figures on default costs, not any operator's.

Usage::

    python scripts/all_fields_economics.py --raw-dir DIR

where ``DIR`` holds the unzipped ``ogora<YEAR>delimit.txt`` files from
https://www.data.bsee.gov/Production/Files/ogora<YEAR>delimit.zip. Writes
``reports/lower_tertiary/data/all_fields_economics.json``.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import yaml

from worldenergydata.lower_tertiary import public_economics as pe

REPO = Path(__file__).resolve().parents[1]
REGISTRY = REPO / "config/ong_field_development/fields_registry.yml"
OUT = REPO / "reports/lower_tertiary/data/all_fields_economics.json"
START_YEAR, END_YEAR = 2000, 2025
END = pd.Timestamp(f"{END_YEAR}-12-01")


def build(raw_dir: Path) -> dict:
    registry = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["fields"]
    leases = {str(x).upper() for reg in registry.values() for x in reg["leases"]}
    ogor = pe.load_ogor(raw_dir, leases, START_YEAR, END_YEAR)
    wti = pe.load_wti()
    war = pe.load_war_days()

    portfolio, by_field = [], {}
    for fid, reg in registry.items():
        res = pe.field_economics(reg, ogor, wti, war.get(fid, []), end=END)
        f = res["field"]
        portfolio.append({
            "field": reg["field_nickname"], "id": fid, "dev_system": reg["dev_system"],
            "status": reg["status"], "first_oil": reg.get("first_oil"),
            "oil_bbl": f["oil_bbl"], "revenue_usd": f["revenue_usd"],
            "capex_usd": f["capex_usd"], "dnc_usd": f["dnc_usd"],
            "facilities_usd": f["facilities_usd"], "npv_usd": f["npv_usd"],
            "mirr_annual": f["mirr_annual"], "net_cashflow_usd": f["net_cashflow_usd"],
            "producers": f["producers"], "wellbores": f["wellbores"],
            "rig_days": f["rig_days"], "basis": res["basis"],
            "public_metadata": reg.get("public_metadata", {}),
        })
        if res["by_well"]:
            by_field[fid] = {"field": reg["field_nickname"], "by_block": res["by_block"],
                             "by_well": res["by_well"], "n_blocks": len(res["by_block"]),
                             "n_wells": len(res["by_well"])}
    return {
        "portfolio": portfolio, "by_field": by_field,
        "meta": {
            "discount_rate": portfolio[0]["basis"]["discount_rate_annual"] if portfolio else None,
            "data_through": END.strftime("%Y-%m"),
            "vintage": f"Public basis (through {END.strftime('%Y-%m')})",
            "basis": ("Public inputs and stated defaults: BSEE OGOR-A production, "
                      "data/wti-monthly.csv, BSEE WAR day counts "
                      "(reports/lower_tertiary/data/lt_war_dc_days.csv), and the fields "
                      "engine's default assumptions (source-note-v2). Screening figures, "
                      "not operator costs."),
            "method": "worldenergydata.lower_tertiary.public_economics",
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raw-dir", required=True, type=Path)
    args = ap.parse_args(argv)
    out = build(args.raw_dir)
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"{'field':16}{'dev':10}{'oil MMb':>9}{'rev $B':>8}{'capex $B':>9}{'NPV10 $M':>10}{'bores':>6}")
    for r in sorted(out["portfolio"], key=lambda x: x["npv_usd"] or 0, reverse=True):
        print(f"{r['field']:16}{r['dev_system']:10}{(r['oil_bbl'] or 0)/1e6:9.1f}"
              f"{(r['revenue_usd'] or 0)/1e9:8.2f}{(r['capex_usd'] or 0)/1e9:9.2f}"
              f"{(r['npv_usd'] or 0)/1e6:10.0f}{r['wellbores']:6}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
