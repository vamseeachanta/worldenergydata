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
UNVERIFIED = SUBSEA / "unverified"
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
}


def _rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _yield_pressure_psi(row: dict) -> float:
    smys_psi = float(re.search(r"(\d+)", row["MATERIAL_GRADE"]).group(1)) * 1000
    return 2 * smys_psi * float(row["WALL_THICKNESS_IN"]) / float(row["OD_IN"])


def _all_rows():
    for folder, suffix in ((CURATED, ""), (UNVERIFIED, "_UNVERIFIED")):
        for name in (JUMPERS, MOORING):
            for row in _rows(folder / f"{name}{suffix}.csv"):
                yield folder.name, name, row


def test_yield_pressure_hand_check():
    row = {"MATERIAL_GRADE": "X-60", "WALL_THICKNESS_IN": "0.625", "OD_IN": "8.625"}
    assert _yield_pressure_psi(row) == pytest.approx(8695.65, abs=0.01)


@pytest.mark.parametrize(
    "path", [CURATED / f"{JUMPERS}.csv", UNVERIFIED / f"{JUMPERS}_UNVERIFIED.csv"]
)
def test_no_kept_jumper_rating_reaches_yield_pressure(path):
    for row in _rows(path):
        assert float(row["PRESSURE_RATING_PSI"]) < _yield_pressure_psi(row), row[
            "COMPONENT_ID"
        ]


@pytest.mark.parametrize("name", [JUMPERS, MOORING])
def test_curated_rows_cite_a_document_address(name):
    for row in _rows(CURATED / f"{name}.csv"):
        assert re.search(r"https?://", row["DATA_SOURCE"]), row["COMPONENT_ID"]


def test_curated_mooring_has_no_anchor_mass_in_size_column():
    for row in _rows(CURATED / f"{MOORING}.csv"):
        assert row["COMPONENT_TYPE"] != "anchor", row["COMPONENT_ID"]


@pytest.mark.parametrize("name", [JUMPERS, MOORING])
def test_every_unverified_row_says_why(name):
    rows = _rows(UNVERIFIED / f"{name}_UNVERIFIED.csv")
    assert rows
    for row in rows:
        assert row["UNVERIFIED_REASON"].strip(), row["COMPONENT_ID"]


def test_rows_that_cannot_be_true_are_gone():
    seen = {row["COMPONENT_ID"] for _, _, row in _all_rows()}
    assert not seen & REMOVED


def test_counts_kept_moved_removed():
    curated = sum(1 for folder, _, _ in _all_rows() if folder == "curated")
    moved = sum(1 for folder, _, _ in _all_rows() if folder == "unverified")
    assert (curated, moved, len(REMOVED)) == (0, 16, 12)


def test_no_code_reads_the_unverified_folder():
    pattern = re.compile(
        r"_UNVERIFIED\.csv|subsea/unverified|\"subsea\"\s*/\s*\"unverified\""
    )
    for top in ("src", "packages", "scripts"):
        for path in (ROOT / top).rglob("*.py"):
            text = path.read_text(encoding="utf-8", errors="replace")
            assert not pattern.search(text), path.relative_to(ROOT)
