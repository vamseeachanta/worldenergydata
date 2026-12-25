"""Per-bore drilling data for ALL Lower Tertiary fields (generalizes extract_julia_well_data).

Reads our BSEE WAR day counts (``reports/lower_tertiary/data/lt_war_dc_days.csv``,
built by ``scripts/lower_tertiary/build_lt_war_dc_days.py``), groups bores by field
and marks producing bores using the producing APIs in all_fields_economics.json.
D&C cost is WAR rig days x the fields engine's default MODU day rate for the
field's development system. A phase with no WAR-coded week stays null.
Writes reports/lower_tertiary/data/all_fields_wells.json.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from worldenergydata.bsee.analysis.drilling_intensity import below_mudline_days_per_10k
from worldenergydata.lower_tertiary import public_economics as pe

REPO = Path(__file__).resolve().parents[1]
REG = yaml.safe_load((REPO / "config/ong_field_development/fields_registry.yml").read_text())["fields"]
ECON = json.loads((REPO / "reports/lower_tertiary/data/all_fields_economics.json").read_text())["by_field"]
WAR = pe.load_war_days()


def _num(value):
    return float(value) if value not in (None, "") else None


out = {}
for fid, reg in REG.items():
    rows = WAR.get(fid, [])
    if not rows:
        continue
    wd = float(reg.get("water_depth_ft") or 0)
    basis = pe.basis_for(reg.get("dev_system"))
    prod_apis = set(ECON.get(fid, {}).get("by_well", {}).keys())
    wells = []
    for r in rows:
        drill, comp = _num(r["drilling_days"]), _num(r["completion_days"])
        md, tvd = _num(r["md_ft"]), _num(r["tvd_ft"])
        wells.append({
            "api": r["api12"], "well_name": r["well_name"],
            "spud": r["spud"] or None, "td": r["td"] or None,
            "drilling_days": drill, "completion_days": comp,
            "rig_days": pe.bore_rig_days(r),
            "md_ft": md, "tvd_ft": tvd,
            "horiz_disp_ft": (
                round((max(md ** 2 - tvd ** 2, 0.0)) ** 0.5, 0)
                if md is not None and tvd is not None
                else None
            ),
            "days_per_10k_ft": (below_mudline_days_per_10k(drill, md, wd)
                                if drill is not None else None),
            "days_status": r["days_status"],
            "producing": r["api12"] in prod_apis,
        })
    wells.sort(key=lambda w: (w["spud"] or "9999", w["api"]))
    rig_days = sum(w["rig_days"] for w in wells)
    out[fid] = {
        "field": reg["field_nickname"], "dev_system": reg.get("dev_system"),
        "water_depth_ft": wd, "wellbores": len(wells),
        "producers": sum(w["producing"] for w in wells),
        "total_rig_days": rig_days,
        "rig_rate_usd_per_day": basis.rig_rate_per_day,
        "dnc_cost_usd": rig_days * basis.rig_rate_per_day,
        "days_source": "reports/lower_tertiary/data/lt_war_dc_days.csv (BSEE WAR)",
        "campaign_start": min((w["spud"] for w in wells if w["spud"]), default=None),
        "campaign_end": max((w["td"] for w in wells if w["td"]), default=None),
        "wells": wells,
    }

(REPO / "reports/lower_tertiary/data/all_fields_wells.json").write_text(json.dumps(out, indent=2) + "\n")
print(f"Wrote drilling data for {len(out)} fields")
for fid, d in out.items():
    print(f"  {d['field']:16} bores={d['wellbores']:3} prod={d['producers']:3} rig_days={d['total_rig_days']:6.0f} "
          f"campaign={d['campaign_start']}..{d['campaign_end']}")
