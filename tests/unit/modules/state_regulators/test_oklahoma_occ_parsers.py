"""Tests for Oklahoma OCC completion-pressure parsing (#740)."""

from datetime import date, datetime, time, timedelta

import numpy as np
import pandas as pd
import pytest
from openpyxl import Workbook
from openpyxl.utils.datetime import MAC_EPOCH, WINDOWS_EPOCH

from worldenergydata.modules.state_regulators.oklahoma_occ.parsers import (
    CORE_COLUMNS,
    READ_COLUMNS,
    _test_dates,
    _validate_columns,
    build_pressure_observations,
    build_quality_stats,
    read_completion_workbook,
)

SETTINGS = {
    "atmospheric_psi": 14.7,
    "test_type": "OCC Form 1002A initial completion test",
    "gradient_method": "completion_pressure_over_reference_depth_screening_only",
    "min_test_year": 2010,
    "max_test_year": 2026,
    "depth_priority": [
        "True_Vertical_Depth",
        "Formation_Depth",
        "Measured_Total_Depth",
        "Total_Depth",
    ],
}


def test_duplicate_date_cannot_shadow_the_original_column(tmp_path):
    workbook = tmp_path / "completions.xlsx"
    book = Workbook()
    book.active.append(sorted(CORE_COLUMNS) + ["Test_Date"])
    book.active.append(["3500323456", "01", 1000, 1500, "2020-01-01", None])
    book.save(workbook)
    with pytest.raises(ValueError, match="Test_Date"):
        read_completion_workbook(workbook)


def test_read_completion_workbook_preserves_required_occ_columns(tmp_path):
    workbook = tmp_path / "completions.xlsx"
    pd.DataFrame(
        [
            {
                "API_Number": "3500323456",
                "Completion_No": "01",
                "Well_Name": "PANHANDLE TEST",
                "Operator_Name": "DIRECT SOURCE ENERGY",
                "County": "TEXAS",
                "Formation_Name": "MORROW",
                "Test_Date": "2024-01-15",
                "Shut_In_Pressure": "125",
                "Flow_Tubing_Pressure": "80",
                "True_Vertical_Depth": "5100",
                "Measured_Total_Depth": "5400",
            }
        ]
    ).to_excel(workbook, index=False)

    frame = read_completion_workbook(workbook)

    assert frame.loc[0, "API_Number"] == "3500323456"
    assert frame.loc[0, "Completion_No"] == "01"
    assert frame.loc[0, "Shut_In_Pressure"] == 125
    assert frame.loc[0, "True_Vertical_Depth"] == 5100


def test_read_completion_workbook_keeps_mixed_well_numbers_parquet_safe(tmp_path):
    workbook = tmp_path / "completions.xlsx"
    output = tmp_path / "normalized.parquet"
    pd.DataFrame(
        [
            {
                "API_Number": "3500323456",
                "Completion_No": "01",
                "Well_Number": 1,
                "Test_Date": "2024-01-15",
                "Shut_In_Pressure": "125",
                "Flow_Tubing_Pressure": None,
                "True_Vertical_Depth": "5100",
            },
            {
                "API_Number": "3500323457",
                "Completion_No": "01",
                "Well_Number": "1-21",
                "Test_Date": "2024-01-15",
                "Shut_In_Pressure": "125",
                "Flow_Tubing_Pressure": None,
                "True_Vertical_Depth": "5100",
            },
        ]
    ).to_excel(workbook, index=False)

    frame = read_completion_workbook(workbook)
    frame.to_parquet(output)
    round_trip = pd.read_parquet(output)

    assert list(round_trip["Well_Number"]) == ["1", "1-21"]


