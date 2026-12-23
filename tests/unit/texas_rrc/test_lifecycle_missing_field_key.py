"""Wells with no district or field number are counted, not dropped (#2511).

``aggregate_lifecycle`` grouped with ``dropna=True``: a well whose district
or field number was missing left every field-level count without a message,
and a blank key ("" or " ") became a field of its own.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from worldenergydata.texas_rrc.field_development.metrics import (
    _aggregate_lifecycle,
    build_field_development_metrics,
)
from worldenergydata.texas_rrc.field_development.sources import (
    FieldDevelopmentInputs,
)


def _well(district, field_number, api="42001000010000"):
    return {
        "api14": api,
        "district": district,
        "field_number": field_number,
        "field_name": "SPRABERRY",
        "lease_number": "02001",
        "operator_number": "300001",
        "well_status": "PRODUCING",
        "permit_number": "100",
        "permit_issued_date": "2020-01-01",
        "completion_date": "2020-01-11",
    }


@pytest.mark.parametrize("missing", [None, np.nan, pd.NA, "", "  "])
def test_well_without_field_number_is_counted(missing):
    lifecycle = pd.DataFrame(
        [
            _well("08", "00010001", "42001000010000"),
            _well("08", "00010001", "42001000020000"),
            _well("08", missing, "42001000030000"),
        ]
    )

    out = _aggregate_lifecycle(lifecycle)

    # Two wells in the one real field; the third is not a field of its own.
    assert out["field_number"].tolist() == ["00010001"]
    assert out["well_count"].sum() == 2
    assert out.attrs["wells_without_field_key"] == 1


def test_missing_district_is_counted():
    lifecycle = pd.DataFrame(
        [_well("08", "00010001"), _well(np.nan, "00010001", "42001000020000")]
    )

    out = _aggregate_lifecycle(lifecycle)

    assert out["well_count"].sum() == 1
    assert out.attrs["wells_without_field_key"] == 1


def test_fully_missing_key_column_counts_every_well():
    lifecycle = pd.DataFrame([_well("08", "00010001"), _well("08", "00010002")])
    lifecycle = lifecycle.drop(columns=["field_number"])

    out = _aggregate_lifecycle(lifecycle)

    assert out.empty
    assert out.attrs["wells_without_field_key"] == 2


def test_numpy_int32_keys_are_present_and_nothing_counted():
    lifecycle = pd.DataFrame([_well("08", "x"), _well("08", "x", "42001000020000")])
    lifecycle["district"] = np.array([8, 8], dtype=np.int32)
    lifecycle["field_number"] = np.array([10001, 10001], dtype=np.int32)

    out = _aggregate_lifecycle(lifecycle)

    assert out["well_count"].tolist() == [2]
    assert out.attrs["wells_without_field_key"] == 0


def test_count_reaches_the_field_metrics_table(caplog):
    inputs = FieldDevelopmentInputs(
        lifecycle=pd.DataFrame(
            [_well("08", "00010001"), _well("08", None, "42001000020000")]
        ),
        production=pd.DataFrame(),
        lifecycle_quality={"row_count": 2},
        production_quality={"metric_gaps": []},
        source_gaps=(),
    )

    with caplog.at_level("WARNING"):
        metrics = build_field_development_metrics(inputs)

    assert metrics["well_count"].sum() == 1
    assert metrics.attrs["wells_without_field_key"] == 1
    assert "1 of 2 wells" in caplog.text


# --- After-merge read of #2630 -------------------------------------------


@pytest.mark.parametrize("blank", ["", "  ", None, np.nan])
def test_blank_categorical_key_does_not_become_a_field(blank):
    """A filtered-out category must not come back as an empty field.

    groupby on a categorical key defaults to ``observed=False`` in pandas 2.x,
    which keeps every category, used or not.
    """
    lifecycle = pd.DataFrame(
        [_well("08", "00010001"), _well("08", "x", "42001000020000")]
    )
    lifecycle["field_number"] = pd.Categorical(["00010001", blank])

    out = _aggregate_lifecycle(lifecycle)

    assert out[["field_number", "well_count"]].values.tolist() == [["00010001", 1]]
    assert out.attrs["wells_without_field_key"] == 1


def test_categorical_district_and_field_keep_only_observed_pairs():
    lifecycle = pd.DataFrame(
        [
            _well("08", "00010001"),
            _well("7C", "00020002", "42001000020000"),
            _well("08", "", "42001000030000"),
        ]
    )
    lifecycle["district"] = pd.Categorical(lifecycle["district"])
    lifecycle["field_number"] = pd.Categorical(lifecycle["field_number"])

    out = _aggregate_lifecycle(lifecycle)

    # 2 observed (district, field) pairs, not the 2 x 3 = 6 category product.
    assert out[["district", "field_number", "well_count"]].values.tolist() == [
        ["08", "00010001", 1],
        ["7C", "00020002", 1],
    ]
    assert out.attrs["wells_without_field_key"] == 1


def test_rows_without_columns_are_counted(caplog):
    lifecycle = pd.DataFrame([{}, {}])
    assert lifecycle.shape == (2, 0)

    with caplog.at_level("WARNING"):
        out = _aggregate_lifecycle(lifecycle)

    # 0 assigned + 2 left out = 2 input rows.
    assert out.empty
    assert out.attrs["wells_without_field_key"] == 2
    assert "2 of 2 wells" in caplog.text


@pytest.mark.parametrize(
    "lifecycle", [pd.DataFrame(), pd.DataFrame(columns=["district", "field_number"])]
)
def test_zero_rows_count_zero_without_warning(lifecycle, caplog):
    with caplog.at_level("WARNING"):
        out = _aggregate_lifecycle(lifecycle)

    assert out.empty
    assert out.attrs["wells_without_field_key"] == 0
    assert "wells have no" not in caplog.text


def test_blank_categorical_key_does_not_reach_the_metrics_table():
    lifecycle = pd.DataFrame(
        [_well("08", "00010001"), _well("08", "x", "42001000020000")]
    )
    lifecycle["field_number"] = pd.Categorical(["00010001", ""])
    inputs = FieldDevelopmentInputs(
        lifecycle=lifecycle,
        production=pd.DataFrame(),
        lifecycle_quality={"row_count": 2},
        production_quality={"metric_gaps": []},
        source_gaps=(),
    )

    metrics = build_field_development_metrics(inputs)

    assert len(metrics) == 1
    assert metrics["well_count"].tolist() == [1]
    assert metrics.attrs["wells_without_field_key"] == 1
