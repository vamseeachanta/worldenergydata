"""Generic MPD annular isolation devices and flow spools (issue #698, scope 2).

These rows complete the generic MPD riser vocabulary next to the rotating
control devices: an annular isolation device (AID) that holds annular pressure
when the RCD is not sealing, and a flow spool that takes returns out of the
riser below it. No public spec sheet is cited yet, so every numeric field stays
blank rather than carry an unsourced value.
"""

import pandas as pd
import pytest

from worldenergydata.vessel_fleet.loaders.drilling_riser_loader import (
    VALID_COMPONENT_TYPES,
    DrillingRiserLoader,
)

AID_IDS = {"MPD-AID-21": "21in", "MPD-AID-18.75": "18-3/4in"}
FLOW_SPOOL_IDS = {"MPD-FS-21": "21in", "MPD-FS-18.75": "18-3/4in"}
NEW_ROWS = {
    **{cid: ("aid", size) for cid, size in AID_IDS.items()},
    **{cid: ("flow_spool", size) for cid, size in FLOW_SPOOL_IDS.items()},
}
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


@pytest.mark.parametrize("component_type", ["aid", "flow_spool"])
def test_new_types_are_known(component_type):
    assert component_type in VALID_COMPONENT_TYPES


@pytest.mark.parametrize("component_id", sorted(NEW_ROWS))
def test_rows_are_generic_and_unsized(catalog, component_id):
    component_type, size = NEW_ROWS[component_id]
    row = catalog.loc[component_id]
    assert row["COMPONENT_TYPE"] == component_type
    assert pd.isna(row["MANUFACTURER"])
    assert size in row["MODEL"]
    assert row["DATA_SOURCE"] == "API RP 92S"
    for column in NUMERIC_COLUMNS:
        assert pd.isna(row[column]), column


@pytest.mark.parametrize(
    ("component_type", "expected"),
    [("aid", AID_IDS), ("flow_spool", FLOW_SPOOL_IDS)],
)
def test_get_by_type_returns_only_that_type(component_type, expected):
    rows = DrillingRiserLoader().get_by_type(component_type)
    assert set(rows["COMPONENT_ID"]) == set(expected)


def test_new_rows_stay_out_of_joint_and_pressure_queries():
    loader = DrillingRiserLoader()
    assert not loader.get_riser_joints()["COMPONENT_ID"].isin(NEW_ROWS).any()
    assert not loader.filter_by_pressure_rating(0)["COMPONENT_ID"].isin(NEW_ROWS).any()


def test_existing_ids_are_kept(catalog):
    for kept in ("MPD-RCD-21", "MPD-RCD-18.75", "RJ-21-75-BARE", "TJ-21-50"):
        assert kept in catalog.index
    assert catalog.index.is_unique
