"""Generic termination and keel joints (issue #698, scope 2).

API Spec 16Q (2nd edition, April 2017) names both joints. A termination joint
redirects flow for one or more external lines (it ends the booster line at
the bottom of the string, or turns the choke, kill and auxiliary lines at the
top). A keel joint is a riser joint built to take contact with the bottom of
the moonpool. The catalog holds one generic row of each for 21 in and
18-3/4 in risers. No public spec sheet is cited yet, so every numeric field
stays blank rather than carry an unsourced value.
"""

import pandas as pd
import pytest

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
    assert row["DATA_SOURCE"] == "API Spec 16Q"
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