def test_build_pressure_observations_coerces_pressure_depth_and_test_year():
    completions = pd.DataFrame(
        [
            {
                "API_Number": "3500323456",
                "Completion_No": "01",
                "Well_Name": "PANHANDLE TEST",
                "Operator_Name": "DIRECT SOURCE ENERGY",
                "County": "TEXAS",
                "Formation_Name": "MORROW",
                "Test_Date": "2024-01-15",
                "Shut_In_Pressure": "125",
                "Flow_Tubing_Pressure": "80",
                "Gas_MCF_Per_Day": "2500",
                "Oil_BBL_Per_Day": "12",
                "Water_BBL_Per_Day": "3",
                "True_Vertical_Depth": "5100",
                "Formation_Depth": "5050",
                "Measured_Total_Depth": "5400",
                "Total_Depth": "5450",
            }
        ]
    )

    observations = build_pressure_observations(completions, SETTINGS)

    assert len(observations) == 1
    row = observations.iloc[0]
    assert row["state"] == "OK"
    assert row["well_key"] == "3500323456"
    assert row["api_number"] == "3500323456"
    assert row["completion_no"] == "01"
    assert row["test_year"] == 2024
    assert row["pressure_kind"] == "WHP_shut_in"
    assert row["pressure_psig_reported"] == 125
    assert row["pressure_psia"] == pytest.approx(139.7)
    assert row["reference_depth_ft"] == 5100
    assert row["reference_depth_source"] == "True_Vertical_Depth"
    assert row["gas_mcf_per_day"] == 2500
    assert row["is_earliest_observation"] is True


def test_build_pressure_observations_uses_flowing_pressure_when_shut_in_missing():
    completions = pd.DataFrame(
        [
            {
                "API_Number": "3500323456",
                "Completion_No": "02",
                "Well_Name": "PANHANDLE TEST",
                "Operator_Name": "DIRECT SOURCE ENERGY",
                "County": "TEXAS",
                "Formation_Name": "MORROW",
                "Test_Date": "2024-02-15",
                "Shut_In_Pressure": None,
                "Flow_Tubing_Pressure": "80",
                "True_Vertical_Depth": None,
                "Formation_Depth": "5050",
            }
        ]
    )

    observations = build_pressure_observations(completions, SETTINGS)

    assert len(observations) == 1
    row = observations.iloc[0]
    assert row["pressure_kind"] == "WHP_flowing_tubing"
    assert row["pressure_psig_reported"] == 80
    assert row["reference_depth_ft"] == 5050
    assert row["reference_depth_source"] == "Formation_Depth"


def test_build_pressure_observations_filters_unusable_rows_and_flags_earliest():
    completions = pd.DataFrame(
        [
            {
                "API_Number": "3500323456",
                "Completion_No": "02",
                "Well_Name": "SECOND",
                "Operator_Name": "DIRECT SOURCE ENERGY",
                "County": "TEXAS",
                "Formation_Name": "MORROW",
                "Test_Date": "2024-02-15",
                "Shut_In_Pressure": "90",
                "True_Vertical_Depth": "5000",
            },
            {
                "API_Number": "3500323456",
                "Completion_No": "01",
                "Well_Name": "FIRST",
                "Operator_Name": "DIRECT SOURCE ENERGY",
                "County": "TEXAS",
                "Formation_Name": "MORROW",
                "Test_Date": "2023-12-31",
                "Shut_In_Pressure": "100",
                "True_Vertical_Depth": "5000",
            },
            {
                "API_Number": "3509923456",
                "Completion_No": "01",
                "Well_Name": "NO PRESSURE",
                "Operator_Name": "DIRECT SOURCE ENERGY",
                "County": "BEAVER",
                "Formation_Name": "MORROW",
                "Test_Date": "2024-01-01",
                "Shut_In_Pressure": None,
                "Flow_Tubing_Pressure": None,
                "True_Vertical_Depth": "5000",
            },
            {
                "API_Number": "3513923456",
                "Completion_No": "01",
                "Well_Name": "NO DEPTH",
                "Operator_Name": "DIRECT SOURCE ENERGY",
                "County": "TEXAS",
                "Formation_Name": "MORROW",
                "Test_Date": "2024-01-01",
                "Shut_In_Pressure": "100",
                "True_Vertical_Depth": None,
            },
        ]
    )

    observations = build_pressure_observations(completions, SETTINGS)
    quality = build_quality_stats(completions, observations)

    assert list(observations["completion_no"]) == ["02", "01"]
    assert list(observations["is_earliest_observation"]) == [False, True]
    assert quality["input_rows"] == 4
    assert quality["curated_count"] == 2
    assert quality["filtered_missing_pressure_count"] == 1
    assert quality["filtered_missing_depth_count"] == 1
    assert quality["wells_with_pressure_observation"] == 1


