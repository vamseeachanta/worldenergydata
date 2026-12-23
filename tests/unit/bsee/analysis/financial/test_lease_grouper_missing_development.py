"""Leases with no development name must not drop out of the groups (#2511).

``group_leases_by_development`` grouped on ``DEV_NAME`` with pandas' default
``dropna=True``, so rows with a missing name vanished from every development
the financial analyzer then processes. Names that differ only in type (``1``
and ``"1"``) became the same dict key and the second group replaced the first.
"""

import logging
import warnings
from decimal import Decimal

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


# Review round 3: a NumPy scalar query must not narrow the stored name to its
# own precision. float16 spacing at 2048 is 2**(11-10) = 2 and float32 spacing
# at 2**24 is 2**(24-23) = 2, so 2049 and 16777217 would round onto the query.
# float32 spacing in [4, 8) is 2**(2-23) = 2**-21, so half a step is
# 2**-22 = 2.38e-7 > 1e-7 and 7.0000001 would round to 7. Likewise float64
# spacing at 2**53 is 2, so 2**53 + 1 would round to 2**53.


@pytest.mark.parametrize(
    "names, query",
    [
        ([2049, 8], np.float16(2048)),
        ([16777217, 8], np.float32(16777216)),
        ([7.0000001, None], np.float32(7)),
        ([np.int32(2049), 8], np.float16(2048)),
        (pd.Series([np.float16(2048), 8], dtype=object), 2049),
        (pd.Series([np.float32(16777216), 8], dtype=object), 16777217),
        ([2**53 + 1, 8], float(2**53)),
        ([2**53 + 1, 8], np.float64(2**53)),
        ([np.uint64(2**64 - 1), 8], np.float64(2**64)),
    ],
)
def test_numpy_query_is_compared_without_narrowing(names, query):
    assert _lookup(names, query) == []


@pytest.mark.parametrize(
    "names, query",
    [
        ([7, None], np.float32(7)),
        ([7, None], np.float16(7)),
        ([2048, 8], np.float16(2048)),
        ([16777216, 8], np.float32(16777216)),
        (pd.Series([np.int32(7), 8], dtype=object), 7.0),
        (pd.Series([np.float32(7.5), 8], dtype=object), 7.5),
        ([np.uint64(2**64 - 1), 8], np.uint64(2**64 - 1)),
    ],
)
def test_equal_numbers_of_any_width_still_match(names, query):
    assert _lookup(names, query) == ["A"]


def test_nan_query_selects_blank_names_only():
    assert _lookup([np.float32(7), None], np.float32("nan")) == ["B"]


# Review round 4: a raw number must not match a name only because both print
# alike. float16("0.1") is 819/8192 = 0.0999755859375 and float32("0.1") is
# 13421773/134217728 = 0.10000000149011612; both print "0.1" but neither
# equals the float64 0.1. A raw number matches numbers by exact value only.


@pytest.mark.parametrize("query", [np.float16("0.1"), np.float32("0.1")])
def test_number_query_ignores_names_that_only_print_alike(query):
    assert _lookup([0.1, 8], query) == []
    assert _lookup([0.1, query.item()], query) == ["B"]
    assert _lookup([0.1, 8], "0.1") == ["A"]  # a text query keeps the text key


def test_number_query_does_not_match_text_name():
    # As before #2629, raw 7 does not equal the text "7"; text "7" still does.
    assert _lookup(["7", 8], 7) == []
    assert _lookup(["7", 8], "7") == ["A"]


# A long double has nmant fraction bits, so its spacing at 2**(nmant + 1) is
# 2**(nmant + 1 - nmant) = 2 and 2**(nmant + 1) + 1 is a tie that rounds to the
# even 2**(nmant + 1). nmant is 52 on Windows (the review's 2**53 case), 63 on
# x86 Linux and 112 on aarch64 Linux.


def test_long_double_query_is_compared_exactly():
    edge = 2 ** (np.finfo(np.longdouble).nmant + 1)
    query = np.longdouble(edge)
    assert query.as_integer_ratio() == (edge, 1)
    assert _lookup([edge + 1, 8], query) == []
    assert _lookup([edge, 8], query) == ["A"]
    assert _lookup(pd.Series([query, 8], dtype=object), edge + 1) == []


# Review round 5: the largest finite float16 is (2 - 2**-10) * 2**15 = 65504,
# so comparing float16 infinity with 100000 casts 100000 to infinity. An
# infinity is compared as a Python float infinity, which no integer equals.


def test_float16_infinity_does_not_match_a_finite_name():
    inf16 = np.float16("inf")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert _lookup([100000, 8], inf16) == []
        assert _lookup([-100000, 8], -inf16) == []
        assert _lookup(pd.Series([inf16, 8], dtype=object), 100000) == []
        assert _lookup(pd.Series([-inf16, 8], dtype=object), -100000) == []
        assert _lookup(pd.Series([100000, inf16], dtype=object), inf16) == ["B"]
        assert _lookup(pd.Series([-inf16, inf16], dtype=object), -inf16) == ["A"]
        assert _lookup(pd.Series([float("inf"), 8], dtype=object), inf16) == ["A"]


# Decimal is not a numbers.Real but is a number: float64 0.1 exceeds 1/10 by
# exactly 1/180143985094819840, so Decimal("0.1") must miss it.


def test_decimal_is_compared_as_a_number():
    assert _lookup([0.1, 8], Decimal("0.1")) == []
    assert _lookup(["7", 8], Decimal("7")) == []
    assert _lookup(pd.Series([Decimal("7"), 8], dtype=object), 7) == ["A"]
    assert _lookup([7, None], Decimal("7")) == ["A"]
    assert _lookup(pd.Series([Decimal("0.1"), 8], dtype=object), 0.1) == []
    assert _lookup(pd.Series([Decimal("0.1"), 8], dtype=object), "0.1") == ["A"]
    infd = Decimal("Infinity")
    assert _lookup(pd.Series([infd, 8], dtype=object), np.float16("inf")) == ["A"]
    assert _lookup([100000, 8], infd) == []


def test_duration_name_is_not_a_number():
    names = pd.Series([np.timedelta64(1, "D"), 8], dtype=object)
    assert _lookup(names, 8) == ["B"]
    assert _lookup(names, np.int32(8)) == ["B"]
