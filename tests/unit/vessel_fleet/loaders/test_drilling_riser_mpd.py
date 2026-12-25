"""Generic MPD rotating control devices in the riser catalog (issue #698, scope 2).

The rows give stack-up assemblies a stable COMPONENT_ID for a riser-integrated
rotating control device (RCD). No public spec sheet is cited yet, so every
numeric field stays blank rather than carry an unsourced value.
"""

import pandas as pd
import pytest

from worldenergydata.vessel_fleet.loaders.drilling_riser_loader import (
    VALID_COMPONENT_TYPES,
    DrillingRiserLoader,
)

RCD_IDS = {"MPD-RCD-21": "21in", "MPD-RCD-18.75": "18-3/4in"}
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
    "STROKE_FT",
]


@pytest.fixture(scope="module")
def catalog():
    return DrillingRiserLoader().load().set_index("COMPONENT_ID")


def test_rcd_is_a_known_component_type():
    assert "rcd" in VALID_COMPONENT_TYPES


@pytest.mark.parametrize("component_id", sorted(RCD_IDS))
def test_rcd_rows_are_generic_and_unsized(catalog, component_id):
    row = catalog.loc[component_id]
    assert row["COMPONENT_TYPE"] == "rcd"
    assert pd.isna(row["MANUFACTURER"])
    assert RCD_IDS[component_id] in row["MODEL"]
    assert row["DATA_SOURCE"] == "API Spec 16RCD"
    for column in NUMERIC_COLUMNS:
        assert pd.isna(row[column]), column


def test_get_by_type_returns_only_the_rcds():
    rcds = DrillingRiserLoader().get_by_type("rcd")
    assert set(rcds["COMPONENT_ID"]) == set(RCD_IDS)


def test_rcds_stay_out_of_joint_and_pressure_queries():
    loader = DrillingRiserLoader()
    assert not loader.get_riser_joints()["COMPONENT_ID"].isin(RCD_IDS).any()
    rated = loader.filter_by_pressure_rating(0)
    assert not rated["COMPONENT_ID"].isin(RCD_IDS).any()