def test_build_pressure_observations_filters_out_of_window_test_years():
    completions = pd.DataFrame(
        [
            {
                "API_Number": "3500323456",
                "Completion_No": "01",
                "Test_Date": "1900-01-01",
                "Shut_In_Pressure": "100",
                "Flow_Tubing_Pressure": None,
                "True_Vertical_Depth": "5000",
            },
            {
                "API_Number": "3500323457",
                "Completion_No": "01",
                "Test_Date": "2024-01-01",
                "Shut_In_Pressure": "100",
                "Flow_Tubing_Pressure": None,
                "True_Vertical_Depth": "5000",
            },
            {
                "API_Number": "3500323458",
                "Completion_No": "01",
                "Test_Date": "2205-01-01",
                "Shut_In_Pressure": "100",
                "Flow_Tubing_Pressure": None,
                "True_Vertical_Depth": "5000",
            },
        ]
    )

    observations = build_pressure_observations(completions, SETTINGS)
    quality = build_quality_stats(completions, observations, SETTINGS)

    assert list(observations["well_key"]) == ["3500323457"]
    assert quality["filtered_out_of_window_test_year_count"] == 2


@pytest.fixture
def completion():
    return pd.DataFrame(
        {
            "API_Number": ["3500323456"],
            "Completion_No": ["01"],
            "Test_Date": ["2020-01-01"],
            "Shut_In_Pressure": [1500],
            "Flow_Tubing_Pressure": [1000],
            "True_Vertical_Depth": [5000],
            "Formation_Depth": [4500],
        }
    )


@pytest.mark.parametrize("invalid", [True, "inf"])
@pytest.mark.parametrize(
    "column,gradient", [("True_Vertical_Depth", 0.33660), ("Shut_In_Pressure", 0.20294)]
)
def test_invalid_measurements_use_fallback(
    completion, column, invalid, gradient, tmp_path
):
    completion[column] = invalid
    path = tmp_path / "test.xlsx"
    completion.to_excel(path, index=False)
    for frame in (completion, read_completion_workbook(path)):
        obs = build_pressure_observations(frame, SETTINGS)
        assert obs.loc[0, "gradient_psi_ft"] == pytest.approx(gradient)


def test_grouped_pressure_in_workbook(completion, tmp_path):
    path = tmp_path / "test.xlsx"
    completion.assign(Shut_In_Pressure="1,500").to_excel(path, index=False)
    obs = build_pressure_observations(read_completion_workbook(path), SETTINGS)
    assert obs.loc[0, "gradient_psi_ft"] == pytest.approx(0.30294)
    malformed = completion.assign(Shut_In_Pressure="15,00")
    obs = build_pressure_observations(malformed, SETTINGS)
    assert obs.loc[0, "gradient_psi_ft"] == pytest.approx(0.20294)


def test_mixed_dates_preserve_earliest_test(completion, tmp_path):
    earlier = completion.assign(Test_Date="12/31/2019", Shut_In_Pressure=2800)
    rows = pd.concat([completion, earlier], ignore_index=True)
    path = tmp_path / "mixed.xlsx"
    rows.to_excel(path, index=False)
    for frame in (rows, read_completion_workbook(path)):
        obs = build_pressure_observations(frame, SETTINGS)
        first = obs[obs["is_earliest_observation"]]
        assert first["gradient_psi_ft"].item() == pytest.approx(0.56294)
        assert (
            build_quality_stats(frame, obs, SETTINGS)[
                "filtered_missing_test_date_count"
            ]
            == 0
        )


@pytest.mark.parametrize(
    "invalid",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2020, 1, 1),
        1j,
        "bad epoch",
    ],
    ids=repr,
)
def test_test_dates_requires_series_and_workbook_epoch(invalid):
    with pytest.raises((TypeError, ValueError)):
        _test_dates(pd.Series([np.int32(43831)]), epoch=invalid)
    with pytest.raises(TypeError):
        _test_dates(invalid)


