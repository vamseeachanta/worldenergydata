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
