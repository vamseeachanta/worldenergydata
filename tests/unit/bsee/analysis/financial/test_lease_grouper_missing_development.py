"""Leases with no development name must not drop out of the groups (#2511).

``group_leases_by_development`` grouped on ``DEV_NAME`` with pandas' default
``dropna=True``, so rows with a missing name vanished from every development
the financial analyzer then processes. Names that differ only in type (``1``
and ``"1"``) became the same dict key and the second group replaced the first.
"""

import logging

import numpy as np
import pandas as pd
import pytest

from worldenergydata.bsee.analysis.financial.lease_grouper import (
    UNASSIGNED_DEVELOPMENT,
    LeaseGrouper,
    group_leases_by_development,
)


def _leases(names):
    return pd.DataFrame(
        {"LEASE_NUM": [f"G{i:05d}" for i in range(len(names))], "DEV_NAME": names}
    )


@pytest.mark.parametrize("missing", [None, np.nan, pd.NA, "", "  "])
def test_missing_name_is_kept_and_counted(missing, caplog):
    leases = _leases(["DEV_1", missing, "DEV_1"])
    with caplog.at_level(logging.WARNING):
        groups = group_leases_by_development(leases)
    assert sum(len(g) for g in groups.values()) == len(leases)
    assert groups[UNASSIGNED_DEVELOPMENT]["LEASE_NUM"].tolist() == ["G00001"]
    assert len(groups["DEV_1"]) == 2
    assert "1 lease row(s) have no development name" in caplog.text


def test_all_names_missing_keeps_every_row():
    leases = _leases([np.nan, np.nan])
    groups = group_leases_by_development(leases)
    assert list(groups) == [UNASSIGNED_DEVELOPMENT]
    assert len(groups[UNASSIGNED_DEVELOPMENT]) == 2


def test_numpy_integer_names():
    leases = _leases(np.array([7, 8, 7], dtype=np.int32))
    groups = group_leases_by_development(leases)
    assert {k: len(v) for k, v in groups.items()} == {"7": 2, "8": 1}


def test_names_that_collide_as_text_raise():
    leases = _leases([1, "1", "DEV_2"])
    with pytest.raises(ValueError, match="same development name"):
        group_leases_by_development(leases)


def test_real_development_named_like_the_placeholder_raises():
    leases = _leases([UNASSIGNED_DEVELOPMENT, None])
    with pytest.raises(ValueError, match="same development name"):
        group_leases_by_development(leases)


def test_missing_column_raises_key_error():
    with pytest.raises(KeyError, match="DEV_NAME"):
        group_leases_by_development(pd.DataFrame({"LEASE_NUM": ["G00001"]}))


def test_grouper_method_keeps_missing_rows():
    leases = _leases(["DEV_1", None])
    groups = LeaseGrouper().group_by_development(leases)
    assert sum(len(g) for g in groups.values()) == 2


def test_same_value_in_python_and_numpy_int_is_one_group():
    leases = _leases(pd.Series([7, np.int64(7), np.int32(7)], dtype=object))
    groups = group_leases_by_development(leases)
    assert list(groups) == ["7"] and len(groups["7"]) == 3


def test_repeated_index_labels_keep_each_row_once():
    leases = _leases(["DEV_1", None, "DEV_1"]).set_axis([0, 0, 1])
    groups = group_leases_by_development(leases)
    assert len(groups["DEV_1"]) == 2 and len(groups[UNASSIGNED_DEVELOPMENT]) == 1


# After-merge read of #2629: the wells lookup must use the same key as the
# grouping, or a lease grouped under a key loses its linked wells.


@pytest.mark.parametrize("missing", ["", "  ", None, np.nan, pd.NA])
def test_unassigned_key_returns_linked_well_once(missing):
    leases = pd.DataFrame({"LEASE_NUM": ["G00000"], "DEV_NAME": [missing]})
    wells = pd.DataFrame({"LEASE_NUM": ["G00000"], "WELL": ["A"]})
    grouper = LeaseGrouper()
    (key,) = grouper.group_by_development(leases, normalize=False)
    assert key == UNASSIGNED_DEVELOPMENT
    assert grouper.group_development_wells(key, wells, leases)["WELL"].tolist() == ["A"]