@pytest.mark.parametrize("epoch,serial", [(WINDOWS_EPOCH, 43831), (MAC_EPOCH, 42369)])
def test_numeric_test_date_uses_workbook_epoch(completion, tmp_path, epoch, serial):
    path = tmp_path / "serial.xlsx"
    book = Workbook()
    book.epoch = epoch
    book.active.append(list(completion.columns))
    book.active.append(completion.assign(Test_Date=serial).iloc[0].tolist())
    book.save(path)
    frame = read_completion_workbook(path)
    assert frame.loc[0, "Test_Date"] == pd.Timestamp("2020-01-01")


@pytest.mark.parametrize("dtype", ["Float64", "Int64"])
def test_nullable_shut_in_uses_flowing_pressure(completion, dtype):
    completion["Shut_In_Pressure"] = pd.Series([pd.NA], dtype=dtype)
    obs = build_pressure_observations(completion, SETTINGS)
    assert obs.loc[0, "gradient_psi_ft"] == pytest.approx(0.20294)


def _two_tests(completion, dates):
    """Rows at 1500 and 2800 psig over 5000 ft TVD.

    Hand calculation, 14.7 psi atmospheric: (1500 + 14.7) / 5000 = 0.30294 and
    (2800 + 14.7) / 5000 = 0.56294 psi/ft.
    """
    rows = pd.concat([completion, completion], ignore_index=True)
    return rows.assign(Test_Date=dates, Shut_In_Pressure=[1500, 2800])


@pytest.mark.parametrize(
    "invalid",
    [
        "12:34",
        "9999-12-31",
        "0001-01-01",
        "01/01/0202",
        "2019-12-31T12:00:00-05:60",
        "2019-12-31T10:00:00Z-06:00",
        "2019-12-31T10:00:00+00:00-06:00",
        "2019-12-31T10:00:00-05:60-06:00",
        "2019-12-31T12:00:00-05:060",
        "2019-12-31T12:00:00-05:600",
        "2019-12-31T12:00:00-05:1",
        "2019-12-31T120000+05:059",
        "20191231120000-05:060",
        "2019-12-31 12-0560",
        "2019-12-31T12:00:00+05:90",
        "2019-12-31T12:00:00+0560",
    ],
)
@pytest.mark.parametrize("workbook", [False, True], ids=["frame", "workbook"])
def test_invalid_date_preserves_valid_test(completion, tmp_path, invalid, workbook):
    rows = _two_tests(completion, ["2020-01-01", invalid])
    if workbook:
        path = tmp_path / "mixed_dates.xlsx"
        rows.to_excel(path, index=False)
        rows = read_completion_workbook(path)
    obs = build_pressure_observations(rows, SETTINGS)
    assert obs["gradient_psi_ft"].tolist() == [pytest.approx(0.30294)]
    quality = build_quality_stats(rows, obs, SETTINGS)
    assert quality["filtered_missing_test_date_count"] == 1


@pytest.mark.parametrize(
    "december",
    [
        "2019-12-31T12:00:00Z",
        "2019-12-31 12:00:00-06",
        "2019-12-31T12:00:00-06:00",
        "Tue, 31 Dec 2019 12:00:00 -0600 (CST)",
    ],
)
def test_mixed_offsets_keep_reported_dates(completion, tmp_path, december):
    # -06 is PostgreSQL's whole-hour offset output (PostgreSQL docs, 8.5.2).
    rows = _two_tests(completion, ["2020-01-01", december])
    path = tmp_path / "mixed_offsets.xlsx"
    rows.to_excel(path, index=False)
    for frame in (rows, read_completion_workbook(path)):
        obs = build_pressure_observations(frame, SETTINGS)
        assert len(obs) == 2
        first = obs[obs["is_earliest_observation"].astype(bool)]
        assert first["test_date"].item() == pd.Timestamp("2019-12-31 12:00")
        assert first["gradient_psi_ft"].item() == pytest.approx(0.56294)


