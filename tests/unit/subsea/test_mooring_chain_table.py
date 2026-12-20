"""The curated chain table against IACS UR W22 Rev.6 Table 5 (#2343).

Expected loads are worked by hand from load = c d^2 (44 - 0.08 d), d in mm:

* R4 studless 84 mm: 84^2 = 7,056; 44 - 6.72 = 37.28; product 263,047.68.
  Break 0.0274 x 263,047.68 = 7,207.5 kN. Proof 0.0192 x ... = 5,050.5 kN.
* R3 stud-link 100 mm: 10,000 x 36 = 360,000. Break 0.0223 x ... = 8,028 kN.
  Proof 0.0148 x ... = 5,328 kN. Mass 0.0219 x 10,000 = 219.0 kg/m.
* R5 studless 120 mm: 14,400 x 34.4 = 495,360. Break 0.0320 x ... = 15,851.5 kN.
  Proof 0.0223 x ... = 11,046.5 kN.
* R3S stud-link 50 mm: 2,500 x 40 = 100,000. Break 2,490 kN, proof 1,800 kN,
  mass 54.75 kg/m.
* R4S stud-link 200 mm: 40,000 x 28 = 1,120,000. Break 34,048 kN, proof
  26,880 kN, mass 876.0 kg/m.
* R5 stud-link 150 mm: 22,500 x 32 = 720,000. Break 23,040 kN, proof 18,072 kN,
  mass 492.75 kg/m.
"""

from __future__ import annotations

import csv
import importlib.util
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
TABLE = ROOT / "data/modules/subsea/curated/mooring_components.csv"

# Minimum tensile strength, N/mm2: UR W22 Rev.6 Table 3.
TENSILE = {"R3": 690, "R3S": 770, "R4": 860, "R4S": 960, "R5": 1000}

# Stud-link mass in kg/m printed, to the nearest kg, in a second public source:
# Lloyd's Register, Rules for the Manufacture, Testing and Certification of
# Materials, July 2022, Chapter 10, Table 10.3.6 (a sample of its rows).
LR_MASS = {50: 55, 75: 123, 100: 219, 120: 315, 155: 526, 185: 750, 222: 1079}


def _rows() -> dict[str, dict]:
    with TABLE.open(newline="", encoding="utf-8") as stream:
        return {row["COMPONENT_ID"]: row for row in csv.DictReader(stream)}


@pytest.mark.parametrize(
    ("component_id", "mbl", "proof", "mass"),
    [
        ("MC-CH-R4-SL-84", 7207.5, 5050.5, None),
        ("MC-CH-R3-ST-100", 8028, 5328, 219.0),
        ("MC-CH-R5-SL-120", 15851.5, 11046.5, None),
        ("MC-CH-R3S-ST-50", 2490, 1800, 54.75),
        ("MC-CH-R4S-ST-200", 34048, 26880, 876.0),
        ("MC-CH-R5-ST-150", 23040, 18072, 492.75),
    ],
)
def test_rows_match_the_hand_calculation(component_id, mbl, proof, mass):
    row = _rows()[component_id]
    assert float(row["MBL_KN"]) == pytest.approx(mbl, abs=0.51)
    assert float(row["PROOF_LOAD_KN"]) == pytest.approx(proof, abs=0.51)
    if mass is None:
        assert row["WEIGHT_KG_PER_M"] == ""
    else:
        assert float(row["WEIGHT_KG_PER_M"]) == pytest.approx(mass, abs=0.051)


def test_stud_link_mass_matches_a_second_public_source():
    rows = _rows()
    for d, mass in LR_MASS.items():
        held = float(rows[f"MC-CH-R3-ST-{d}"]["WEIGHT_KG_PER_M"])
        assert held == pytest.approx(mass, abs=0.55), d


def test_break_load_is_physically_possible():
    """Mean stress over the two bars at break stays below the tensile strength."""
    for row in _rows().values():
        area_mm2 = 2 * math.pi / 4 * float(row["SIZE_MM"]) ** 2
        stress = float(row["MBL_KN"]) * 1000 / area_mm2
        assert 0 < stress < TENSILE[row["GRADE"]], row["COMPONENT_ID"]
        assert 0 < float(row["PROOF_LOAD_KN"]) < float(row["MBL_KN"])


def test_every_row_states_formula_source_and_that_it_is_calculated():
    for row in _rows().values():
        assert "IACS UR W22 Rev.6" in row["DATA_SOURCE"]
        assert "Table 5, page 18" in row["DATA_SOURCE"]
        assert "https://" in row["DATA_SOURCE"]
        assert "retrieved 2026-12-19" in row["DATA_SOURCE"]
        assert row["MBL_FORMULA"] and row["PROOF_FORMULA"]
        assert "not a manufacturer rating" in row["NOTES"]
        assert row["MANUFACTURER"] == ""
        studless = row["LINK_TYPE"] == "studless"
        assert studless == (row["WEIGHT_KG_PER_M"] == "")
        assert studless == (row["WEIGHT_FORMULA"] == "")


def _load(relative: str):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_held_table_is_what_the_builder_writes():
    builder = _load("scripts/build_mooring_chain_table.py")
    assert TABLE.read_text(encoding="utf-8") == builder.render()


def test_mooring_demo_uses_the_named_chain_not_the_largest():
    demo = _load("scripts/demo/_mooring_live.py")
    assert demo.pick_chain_component()["COMPONENT_ID"] == "MC-CH-R4-SL-120"
