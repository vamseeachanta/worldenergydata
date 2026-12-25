"""Generic pup-joint length variants for riser stack-ups (issue #698, scope 2).

The new rows scale the existing generic pups pro rata by length, so every
generic flanged X-80 pup of one bore keeps one weight per foot:
21 in: RJ-21-50-PUP 15.0 kips / 50 ft = 0.30 kips/ft;
18-3/4 in: RJ-18.75-50-PUP 12.0 kips / 50 ft = 0.24 kips/ft.
Weight in water is steel in seawater: air x (1 - 1025 / 7850) = air x 0.8694.
"""

import pytest

from worldenergydata.vessel_fleet.loaders.drilling_riser_loader import (
    DrillingRiserLoader,
)

# Hand check, to one decimal (kips):
#   21 in:   10 ft 3.0 -> 2.61 -> 2.6; 20 ft 6.0 -> 5.22 -> 5.2;
#            25 ft 7.5 -> 6.52 -> 6.5
#   18.75 in: 10 ft 2.4 -> 2.09 -> 2.1; 20 ft 4.8 -> 4.17 -> 4.2;
#            25 ft 6.0 -> 5.22 -> 5.2; 40 ft 9.6 -> 8.35 -> 8.3
NEW_PUPS = {
    "RJ-21-10-PUP": (21.0, 10.0, 3.0, 2.6),
    "RJ-21-20-PUP": (21.0, 20.0, 6.0, 5.2),
    "RJ-21-25-PUP": (21.0, 25.0, 7.5, 6.5),
    "RJ-18.75-10-PUP": (18.75, 10.0, 2.4, 2.1),
    "RJ-18.75-20-PUP": (18.75, 20.0, 4.8, 4.2),
    "RJ-18.75-25-PUP": (18.75, 25.0, 6.0, 5.2),
    "RJ-18.75-40-PUP": (18.75, 40.0, 9.6, 8.3),
}
EXISTING_IDS = [
    "RJ-21-75-BARE",
    "RJ-21-50-PUP",
    "RJ-21-40-PUP",
    "RJ-21-30-PUP",
    "RJ-18.75-50-PUP",
    "TJ-21-75",
    "RJ-24-75-BUOY",
]


@pytest.fixture(scope="module")
def catalog():
    return DrillingRiserLoader().load().set_index("COMPONENT_ID")


@pytest.mark.parametrize("component_id", sorted(NEW_PUPS))
def test_pup_variant_values(catalog, component_id):
    od, length, air, water = NEW_PUPS[component_id]
    row = catalog.loc[component_id]
    assert row["COMPONENT_TYPE"] == "riser_joint"
    assert row["OD_IN"] == od
    assert row["LENGTH_FT"] == length
    assert row["WEIGHT_AIR_KIPS"] == air
    assert row["WEIGHT_WATER_KIPS"] == water
    assert row["BUOYANCY_COVERAGE_PCT"] == 0
    assert water == pytest.approx(air * (1 - 1025 / 7850), abs=0.05)


@pytest.mark.parametrize("od", [21.0, 18.75])
def test_generic_pups_share_one_weight_per_foot(catalog, od):
    pups = catalog[
        catalog.index.str.endswith("-PUP")
        & catalog["OD_IN"].eq(od)
        & catalog["MANUFACTURER"].isna()
    ]
    per_foot = pups["WEIGHT_AIR_KIPS"] / pups["LENGTH_FT"]
    assert per_foot.round(6).nunique() == 1
    # Each bore family copies the parent pup's section, grade and rating.
    for column in ("ID_IN", "WALL_THICKNESS_IN", "GRADE", "PRESSURE_RATING_PSI"):
        assert pups[column].nunique() == 1, column


def test_existing_component_ids_are_kept(catalog):
    """IDs are referenced downstream; growth must not rename or drop them."""
    assert set(EXISTING_IDS) <= set(catalog.index)
    assert catalog.index.is_unique