@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(True),
        None,
        np.nan,
        pd.NA,
        pd.NaT,
        np.ma.masked,
        np.timedelta64(43831, "D"),
        timedelta(days=43831),
        pd.Timedelta(days=43831),
        time(12, 34),
        complex(43831, 0),
        np.inf,
        "",
        "12:34",
        "2020",
        "Jan 2020",
        "15,00",
        "not a date",
        "2020-01-01T12:00:00+99:00",
    ],
    ids=repr,
)
def test_test_date_outside_domain_is_missing(completion, value):
    frame = completion.assign(Test_Date=pd.Series([value], dtype=object))
    obs = build_pressure_observations(frame, SETTINGS)
    assert obs.empty
    quality = build_quality_stats(frame, obs, SETTINGS)
    assert quality["filtered_missing_test_date_count"] == 1


@pytest.mark.parametrize(
    "value,expected",
    [
        (np.int32(43831), "2020-01-01"),
        (np.int64(43831), "2020-01-01"),
        (np.float64(43831.5), "2020-01-01 12:00"),
        (datetime(2020, 1, 1, 8), "2020-01-01 08:00"),
        (date(2020, 1, 1), "2020-01-01"),
        (np.datetime64("2020-01-01"), "2020-01-01"),
        (pd.Timestamp("2020-01-01 23:00", tz="America/Chicago"), "2020-01-01 23:00"),
        ("2020-01-01T23:00:00-06:00", "2020-01-01 23:00"),
        ("2020-01-01T23:00:00-05:59", "2020-01-01 23:00"),
        ("2020-01-01T23:00:00+2359", "2020-01-01 23:00"),
        ("2020-01-01 23:00:00-06", "2020-01-01 23:00"),
        ("31-Dec-2019", "2019-12-31"),
        ("1/2/2020", "2020-01-02"),
    ],
    ids=repr,
)
def test_test_date_domain_accepted(completion, value, expected):
    frame = completion.assign(Test_Date=pd.Series([value], dtype=object))
    obs = build_pressure_observations(frame, SETTINGS)
    assert obs.loc[0, "test_date"] == pd.Timestamp(expected)


def test_timezone_aware_test_date_column_keeps_wall_clock(completion):
    dates = pd.to_datetime(["2020-01-01 23:00"]).tz_localize("America/Chicago")
    obs = build_pressure_observations(completion.assign(Test_Date=dates), SETTINGS)
    assert obs.loc[0, "test_date"] == pd.Timestamp("2020-01-01 23:00")
    assert obs.loc[0, "test_year"] == 2020


def test_missing_test_date_column_rejected(completion):
    with pytest.raises(ValueError, match="Test_Date"):
        build_pressure_observations(completion.drop(columns="Test_Date"), SETTINGS)


# Values outside the measurement domain; they must count as missing, not as
# numbers. A date or duration cell (openpyxl returns datetime and timedelta)
# previously became nanoseconds: timedelta(seconds=1500) read as 1.5e12 psi.
NOT_MEASUREMENTS = [
    timedelta(seconds=1500),
    pd.Timedelta(seconds=1500),
    np.timedelta64(1500, "ns"),
    datetime(2020, 1, 1),
    date(2020, 1, 1),
    pd.Timestamp("2020-01-01"),
    np.datetime64("2020-01-01"),
    time(12, 0),
    complex(1500, 0),
    np.complex128(1500),
    np.ma.masked,
    "1500+0j",
    "15,00",
]

# Completion fixture: shut-in 1500, flowing 1000, TVD 5000, formation 4500,
# atmosphere 14.7 psi. An invalid TVD falls back to (1500 + 14.7) / 4500 =
# 0.336600; an invalid shut-in falls back to (1000 + 14.7) / 5000 = 0.20294.
FALLBACK = [("True_Vertical_Depth", 0.33660), ("Shut_In_Pressure", 0.20294)]


@pytest.mark.parametrize("invalid", NOT_MEASUREMENTS, ids=repr)
@pytest.mark.parametrize("column,gradient", FALLBACK)
def test_measurement_outside_domain_uses_fallback(
    completion, column, invalid, gradient
):
    frame = completion.assign(**{column: pd.Series([invalid], dtype=object)})
    obs = build_pressure_observations(frame, SETTINGS)
    assert obs.loc[0, "gradient_psi_ft"] == pytest.approx(gradient)


