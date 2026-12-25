"""Named riserless (RLWI) units across the seed and the vendor roster (#591).

The expected hulls are counted by hand from the two committed YAML files:
the seed types 4 units ``rlwi_monohull``, the roster types 7, and two
(Island Constructor, Island Wellserver) share an IMO number: 4 + 7 - 2 = 9.
"""

import math

import numpy as np
import pytest

from worldenergydata.vessel_fleet.riserless_units import named_rlwi_units


def row(name, imo, vessel_type):
    return {"name": name, "imo": imo, "vessel_type": vessel_type}


def test_packaged_sources_give_nine_named_hulls():
    units = named_rlwi_units()
    assert [u["imo"] for u in units] == sorted(u["imo"] for u in units)
    assert {u["name"] for u in units} == {
        "Seawell",
        "Well Enhancer",
        "Siem Helix 1",
        "Siem Helix 2",
        "Island Constructor",
        "Island Wellserver",
        "Island Frontier",
        "Island Performer",
        "Skandi Constructor",
    }


@pytest.mark.parametrize(
    "name", ["Seawell", "Well Enhancer", "Island Performer", "Skandi Constructor"]
)
def test_settled_types_agree_as_rlwi_monohull(name):
    # Settled from the owners' pages: Seawell is a DP2 light well-intervention
    # vessel deploying a subsea lubricator (helixesg.com); Well Enhancer is a
    # mono-hull with a subsea lubricator (helixesg.com); Island Performer does
    # RLWI (ulstein.com); Skandi Constructor is class "Ship-shaped Well
    # Intervention" (dof.com).
    (unit,) = [u for u in named_rlwi_units() if u["name"] == name]
    assert unit["vessel_types"] == {"seed": "rlwi_monohull", "roster": "rlwi_monohull"}
    assert unit["conflict"] is False


def test_packaged_sources_have_no_type_disagreements():
    assert [u["name"] for u in named_rlwi_units() if u["conflict"]] == []


def test_same_imo_in_both_sources_is_one_hull_and_seed_name_wins():
    seed = [row("Synthetic A", 9074729, "rlwi_monohull")]
    roster = [
        {
            "vessel_name": "MV Synthetic A",
            "imo": "9074729",
            "vessel_type": "rlwi_monohull",
        }
    ]
    (unit,) = named_rlwi_units(seed=seed, roster=roster)
    assert unit == {
        "name": "Synthetic A",
        "imo": "9074729",
        "vessel_types": {"seed": "rlwi_monohull", "roster": "rlwi_monohull"},
        "conflict": False,
    }


def test_units_without_imo_are_kept_by_name_and_non_rlwi_dropped():
    seed = [row("Synthetic B", None, "rlwi_monohull"), row("Synthetic C", None, "mpsv")]
    units = named_rlwi_units(seed=seed, roster=[])
    assert [(u["name"], u["imo"]) for u in units] == [("Synthetic B", None)]


@pytest.mark.parametrize("imo", [np.int32(9074729), np.int64(9074729)])
def test_numpy_integer_imo_is_accepted(imo):
    (unit,) = named_rlwi_units(
        seed=[row("Synthetic D", imo, "rlwi_monohull")], roster=[]
    )
    assert unit["imo"] == "9074729"


@pytest.mark.parametrize(
    "imo",
    [
        True,
        np.bool_(True),
        math.nan,
        9074729.0,
        "9074728",
        "907472",
        "abc",
        1 + 2j,
        np.datetime64("2020-01-01"),
        np.timedelta64(1, "D"),
        np.ma.masked,
    ],
)
def test_bad_imo_is_refused(imo):
    with pytest.raises(ValueError, match="IMO"):
        named_rlwi_units(seed=[row("Synthetic E", imo, "rlwi_monohull")], roster=[])


@pytest.mark.parametrize("name", [None, "", "  ", math.nan, 5, True])
def test_bad_name_is_refused(name):
    with pytest.raises(ValueError, match="name"):
        named_rlwi_units(seed=[row(name, None, "rlwi_monohull")], roster=[])


@pytest.mark.parametrize("vessel_type", [math.nan, 3, True, np.bool_(False)])
def test_bad_vessel_type_is_refused(vessel_type):
    with pytest.raises(ValueError, match="vessel_type"):
        named_rlwi_units(seed=[row("Synthetic F", None, vessel_type)], roster=[])


@pytest.mark.parametrize("rows", ["text", {"vessels": []}, [["not", "a", "mapping"]]])
def test_rows_that_are_not_a_list_of_mappings_are_refused(rows):
    with pytest.raises(TypeError):
        named_rlwi_units(seed=rows, roster=[])
