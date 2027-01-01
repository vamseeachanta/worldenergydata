"""Generic termination and keel joints (issue #698, scope 2).

The rows cite API RP 16Q (2nd edition, April 2017, with Addendum 1 2023 and
Addendum 2 2024), a recommended practice: API's 2025 catalogue lists RP 16Q
and no Spec 16Q. Its scope is the riser between the upper and lower
flex/ball joints, so both joints may fall within it, but the 16Q clause that
defines them has not been checked. The descriptions below are therefore an
assumed generic description: a termination joint is taken to redirect flow
for one or more external lines, and a keel joint to be a riser joint built
for contact at the moonpool. The catalog holds one generic row of each for
21 in and 18-3/4 in risers. No public spec sheet is cited yet, so every
numeric field stays blank rather than carry an unsourced value, and the
flanged connection is a generic assumption, as on the earlier generic rows.
"""

from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.vessel_fleet.loaders import drilling_riser_loader
from worldenergydata.vessel_fleet.loaders.drilling_riser_loader import (
    VALID_COMPONENT_TYPES,
    DrillingRiserLoader,
)

TERMINATION_IDS = {"TERM-21": "21in", "TERM-18.75": "18-3/4in"}
KEEL_IDS = {"KEEL-21": "21in", "KEEL-18.75": "18-3/4in"}
NEW_ROWS = {
    **{cid: ("termination_joint", size) for cid, size in TERMINATION_IDS.items()},
    **{cid: ("keel_joint", size) for cid, size in KEEL_IDS.items()},
}
ASSUMED_MARK = "assumed generic description; 16Q clause not checked"
CATALOG_CSV = (
    Path(drilling_riser_loader.__file__).resolve().parents[1]
    / "_data"
    / "curated"
    / "drilling_riser_components.csv"
)
REVISION_DOC = (
    Path(drilling_riser_loader.__file__).resolve().parents[4]
    / "docs"
    / "drilling-riser-csv.md"
)
NUMERIC_COLUMNS = [
    "OD_IN",
    "ID_IN",
    "WALL_THICKNESS_IN",
    "LENGTH_FT",
    "WEIGHT_AIR_KIPS",
    "WEIGHT_WATER_KIPS",
    "BUOYANCY_COVERAGE_PCT",
    "BUOYANCY_OD_IN",
    "PRESSURE_RATING_PSI",
    "BORE_SIZE_IN",
    "HEIGHT_FT",
    "MAX_ANGLE_DEG",
    "STIFFNESS_FT_KIP_PER_DEG",
    "STROKE_FT",
    "OUTER_BARREL_LENGTH_FT",
    "INNER_BARREL_LENGTH_FT",
]


@pytest.fixture(scope="module")
def catalog():
    return DrillingRiserLoader().load().set_index("COMPONENT_ID")


@pytest.mark.parametrize("component_type", ["termination_joint", "keel_joint"])
def test_new_types_are_known(component_type):
    assert component_type in VALID_COMPONENT_TYPES


@pytest.mark.parametrize("component_id", sorted(NEW_ROWS))
def test_rows_are_generic_and_unsized(catalog, component_id):
    component_type, size = NEW_ROWS[component_id]
    row = catalog.loc[component_id]
    assert row["COMPONENT_TYPE"] == component_type
    assert pd.isna(row["MANUFACTURER"])
    assert size in row["MODEL"]
    assert row["DATA_SOURCE"] == "API RP 16Q"
    assert ASSUMED_MARK in row["NOTES"]
    assert row["CONNECTION_TYPE"] == "flanged"
    for column in NUMERIC_COLUMNS:
        assert pd.isna(row[column]), column


@pytest.mark.parametrize(
    ("component_type", "expected"),
    [("termination_joint", TERMINATION_IDS), ("keel_joint", KEEL_IDS)],
)
def test_get_by_type_returns_only_that_type(component_type, expected):
    rows = DrillingRiserLoader().get_by_type(component_type)
    assert set(rows["COMPONENT_ID"]) == set(expected)
    assert set(
        DrillingRiserLoader().query(component_type=component_type)["COMPONENT_ID"]
    ) == set(expected)


def test_new_rows_stay_out_of_joint_and_pressure_queries():
    loader = DrillingRiserLoader()
    assert not loader.get_riser_joints()["COMPONENT_ID"].isin(NEW_ROWS).any()
    assert not loader.filter_by_pressure_rating(0)["COMPONENT_ID"].isin(NEW_ROWS).any()
    assert not loader.query(od_in=21.0)["COMPONENT_ID"].isin(NEW_ROWS).any()


def test_existing_ids_are_kept(catalog):
    for kept in ("FJ-INT-21", "MPD-FS-18.75", "RJ-21-75-BARE", "TJ-21-50"):
        assert kept in catalog.index
    assert catalog.index.is_unique
    assert len(catalog) == 55


@pytest.mark.parametrize("path", [CATALOG_CSV, REVISION_DOC], ids=lambda p: p.name)
def test_16q_is_cited_as_a_recommended_practice(path):
    text = path.read_text(encoding="utf-8")
    assert "Spec 16Q" not in text
    assert "API RP 16Q" in text
