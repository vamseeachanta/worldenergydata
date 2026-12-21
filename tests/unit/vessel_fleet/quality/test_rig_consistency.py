"""Rig type, hull size, depth rating and riser weights agree (issue 2298)."""

from pathlib import Path

import pandas as pd
import pytest

from worldenergydata import vessel_fleet
from worldenergydata.vessel_fleet.quality import rig_consistency as rc

CURATED = Path(vessel_fleet.__file__).resolve().parent / "_data" / "curated"
# Ship-shaped dimensions on a row typed semisubmersible. No source was found for
# either, so the row is left as received.
UNRESOLVED = {"NOBLE PHOENIX"}


@pytest.fixture(scope="module")
def rigs():
    return pd.read_parquet(CURATED / "drilling_rigs.parquet")


def _rig(**changes):
    row = {
        "RIG_NAME": "TEST",
        "RIG_TYPE": "drillship",
        "HULL_FORM_TYPE": "drillship",
        "LOA_M": 230.0,
        "BEAM_M": 36.0,
        "WATER_DEPTH_RATING_FT": 9843.0,
        "MAX_WATER_DEPTH_FT": 10000.0,
    }
    return pd.DataFrame([{**row, **changes}])


@pytest.mark.parametrize(
    "changes,rules",
    [
        ({}, []),
        ({"LOA_M": None, "BEAM_M": None, "MAX_WATER_DEPTH_FT": None}, []),
        ({"LOA_M": 117.0, "BEAM_M": 78.0}, ["type_disagrees_with_hull"]),
        ({"LOA_M": 148.74, "BEAM_M": 136.55}, ["type_disagrees_with_hull"]),
        (
            {"RIG_TYPE": "semi_submersible", "HULL_FORM_TYPE": "semi_sub"},
            ["type_disagrees_with_hull"],
        ),
        (
            {"RIG_TYPE": "jack_up", "HULL_FORM_TYPE": "jackup"},
            ["type_disagrees_with_hull"],
        ),
        ({"LOA_M": 84.43, "BEAM_M": 12.04}, ["hull_too_small"]),
        ({"WATER_DEPTH_RATING_FT": 5000.0}, ["rating_below_recorded_depth"]),
        ({"HULL_FORM_TYPE": "semi_sub"}, ["hull_form_disagrees_with_type"]),
    ],
)
def test_each_rule(changes, rules):
    assert rc.rig_findings(_rig(**changes))["rule"].tolist() == rules


def test_curated_rigs_do_not_contradict_themselves(rigs):
    assert set(rc.rig_findings(rigs)["RIG_NAME"]) == UNRESOLVED


def test_curated_table_holds_the_corrections(rigs):
    pd.testing.assert_frame_equal(rc.apply_corrections(rigs), rigs)


@pytest.mark.parametrize(
    "name,column,value",
    [
        ("DEEPWATER ASGARD", "RIG_TYPE", "drillship"),
        ("DEEPWATER ASGARD", "HULL_LIBRARY_REF", "drillship_240m"),
        ("Noble Developer", "DISPLACEMENT_TONNES", 53197.0),
        ("Noble GreatWhite", "HULL_LIBRARY_REF", "semi_sub_100m"),
        ("DIAMOND OCEAN BLACKLION", "DRAFT_M", 11.0),
        ("SCARABEO 8", "WATER_DEPTH_RATING_FT", 10007.0),
    ],
)
def test_corrected_values(rigs, name, column, value):
    assert rigs.set_index("RIG_NAME").loc[name, column] == value


def test_a_correction_for_a_missing_rig_is_an_error(rigs):
    entry = {"rigs": ["NO SUCH RIG"], "set": {"LOA_M": None}, "reason": "test"}
    with pytest.raises(ValueError, match="found 0"):
        rc.apply_corrections(rigs, [entry])


def test_a_new_value_without_a_source_is_refused(tmp_path):
    path = tmp_path / "c.yml"
    path.write_text(
        "schema_version: 1\nretrieved: '2026-12-19'\ncorrections:\n"
        "  - {rigs: [A], set: {LOA_M: 1.0}, source_url: null, reason: guess}\n"
    )
    with pytest.raises(ValueError, match="https source"):
        rc.load_corrections(path)


def test_riser_weights_in_water_fit_steel():
    components = pd.read_csv(CURATED / "drilling_riser_components.csv")
    assert rc.riser_weight_findings(components).empty
    bare = components.set_index("COMPONENT_ID").loc["RJ-21-75-BARE"]
    # Hand check: 22.5 kips x (1 - 1025 / 7850) = 19.56 kips.
    assert bare["WEIGHT_WATER_KIPS"] == 19.6
    components.loc[0, "WEIGHT_WATER_KIPS"] = 3.8
    assert rc.riser_weight_findings(components)["COMPONENT_ID"].tolist() == [
        "RJ-21-75-BARE"
    ]
