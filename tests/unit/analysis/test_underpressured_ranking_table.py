"""Report table of the pressure-screen field ranking (epic #708)."""

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from worldenergydata.analysis.underpressured_screen.screen import (
    RANKING_TABLE_HEADER,
    ranking_table_markdown,
)

ROOT = Path(__file__).resolve().parents[3]
REPORT = (
    ROOT / "docs/data-sources/onshore/state-well-databases/underpressured-gas-fields.md"
)


def _ranking(**overrides):
    data = {
        "field": ["WOODFORD", "BRISCOE RANCH (EAGLEFORD)"],
        "well_count": [3705, 16],
        "median_gradient_psi_ft": [0.131207, 0.136058],
        "p10_gradient_psi_ft": [0.022130, 0.1],
        "p90_gradient_psi_ft": [0.369994, 0.2],
        "near_vacuum_wells": [5, 0],
        "fluid_evaluated_wells": [3700, 0],
        "gas_well_share": [1173 / 3700, np.nan],
    }
    data.update(overrides)
    return pd.DataFrame(data)


def test_rows_render_counts_gradients_and_gas_wells():
    lines = ranking_table_markdown(_ranking()).splitlines()
    assert lines[0] == RANKING_TABLE_HEADER
    assert lines[2] == "| WOODFORD | 3,705 | 0.1312 | 0.022–0.370 | 5 | 1,173 / 3,700 |"
    # No evaluated well: the gas-well column says so instead of a share.
    assert lines[3].endswith("| 0 | n/a |")
    assert len(lines) == 4


def test_numpy_int32_counts_are_accepted():
    table = ranking_table_markdown(
        _ranking(
            well_count=np.array([3705, 16], dtype=np.int32),
            near_vacuum_wells=np.array([5, 0], dtype=np.int32),
            fluid_evaluated_wells=np.array([3700, 0], dtype=np.int32),
        )
    )
    assert "| 3,705 |" in table


@pytest.mark.parametrize("share", [0.0, 1.0, 1.0 + 1e-12, 0.1 + 0.2 - 0.3])
def test_share_on_its_limits_counts_as_on_them(share):
    evaluated = 10
    table = ranking_table_markdown(
        _ranking(
            fluid_evaluated_wells=[evaluated, 0],
            gas_well_share=[share * 1.0, np.nan],
        )
    )
    gas = 10 if share > 0.5 else 0
    assert f"| {gas} / {evaluated} |" in table


def test_share_built_from_decimal_steps_recovers_the_count():
    share = sum([0.1] * 3)  # 0.30000000000000004, three of ten wells
    table = ranking_table_markdown(
        _ranking(fluid_evaluated_wells=[10, 0], gas_well_share=[share, np.nan])
    )
    assert "| 3 / 10 |" in table


def test_empty_ranking_gives_header_only():
    assert ranking_table_markdown(_ranking().iloc[0:0]).splitlines() == [
        RANKING_TABLE_HEADER,
        "| --- | ---: | ---: | --- | ---: | ---: |",
    ]


def test_empty_string_dtype_field_gives_header_only():
    # run_screen writes the ranking parquet with ``field`` as pandas string
    # dtype; an empty slice of that frame must still render a header.
    empty = _ranking().astype({"field": "string"}).iloc[0:0]
    assert ranking_table_markdown(empty).splitlines() == [
        RANKING_TABLE_HEADER,
        "| --- | ---: | ---: | --- | ---: | ---: |",
    ]


def test_string_dtype_field_with_na_is_refused():
    ranking = _ranking().astype({"field": "string"})
    ranking.loc[1, "field"] = pd.NA
    with pytest.raises(ValueError, match="field must be non-empty text"):
        ranking_table_markdown(ranking)


def test_empty_ranking_after_parquet_round_trip(tmp_path):
    from worldenergydata.analysis.underpressured_screen.screen import (
        FLUID_GAS,
        _parquet_safe_frame,
        rank_fields,
    )

    wells = pd.DataFrame(
        {
            "well_key": ["w1"],
            "field": ["GREENWOOD GAS AREA"],
            "bhp_gradient_psi_ft": [0.02],
            "near_vacuum": [False],
            "test_year": [1996],
            "state": ["KS"],
            "era": ["depleted"],
            "fluid_class": [FLUID_GAS],
        }
    )
    ranking = rank_fields(wells, {"min_wells_per_field": 5})
    assert ranking.empty
    path = tmp_path / "ranking.parquet"
    _parquet_safe_frame(ranking).to_parquet(path)
    loaded = pd.read_parquet(path)
    assert ranking_table_markdown(loaded).splitlines() == [
        RANKING_TABLE_HEADER,
        "| --- | ---: | ---: | --- | ---: | ---: |",
    ]


@pytest.mark.parametrize(
    "column", ["well_count", "near_vacuum_wells", "fluid_evaluated_wells"]
)
@pytest.mark.parametrize(
    "bad",
    [
        np.nan,
        None,
        pd.NA,
        np.inf,
        -1,
        2.5,
        True,
        np.bool_(True),
        1 + 0j,
        "12",
        dt.datetime(2026, 1, 1),
        dt.timedelta(days=1),
        np.timedelta64(3705, "ns"),
        np.timedelta64(3705),
        np.timedelta64(3705, "Y"),
        np.timedelta64(1, "D"),
        np.timedelta64(1, "s"),
        np.datetime64("2026-01-01"),
        pytest.param(10**400, id="10**400"),
    ],
)
def test_bad_counts_are_refused(column, bad):
    frame = _ranking()
    frame[column] = pd.Series([bad, 0], dtype=object)
    with pytest.raises(ValueError, match=column):
        ranking_table_markdown(frame)


