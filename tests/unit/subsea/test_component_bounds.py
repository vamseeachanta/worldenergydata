"""Curated subsea component rows must be sourced and physically possible (#2343).

Bound: a rigid jumper's pressure rating must be below the pressure at which the
stated pipe wall yields, 2 x SMYS x wall / OD (hoop force balance), with SMYS
read from the API 5L grade name (X-52 = 52,000 psi). Hand check: 8.625 in x
0.625 in X-60 gives 2 x 60,000 x 0.625 / 8.625 = 8,696 psi, so a 10,000 psi
rating is impossible.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SUBSEA = ROOT / "data" / "modules" / "subsea"
CURATED = SUBSEA / "curated"
JUMPERS = "rigid_jumper_specs"
MOORING = "mooring_components"

REMOVED = {
    "RJ-08-NOV-10K",
    "RJ-08-HYD-15K",
    "RJ-10-CAM-5K",
    "RJ-10-NOV-10K",
    "RJ-10-HYD-15K",
    "RJ-12-CAM-5K",
    "RJ-12-NOV-10K",
    "RJ-12-HYD-15K",
    "RJ-08-CAM-10K",
    "RJ-10-CAM-10K",
    "MC-AN-VLA-15",
    "MC-AN-SEPLA-20",
    # Below the yield bound, but no public document gives the rating.
    "RJ-06-CAM-5K",
    "RJ-06-CAM-10K",
    "RJ-08-CAM-5K",
    "RJ-06-NOV-5K",
    # No public source for the rope and connector break loads.
    "MC-WR-6S-76",
    "MC-WR-6S-89",
    "MC-WR-6S-102",
    "MC-PR-160",
    "MC-PR-200",
    "MC-CON-H-LINK",
    # Replaced by rows from the class formula, under new ids.
    "MC-CH-R3-84",
    "MC-CH-R3-100",
    "MC-CH-R4-84",
    "MC-CH-R4-100",
    "MC-CH-R4-120",
    "MC-CH-R5-84",
}


def _rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _yield_pressure_psi(row: dict) -> float:
    smys_psi = float(re.search(r"(\d+)", row["MATERIAL_GRADE"]).group(1)) * 1000
    return 2 * smys_psi * float(row["WALL_THICKNESS_IN"]) / float(row["OD_IN"])


def test_yield_pressure_hand_check():
    row = {"MATERIAL_GRADE": "X-60", "WALL_THICKNESS_IN": "0.625", "OD_IN": "8.625"}
    assert _yield_pressure_psi(row) == pytest.approx(8695.65, abs=0.01)


def test_no_kept_jumper_rating_reaches_yield_pressure():
    for row in _rows(CURATED / f"{JUMPERS}.csv"):
        assert float(row["PRESSURE_RATING_PSI"]) < _yield_pressure_psi(row), row[
            "COMPONENT_ID"
        ]


@pytest.mark.parametrize("name", [JUMPERS, MOORING])
def test_curated_rows_cite_a_document_address(name):
    for row in _rows(CURATED / f"{name}.csv"):
        assert re.search(r"https?://", row["DATA_SOURCE"]), row["COMPONENT_ID"]


def test_curated_mooring_holds_only_chain():
    """Anchors, ropes and connectors have no public source for a rating."""
    types = {row["COMPONENT_TYPE"] for row in _rows(CURATED / f"{MOORING}.csv")}
    assert types == {"chain"}


def test_withdrawn_rows_stay_out_and_the_unverified_folder_is_gone():
    held = {
        row["COMPONENT_ID"]
        for name in (JUMPERS, MOORING)
        for row in _rows(CURATED / f"{name}.csv")
    }
    assert len(REMOVED) == 28
    assert not held & REMOVED
    assert not (SUBSEA / "unverified").exists()


def test_dataset_card_names_every_withdrawn_row():
    card = (SUBSEA / "README.md").read_text(encoding="utf-8")
    assert not [name for name in REMOVED if f"`{name}`" not in card]
