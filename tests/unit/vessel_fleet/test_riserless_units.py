"""Named riserless (RLWI) units across the seed and the vendor roster (#591).

The expected hulls are counted by hand from the two committed YAML files:
the seed types 6 units ``rlwi_monohull``, the roster types 9, and six
(Seawell, Well Enhancer, Island Performer, Island Wellserver, Island
Constructor, Skandi Constructor) share an IMO number: 6 + 9 - 6 = 9.
"""

import datetime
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


@pytest.mark.parametrize(
    "imo",
    [np.int32(9074729), np.int64(9074729), np.uint32(9074729), np.str_("9074729")],
)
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
        "0000000",
        "0907478",
        "\uff19\uff10\uff17\uff14\uff17\uff12\uff19",
        "\u0669\u0660\u0667\u0664\u0667\u0662\u0669",
        b"9074729",
        0,
        pytest.param(10**5000, id="int-of-5001-digits"),
        np.timedelta64(9074729, "D"),
        datetime.timedelta(days=1),
        datetime.date(2020, 1, 1),
        datetime.time(12, 30),
        -9074729,
    ],
)
def test_bad_imo_is_refused(imo):
    with pytest.raises(ValueError, match="IMO"):
        named_rlwi_units(seed=[row("Synthetic E", imo, "rlwi_monohull")], roster=[])


@pytest.mark.parametrize(
    "name",
    [None, "", "  ", math.nan, 5, True, np.bool_(True), datetime.date(2020, 1, 1)],
)
def test_bad_name_is_refused(name):
    with pytest.raises(ValueError, match="name"):
        named_rlwi_units(seed=[row(name, None, "rlwi_monohull")], roster=[])


@pytest.mark.parametrize(
    "vessel_type",
    [math.nan, 3, True, np.bool_(False), datetime.time(12, 30), np.ma.masked],
)
def test_bad_vessel_type_is_refused(vessel_type):
    with pytest.raises(ValueError, match="vessel_type"):
        named_rlwi_units(seed=[row("Synthetic F", None, vessel_type)], roster=[])


@pytest.mark.parametrize("rows", ["text", {"vessels": []}, [["not", "a", "mapping"]]])
def test_rows_that_are_not_a_list_of_mappings_are_refused(rows):
    with pytest.raises(TypeError):
        named_rlwi_units(seed=rows, roster=[])


def roster_row(name, imo, vessel_type):
    return {"vessel_name": name, "imo": imo, "vessel_type": vessel_type}


@pytest.mark.parametrize(
    "types", [("rlwi_monohull", "mpsv"), ("mpsv", "rlwi_monohull")]
)
@pytest.mark.parametrize("imo", [9074729, None])
def test_one_hull_twice_in_one_source_with_two_types_is_refused(types, imo):
    roster = [roster_row("Synthetic A", imo, t) for t in types]
    with pytest.raises(ValueError, match="mpsv"):
        named_rlwi_units(seed=[], roster=roster)


def test_one_hull_twice_in_one_source_with_one_type_is_one_hull():
    roster = [
        roster_row("Synthetic A", 9074729, "rlwi_monohull"),
        roster_row("Synthetic A (Operator)", 9074729, "rlwi_monohull"),
    ]
    (unit,) = named_rlwi_units(seed=[], roster=roster)
    assert unit["vessel_types"] == {"roster": "rlwi_monohull"}
    assert unit["conflict"] is False


@pytest.mark.parametrize("seed_imo, roster_imo", [(9074729, None), (None, 9074729)])
def test_hull_with_imo_on_one_side_only_is_one_hull(seed_imo, roster_imo):
    units = named_rlwi_units(
        seed=[row("Synthetic A", seed_imo, "rlwi_monohull")],
        roster=[roster_row("MV Synthetic A", roster_imo, "mpsv")],
    )
    assert units == [
        {
            "name": "Synthetic A",
            "imo": "9074729",
            "vessel_types": {"seed": "rlwi_monohull", "roster": "mpsv"},
            "conflict": True,
        }
    ]


def test_no_imo_row_matching_two_imo_hulls_by_name_is_refused():
    seed = [
        row("Synthetic A", 9074729, "rlwi_monohull"),
        row("Synthetic A", 1000007, "rlwi_monohull"),
    ]
    with pytest.raises(ValueError, match="9074729"):
        named_rlwi_units(seed=seed, roster=[roster_row("Synthetic A", None, "mpsv")])


def test_name_with_no_letters_or_digits_is_refused():
    with pytest.raises(ValueError, match="name"):
        named_rlwi_units(seed=[row("!!!", None, "rlwi_monohull")], roster=[])


def test_rows_with_no_imo_and_no_type_column_join_by_name():
    seed = [{"name": "Synthetic A", "vessel_type": "rlwi_monohull"}]
    roster = [{"vessel_name": "Synthetic A", "imo": np.int64(9074729)}]
    (unit,) = named_rlwi_units(seed=seed, roster=roster)
    assert unit["imo"] == "9074729"
    assert unit["vessel_types"] == {"seed": "rlwi_monohull", "roster": None}
