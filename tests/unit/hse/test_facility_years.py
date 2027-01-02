"""Synthetic BSEE structure rows for annual exposure by inferred tree type."""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from worldenergydata.hse import incident_facility_type as ift

COLUMNS = ["STRUC_TYPE_CODE", "INSTALL_DATE", "REMOVAL_DATE"]
ROWS = [
    ("SPAR", "12/31/2019", "1/1/2020"),
    ("FIXED", "1/1/2020", ""),
    ("SEMI", "2/29/2020", "2/29/2020"),
    ("FPSO", "", ""),
    ("MOPU", "12/31/2020", "1/1/2021"),
]


def test_facility_years_include_both_endpoints_and_sum_before_division():
    structures = pd.DataFrame(ROWS, columns=COLUMNS, index=[3, 3, 8, 1, 9])
    table = ift.facility_years_by_type(structures, "12/31/2020")
    assert table["year"].tolist() == [2020] * 3
    assert table["tree_type"].tolist() == ["dry", "wet", "other"]
    assert table["missing_install"].tolist() == [0, 1, 0]
    assert table["facility_days"].tolist() == [367, 1, 1]
    assert table["facility_years"].tolist() == [367 / 366, 1 / 366, 1 / 366]


def test_facility_years_stop_at_cutoff_and_exclude_outside_dates():
    structures = pd.DataFrame(ROWS, columns=COLUMNS)
    table = ift.facility_years_by_type(structures, "1/1/2021")
    assert table["facility_days"].tolist() == [1, 0, 1]
    assert table["facility_years"].tolist() == [1 / 365, 0, 1 / 365]
    early = ift.facility_years_by_type(structures, "2/28/2020")
    assert early["through"].tolist() == ["2020-02-28"] * 3
    assert early["facility_days"].tolist() == [60, 0, 0]


@pytest.mark.parametrize("column", COLUMNS)
def test_facility_years_require_each_column(column):
    structures = pd.DataFrame(ROWS, columns=COLUMNS).drop(columns=column)
    with pytest.raises(ValueError, match=column):
        ift.facility_years_by_type(structures, "12/31/2020")


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.ma.masked,
        np.nan,
        None,
        np.int32(2020),
        timedelta(days=1),
        np.timedelta64(1, "D"),
        datetime(2020, 1, 1),
        np.datetime64("2020-01-01"),
        1j,
        "garbage",
        "2/29/2021",
        "12/31/2999",
    ],
)
def test_facility_years_refuse_bad_inputs_even_on_excluded_rows(bad):
    structures = pd.DataFrame(ROWS, columns=COLUMNS, dtype=object)
    with pytest.raises(ValueError, match="structures"):
        ift.facility_years_by_type(bad, "1/1/2020")
    with pytest.raises(ValueError, match="through"):
        ift.facility_years_by_type(structures, bad)
    for column in COLUMNS:
        broken = structures.copy()
        broken.at[4, column] = bad
        with pytest.raises(ValueError, match=column):
            ift.facility_years_by_type(broken, "1/1/2020")


def test_facility_years_refuse_reversed_dates():
    structures = pd.DataFrame([("TLP", "1/2/2020", "1/1/2020")], columns=COLUMNS)
    with pytest.raises(ValueError, match="REMOVAL_DATE"):
        ift.facility_years_by_type(structures, "12/31/2020")


def test_facility_years_accept_first_bsee_day_and_blank_removal_column():
    structures = pd.DataFrame([(" caIs ", "1/1/1947", " ")], columns=COLUMNS)
    table = ift.facility_years_by_type(structures, "1/1/1947")
    assert table["facility_days"].tolist() == [1, 0, 0]
    with pytest.raises(ValueError, match="REMOVAL_DATE"):
        ift.facility_years_by_type(structures.assign(REMOVAL_DATE=np.nan), "1/1/1947")


def test_facility_years_refuse_cutoff_before_1947():
    structures = pd.DataFrame(ROWS, columns=COLUMNS)
    with pytest.raises(ValueError, match="through"):
        ift.facility_years_by_type(structures, "12/31/1946")


def _days(structures, through):
    return ift.facility_years_by_type(structures, through)["facility_days"].tolist()


def test_facility_years_admit_the_1942_install_in_the_bsee_file():
    # WC 45 A in mv_platstruc_structures.txt: FIXED, installed 1/1/1942, removed 8/5/2013.
    structures = pd.DataFrame([("FIXED", "1/1/1942", "8/5/2013")], columns=COLUMNS)
    assert _days(structures, "12/31/1947") == [365, 0, 0]
    assert _days(structures, "12/31/2012") == [366, 0, 0]
    # 2013: January 1 through August 5 is 31+28+31+30+31+30+31+5 = 217 days.
    assert _days(structures, "12/31/2013") == [217, 0, 0]
    assert _days(structures, "12/31/2014") == [0, 0, 0]
    early = structures.assign(INSTALL_DATE="12/31/1946", REMOVAL_DATE="")
    assert _days(early, "1/1/1947") == [1, 0, 0]