@pytest.mark.parametrize(
    "column",
    [
        "median_gradient_psi_ft",
        "p10_gradient_psi_ft",
        "p90_gradient_psi_ft",
        "gas_well_share",
    ],
)
@pytest.mark.parametrize(
    "bad",
    [
        np.nan,
        None,
        np.inf,
        -0.1,
        True,
        1j,
        "0.1",
        dt.timedelta(days=1),
        np.timedelta64(1, "ns"),
        np.timedelta64(0, "ns"),
        np.timedelta64(1),
        np.timedelta64(1, "D"),
        np.datetime64("2026-01-01"),
        pytest.param(10**400, id="10**400"),
    ],
)
def test_bad_fractions_and_gradients_are_refused(column, bad):
    frame = _ranking()
    frame[column] = pd.Series([bad, 0.1], dtype=object)
    if column == "gas_well_share":
        frame["gas_well_share"] = pd.Series([bad, np.nan], dtype=object)
    with pytest.raises(ValueError, match=column):
        ranking_table_markdown(frame)


def test_boolean_column_is_refused():
    with pytest.raises(ValueError, match="near_vacuum_wells"):
        ranking_table_markdown(_ranking(near_vacuum_wells=[True, False]))


def test_masked_entry_is_refused():
    masked = np.ma.masked_array([3705, 16], mask=[False, True])
    with pytest.raises(ValueError, match="well_count"):
        ranking_table_markdown(_ranking(well_count=masked))


@pytest.mark.parametrize(
    "overrides",
    [
        {"gas_well_share": [1.2, np.nan]},  # above one
        {"gas_well_share": [0.5, 0.5]},  # share with no evaluated well
        {"gas_well_share": [0.3333, np.nan]},  # 1,233.21 wells: not whole
        {"fluid_evaluated_wells": [3706, 0], "well_count": [3705, 16]},
        {"near_vacuum_wells": [3706, 0]},  # more near-vacuum wells than wells
        {"p10_gradient_psi_ft": [0.2, 0.1]},  # P10 above the median
        {"p90_gradient_psi_ft": [0.1, 0.2]},  # P90 below the median
    ],
)
def test_inconsistent_gas_counts_are_refused(overrides):
    frame = _ranking(**overrides)
    if "fluid_evaluated_wells" in overrides:
        frame["gas_well_share"] = [1.0, np.nan]
    with pytest.raises(ValueError):
        ranking_table_markdown(frame)


@pytest.mark.parametrize("field", [None, np.nan, "", 7, True, "A|B", "A\nB", "A\rB"])
def test_bad_field_names_are_refused(field):
    frame = _ranking()
    frame["field"] = pd.Series([field, "X"], dtype=object)
    with pytest.raises(ValueError, match="field"):
        ranking_table_markdown(frame)


def test_negative_zero_gradient_prints_as_zero():
    frame = _ranking(
        median_gradient_psi_ft=[-0.0, 0.136058], p10_gradient_psi_ft=[-0.0, 0.1]
    )
    row = ranking_table_markdown(frame).splitlines()[2]
    assert "| 0.0000 | 0.000–0.370 |" in row
    assert "-0.0" not in row


def test_numpy_int32_and_float32_gradients_are_accepted():
    frame = _ranking(
        well_count=np.array([3705, 16], dtype=np.int32),
        median_gradient_psi_ft=np.array([0.131207, 0.136058], dtype=np.float32),
    )
    assert "| WOODFORD | 3,705 | 0.1312 |" in ranking_table_markdown(frame)


def test_missing_column_is_refused():
    with pytest.raises(ValueError, match="gas_well_share"):
        ranking_table_markdown(_ranking().drop(columns="gas_well_share"))


def test_non_frame_is_refused():
    with pytest.raises(TypeError):
        ranking_table_markdown([{"field": "X"}])


def test_report_field_table_uses_the_rendered_header():
    text = REPORT.read_text(encoding="utf-8")
    assert RANKING_TABLE_HEADER in text


def test_one_row_ranking_renders():
    # The reviewer's repro after #2780: rates came back as a Decimal list.
    lines = ranking_table_markdown(_ranking().head(1)).splitlines()
    assert lines[2] == "| WOODFORD | 3,705 | 0.1312 | 0.022–0.370 | 5 | 1,173 / 3,700 |"
    assert len(lines) == 3


def test_non_default_index_keeps_rows_aligned():
    # A tail slice or a filtered ranking keeps its labels; the value series
    # must carry the same labels or the null-share check misaligns.
    frame = _ranking().set_axis([7, 3])
    lines = ranking_table_markdown(frame).splitlines()
    assert lines[2].endswith("| 5 | 1,173 / 3,700 |")
    assert lines[3].endswith("| 0 | n/a |")
    assert ranking_table_markdown(frame.tail(1)).splitlines()[2].endswith("| n/a |")