@pytest.mark.parametrize(
    "typed",
    [
        pd.to_timedelta([1500], unit="s"),
        pd.to_datetime(["2020-01-01"]),
        np.array([1500 + 0j]),
    ],
    ids=["timedelta64", "datetime64", "complex128"],
)
@pytest.mark.parametrize("column,gradient", FALLBACK)
def test_typed_non_measurement_column_uses_fallback(
    completion, column, typed, gradient
):
    obs = build_pressure_observations(completion.assign(**{column: typed}), SETTINGS)
    assert obs.loc[0, "gradient_psi_ft"] == pytest.approx(gradient)


@pytest.mark.parametrize(
    "invalid", [datetime(2020, 1, 1), timedelta(seconds=1500)], ids=repr
)
@pytest.mark.parametrize("column,gradient", FALLBACK)
def test_workbook_date_or_duration_cell_uses_fallback(
    completion, column, invalid, gradient, tmp_path
):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(list(completion.columns))
    row = completion.iloc[0].tolist()
    row[list(completion.columns).index(column)] = invalid
    sheet.append(row)
    path = tmp_path / "typed_cells.xlsx"
    workbook.save(path)
    obs = build_pressure_observations(read_completion_workbook(path), SETTINGS)
    assert obs.loc[0, "gradient_psi_ft"] == pytest.approx(gradient)


@pytest.mark.parametrize(
    "value",
    [np.int64(5000), np.uint16(5000), np.float32(5000), 5000.0, "5,000", " 5000 "],
    ids=repr,
)
def test_measurement_domain_accepted(completion, value):
    frame = completion.assign(True_Vertical_Depth=pd.Series([value], dtype=object))
    obs = build_pressure_observations(frame, SETTINGS)
    # (1500 + 14.7) / 5000 = 0.30294
    assert obs.loc[0, "gradient_psi_ft"] == pytest.approx(0.30294)
    assert obs.loc[0, "reference_depth_source"] == "True_Vertical_Depth"


def test_flowing_pressure_outside_domain_is_missing(completion):
    frame = completion.assign(
        Flow_Tubing_Pressure=pd.Series([timedelta(seconds=1000)], dtype=object)
    )
    obs = build_pressure_observations(frame, SETTINGS)
    assert pd.isna(obs.loc[0, "flow_tubing_pressure_psig"])


def test_duplicate_depth_column_in_frame_is_refused():
    """A frame with two True_Vertical_Depth columns is ambiguous, so refused."""
    frame = pd.DataFrame(
        [["3500323456", "01", 1000, 1500, "2020-01-01", 5000, 7500]],
        columns=sorted(CORE_COLUMNS) + ["True_Vertical_Depth"] * 2,
    )
    with pytest.raises(ValueError, match="repeats.*True_Vertical_Depth"):
        build_pressure_observations(frame, SETTINGS)


@pytest.mark.parametrize(
    "optional",
    [
        ["True_Vertical_Depth"],
        frozenset({"True_Vertical_Depth"}),
        "True_Vertical_Depth",
        np.int32(1),
        np.timedelta64(1, "D"),
        np.nan,
        True,
    ],
    ids=repr,
)
def test_validate_columns_refuses_non_set_optional(optional):
    with pytest.raises(TypeError):
        _validate_columns(tuple(CORE_COLUMNS), CORE_COLUMNS, "x", optional)


@pytest.mark.parametrize("name", ["", "  ", None, np.int32(1), np.nan, 1 + 0j])
def test_validate_columns_refuses_malformed_optional_names(name):
    with pytest.raises(ValueError):
        _validate_columns(tuple(CORE_COLUMNS), CORE_COLUMNS, "x", {name})


def test_validate_columns_optional_names_may_be_absent_or_single():
    header = tuple(sorted(CORE_COLUMNS)) + ("Formation_Depth", None, "Notes", "Notes")
    _validate_columns(header, CORE_COLUMNS, "x", set(READ_COLUMNS))
    _validate_columns(header, CORE_COLUMNS, "x", None)
