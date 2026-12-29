"""Generic intermediate flex joints (issue #698, scope 2).

An intermediate flex joint sits in the riser string between the upper and
lower flex joints, for example near a hull keel. The catalog holds one
generic row for each riser size, typed ``flex_joint`` with
``POSITION == "intermediate"``. No public spec sheet is cited yet, so every
numeric field stays blank rather than carry an unsourced value.
"""

import pandas as pd
import pytest

from worldenergydata.vessel_fleet.loaders.drilling_riser_loader import (
    DrillingRiserLoader,
)
from worldenergydata.vessel_fleet.schemas.drilling_riser import FlexJointSchema

NEW_ROWS = {"FJ-INT-21": "21in", "FJ-INT-18.75": "18-3/4in"}
NUMERIC_COLUMNS = [
    "OD_IN",
    "ID_IN",
    "WALL_THICKNESS_IN",
    "LENGTH_FT",
    "WEIGHT_AIR_KIPS",
    "WEIGHT_WATER_KIPS",
    "PRESSURE_RATING_PSI",
    "BORE_SIZE_IN",
    "HEIGHT_FT",
    "MAX_ANGLE_DEG",
    "STIFFNESS_FT_KIP_PER_DEG",
    "STROKE_FT",
]


@pytest.fixture(scope="module")
def catalog():
    return DrillingRiserLoader().load().set_index("COMPONENT_ID")


@pytest.mark.parametrize("component_id", sorted(NEW_ROWS))
def test_rows_are_generic_intermediate_and_unsized(catalog, component_id):
    row = catalog.loc[component_id]
    assert row["COMPONENT_TYPE"] == "flex_joint"
    assert row["POSITION"] == "intermediate"
    assert pd.isna(row["MANUFACTURER"])
    assert NEW_ROWS[component_id] in row["MODEL"]
    assert row["DATA_SOURCE"] == "API Spec 16F"
    for column in NUMERIC_COLUMNS:
        assert pd.isna(row[column]), column


@pytest.mark.parametrize("component_id", sorted(NEW_ROWS))
def test_rows_validate_against_flex_joint_schema(catalog, component_id):
    row = catalog.loc[component_id]
    record = {
        key: (None if pd.isna(row[key]) else row[key])
        for key in FlexJointSchema.model_fields
        if key in row.index
    }
    schema = FlexJointSchema(COMPONENT_ID=component_id, **record)
    assert schema.POSITION == "intermediate"
    assert schema.MAX_ANGLE_DEG is None


def test_flex_joint_query_returns_each_position_once_per_size():
    fjs = DrillingRiserLoader().get_flex_joints().set_index("COMPONENT_ID")
    for size, ids in {
        "21": ("FJ-UPPER-21", "FJ-INT-21", "FJ-LOWER-21"),
        "18.75": ("FJ-UPPER-18.75", "FJ-INT-18.75", "FJ-LOWER-18.75"),
    }.items():
        assert [fjs.loc[i, "POSITION"] for i in ids] == [
            "upper",
            "intermediate",
            "lower",
        ], size


def test_new_rows_stay_out_of_joint_and_pressure_queries():
    loader = DrillingRiserLoader()
    assert not loader.get_riser_joints()["COMPONENT_ID"].isin(NEW_ROWS).any()
    assert not loader.filter_by_pressure_rating(0)["COMPONENT_ID"].isin(NEW_ROWS).any()


def test_existing_ids_are_kept(catalog):
    for kept in ("FJ-UPPER-21", "FJ-LOWER-18.75", "MPD-FS-21", "RJ-21-75-BARE"):
        assert kept in catalog.index
    assert catalog.index.is_unique