def test_every_group_key_returns_its_wells():
    names = pd.Series(["DEV_1", None, np.int64(7), "  ", 7, np.int32(8)], dtype=object)
    leases = _leases(names)
    wells = pd.DataFrame({"LEASE_NUM": leases["LEASE_NUM"], "WELL": list("ABCDEF")})
    grouper = LeaseGrouper()
    groups = grouper.group_by_development(leases, normalize=False)
    found = {
        key: grouper.group_development_wells(key, wells, leases)["WELL"].tolist()
        for key in groups
    }
    # 6 wells = 1 (DEV_1) + 2 (blank, None) + 2 (7, int64 7) + 1 (int32 8)
    assert found == {
        "DEV_1": ["A"],
        UNASSIGNED_DEVELOPMENT: ["B", "D"],
        "7": ["C", "E"],
        "8": ["F"],
    }
    assert sum(map(len, found.values())) == len(wells)


def test_raw_names_still_select_their_wells():
    leases = _leases(["DEV_1", 7, ""])
    wells = pd.DataFrame({"LEASE_NUM": leases["LEASE_NUM"], "WELL": list("ABC")})
    grouper = LeaseGrouper()
    assert grouper.group_development_wells(7, wells, leases)["WELL"].tolist() == ["B"]
    assert grouper.group_development_wells("", wells, leases)["WELL"].tolist() == ["C"]
    assert grouper.group_development_wells("DEV_1", wells, leases)["WELL"].tolist() == [
        "A"
    ]


def test_wells_lookup_without_dev_name_column_raises():
    leases = pd.DataFrame({"LEASE_NUM": ["G00000"]})
    wells = pd.DataFrame({"LEASE_NUM": ["G00000"], "WELL": ["A"]})
    with pytest.raises(KeyError, match="DEV_NAME"):
        LeaseGrouper().group_development_wells("DEV_1", wells, leases)


# Review round 2: the lookup must refuse what the grouping refuses, and a raw
# number must still find a name that pandas stored as a float.


def _lookup(names, query):
    wells = pd.DataFrame({"LEASE_NUM": ["G00000", "G00001"], "WELL": ["A", "B"]})
    leases = wells[["LEASE_NUM"]].assign(DEV_NAME=names)
    return LeaseGrouper().group_development_wells(query, wells, leases)["WELL"].tolist()


@pytest.mark.parametrize(
    "names, query",
    [
        ([7, "7"], 7),
        ([7, "7"], "7"),
        ([np.int32(7), "7"], np.int32(7)),
        ([None, UNASSIGNED_DEVELOPMENT], ""),
        ([None, UNASSIGNED_DEVELOPMENT], np.nan),
        ([None, UNASSIGNED_DEVELOPMENT], UNASSIGNED_DEVELOPMENT),
    ],
)
def test_lookup_refuses_names_the_grouping_refuses(names, query):
    with pytest.raises(ValueError, match="same development name"):
        group_leases_by_development(_leases(names))
    with pytest.raises(ValueError, match="same development name"):
        _lookup(names, query)


@pytest.mark.parametrize("query", [7, 7.0, np.int32(7), np.int64(7), np.float64(7)])
def test_raw_number_finds_name_stored_as_float(query):
    leases = _leases([7, None])
    assert leases["DEV_NAME"].dtype == np.float64  # pandas inferred 7.0, NaN
    assert _lookup([7, None], query) == ["A"]
    assert _lookup([7, None], "7.0") == ["A"]  # the key the grouping returns
    assert _lookup([7, None], "") == ["B"]


def test_text_query_does_not_use_numeric_equality():
    # "7" is text: it matches the key "7" only, not the float 7.0 ("7.0").
    assert _lookup([7, None], "7") == []
    assert _lookup(["7", 8], "7") == ["A"]


def test_raw_number_matching_two_groups_is_refused():
    # 7 and 7.0 are separate groups ("7", "7.0"); a raw 7 equals both.
    names = pd.Series([7, 7.0], dtype=object)
    assert _lookup(names, "7") == ["A"] and _lookup(names, "7.0") == ["B"]
    with pytest.raises(ValueError, match="more than one development"):
        _lookup(names, 7)


def test_bool_is_not_a_number_for_the_lookup():
    names = pd.Series([True, 1], dtype=object)
    assert _lookup(names, 1) == ["B"]
    assert _lookup(names, True) == ["A"]
