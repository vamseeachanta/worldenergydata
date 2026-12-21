#!/usr/bin/env python3
# ABOUTME: Live-wires the riser grounded-card engineering panel to a real digitalmodel run (#771).
# ABOUTME: Runs digitalmodel.riser_fatigue as a SUBPROCESS in its own venv — the #768 pattern, per asset.

"""Produce the riser grounded-card's engineering panel from a LIVE digitalmodel run.

Second live arc of the engineering↔asset circle (#764), generalising the mooring
bridge (#768) to the riser asset. digitalmodel is NOT a worldenergydata dependency,
so the result crosses the repo boundary as data: we run
``digitalmodel.riser_fatigue.workflow.router`` via a subprocess in digitalmodel's own
venv and read back its summary CSV.

The riser *section* (OD / WT) and the wave+VIV scatter are a representative SCR spec
(labelled illustrative in the card ``basis``) — worldenergydata's field registers carry
riser *counts*, not per-riser stress histograms. The solver, DNV S-N curve, Miner damage
and fatigue life are all live digitalmodel.

The detail is the root of a girth weld made from the outside only, the usual riser weld.
DNV-RP-C203 (October 2011) Sec.2.10.1 and Table 2-4 put it in class F1 when the wall
offset is at most min(0.15 t, 3 mm); a larger offset is class F3. The curve is Table 2-2,
seawater with cathodic protection: log a = 11.299, m = 3 up to 1e6 cycles, then
log a = 14.832, m = 5. The first card (825 years) came from a digitalmodel that held the
first slope up to 1e7 cycles; its pull request 2192 corrected that.
"""

from __future__ import annotations

import csv
import glob
import os
import subprocess
import tempfile
from pathlib import Path

import yaml

from worldenergydata.hse.grounding_card import AnalysisSummary

REPO = Path(__file__).resolve().parents[2]
DM_ROOT = Path(os.environ.get("DIGITALMODEL_ROOT", REPO.parent / "digitalmodel"))
DM_PY = DM_ROOT / ".venv/bin/python"

DESIGN_LIFE_YEARS = 25.0
DFF = 10.0  # DNV-OS-F201 riser; required life = design life x DFF
SN_CURVE = {
    "curve": "F1",
    "environment": "seawater_cp",
    "basis": (
        "DNV-RP-C203 (October 2011) Sec.2.10.1 and Table 2-4: root of a girth weld made "
        "from the outside only, wall offset at most min(0.15 t, 3 mm), is class F1; "
        "curve from Table 2-2, seawater with cathodic protection"
    ),
}

# Representative steel catenary riser (SCR) in the touchdown zone — 10.75" x 22 mm
# API 5L X65, with an illustrative long-term wave stress histogram + a VIV case.
_SEGMENT = {
    "id": "SCR touchdown zone",
    "material": "API 5L X65",
    "outer_diameter_mm": 273.0,
    "wall_thickness_mm": 22.0,
    "wave": {
        "stress_ranges_MPa": [4.0, 8.0, 13.0, 20.0],
        "cycles": [1.2e7, 1.5e6, 6.0e4, 1.0e3],
        "scf": 1.15,
        "histogram_period_years": 1.0,
        "histogram_basis": {
            "period_years": 1.0,
            "evidence": "Illustrative cycle counts for one year, not a measurement",
        },
    },
    "viv_cases": [
        {"stress_range_MPa": 6.0, "frequency_hz": 0.2, "exposure_fraction": 0.05},
    ],
}


def build_cfg(out_dir: Path) -> dict:
    return {
        "basename": "riser_fatigue",
        "riser_fatigue": {
            "design_life_years": DESIGN_LIFE_YEARS,
            "dff": DFF,
            "sn_curve": dict(SN_CURVE),
            "output_dir": str(out_dir),
            "segments": [_SEGMENT],
        },
    }


def run_dm_riser_fatigue() -> list[dict]:
    if not DM_PY.exists():
        raise RuntimeError(
            f"digitalmodel venv not found at {DM_PY}; set DIGITALMODEL_ROOT"
        )
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        out_dir = td / "out"
        out_dir.mkdir()
        inp = td / "riser_fatigue.yml"
        inp.write_text(yaml.safe_dump(build_cfg(out_dir)))
        subprocess.run(
            [str(DM_PY), "-m", "digitalmodel", str(inp)],
            cwd=str(DM_ROOT),
            check=True,
            capture_output=True,
            timeout=300,
        )
        summ = glob.glob(str(out_dir / "*riser_fatigue*summary*.csv")) or glob.glob(
            str(out_dir / "*summary*.csv")
        )
        if not summ:
            raise RuntimeError("digitalmodel produced no riser_fatigue summary CSV")
        with open(summ[0], newline="") as fh:
            return list(csv.DictReader(fh))


def build_live_analysis() -> AnalysisSummary:
    rows = run_dm_riser_fatigue()
    gov = max(rows, key=lambda r: float(r["total_damage"]))
    life = float(gov["fatigue_life_years"])
    required = DESIGN_LIFE_YEARS * DFF
    rel = "above" if life > required else "equal to" if life == required else "below"
    return AnalysisSummary(
        title="Riser Fatigue — SCR touchdown zone, 10.75″ API 5L X65",
        headline=(
            f"Minimum fatigue life {life:,.0f} yr at the {gov['segment_id']} — "
            f"{rel} the required {required:,.0f} yr "
            f"({DESIGN_LIFE_YEARS:.0f}-yr design life x DFF {DFF:g})."
        ),
        metrics=[
            (f"{life:,.0f} yr", "Min fatigue life"),
            (f"{float(gov['wave_damage']):.4f}", "Wave damage"),
            (f"{float(gov['viv_damage']):.4f}", "VIV damage"),
            (f"{required:,.0f} yr", "Required life"),
        ],
        method=(
            f"Live digitalmodel riser_fatigue — {SN_CURVE['basis']}. Wave-histogram + VIV "
            f"Miner damage, DNV-OS-F201 DFF {DFF:g}"
        ),
        basis=(
            "LIVE digitalmodel riser_fatigue run (subprocess, dm's own venv). Representative "
            "SCR section (273 mm × 22 mm, API 5L X65) + illustrative wave/VIV stress scatter; "
            "field registers carry riser counts, not per-riser stress histograms, so this is "
            "not a verdict on a real riser. The wave stresses carry a factor of 1.15, although "
            "Table 2-4 allows 1.0 for this class. The weld offset is assumed to meet the class "
            "F1 limit. The weld root faces the bore: the in-air curve gives the same life at "
            "these low stresses, but a corrosive fluid needs the free-corrosion curve, which "
            "gives about 64 yr, below the required life. The 825 yr first published here is "
            "withdrawn: it used a curve whose slope changed at 1e7 cycles, not at 1e6 as in "
            "Table 2-2. #771, #2343."
        ),
    )
