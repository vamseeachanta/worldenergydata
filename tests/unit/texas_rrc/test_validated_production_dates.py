"""Validated Texas RRC production keeps its dated rows (refs #2502).

The processor writes every production date as ``YYYY-MM``. The validator
could not parse that form, so ``process(..., validate=True)`` (the default,
used by ``TexasRRCAnalysis``) dropped every dated row as invalid and the
district totals came out empty. The same production read with and without
validation must give the same totals.
"""

import pandas as pd

from worldenergydata.texas_rrc.analysis.texas_rrc_analysis import TexasRRCAnalysis
from worldenergydata.texas_rrc.processors.production_processor import (
    ProductionProcessor,
)
from worldenergydata.texas_rrc.validators import TexasDataValidator

RECORDS = [
    {"district": "01", "production_date": "202301", "oil_production": "100"},
    {"district": "01", "production_date": "202302", "oil_production": "200"},
    {"district": "02", "production_date": "2023-03", "oil_production": "50"},
]


def test_validator_accepts_the_processor_month_format():
    assert TexasDataValidator().validate_date_range("2023-01", min_year=1900) == (
        True,
        None,
    )


def test_validator_still_rejects_an_invalid_month():
    ok, _ = TexasDataValidator().validate_date_range("2023-13", min_year=1900)
    assert not ok


def test_validated_dataframe_keeps_dated_rows():
    frame = pd.DataFrame(RECORDS)
    checked = ProductionProcessor().process(frame, validate=True)
    unchecked = ProductionProcessor().process(frame, validate=False)
    assert len(checked) == 3
    assert checked["oil_production"].sum() == unchecked["oil_production"].sum() == 350


def test_validated_records_keep_dated_rows():
    processor = ProductionProcessor()
    checked = processor.process([dict(r) for r in RECORDS], validate=True)
    assert len(checked) == 3
    assert processor.stats["records_invalid"] == 0


def test_analysis_district_totals_equal_the_record_sum():
    analysis = TexasRRCAnalysis(production_processor=ProductionProcessor())
    result = analysis._production_analysis(
        {"production": {"records": [dict(r) for r in RECORDS]}}, "district", {}
    )
    assert result["total_records"] == 3
    totals = result["aggregated_data"].set_index("district")["oil_production"]
    assert totals.to_dict() == {"01": 300.0, "02": 50.0}


# --- After-merge read of #2622 (Codex Acma, 23 Dec 2026), point 1 -------------
# The month-only branch must parse the whole input. A malformed month such as
# "2023-01Tgarbage" passes through the processor unchanged and must still be
# refused, or its oil is counted in the district and lease totals.

import math

import numpy as np
import pytest

MALFORMED_MONTHS = [
    "2023-01Tgarbage",
    "2023-01T",
    "2023-01 ",
    "2023-1",
    "2023-01x",
    " 2023-01",
]


def _with_leases():
    return [dict(r, lease_number=k) for r, k in zip(RECORDS, ["111", "111", "222"])]


def _with_a_garbage_row():
    rows = _with_leases()
    rows.append(dict(rows[0], production_date="2023-01Tgarbage", oil_production="75"))
    return rows


@pytest.mark.parametrize("value", MALFORMED_MONTHS)
def test_validator_refuses_a_malformed_month(value):
    ok, error = TexasDataValidator().validate_date_range(value, min_year=1900)
    assert not ok, value
    assert error


@pytest.mark.parametrize(
    "value",
    [
        "2023-01",
        "1900-01",
        "2023-12",
        "2023-01-15",
        "2023-01-15T10:30:00",
        "01/15/2023",
        "20230115",
        "01-15-2023",
    ],
)
def test_validator_still_accepts_months_and_full_dates(value):
    assert TexasDataValidator().validate_date_range(value, min_year=1900) == (
        True,
        None,
    )


@pytest.mark.parametrize("value", ["2023-00", "2023-13", "1899-12", "9999-01"])
def test_validator_refuses_out_of_range_months(value):
    ok, _ = TexasDataValidator().validate_date_range(value, min_year=1900)
    assert not ok


@pytest.mark.parametrize("value", [None, "", float("nan"), np.int64(202301)])
def test_validator_refuses_non_string_or_empty_dates_without_raising(value):
    ok, error = TexasDataValidator().validate_date_range(value, min_year=1900)
    assert not ok
    assert error


def test_records_drop_a_garbage_month_and_keep_totals():
    processor = ProductionProcessor()
    checked = processor.process(_with_a_garbage_row(), validate=True)
    assert len(checked) == 3
    assert processor.stats["records_invalid"] == 1
    district = processor.aggregate_by_district(checked)
    lease = processor.aggregate_by_lease(checked)
    assert district.set_index("district")["oil_production"].to_dict() == {
        "01": 300.0,
        "02": 50.0,
    }
    assert lease.set_index("lease_number")["oil_production"].to_dict() == {
        "111": 300.0,
        "222": 50.0,
    }


def test_dataframe_drops_a_garbage_month_and_keeps_totals():
    processor = ProductionProcessor()
    checked = processor.process(pd.DataFrame(_with_a_garbage_row()), validate=True)
    assert len(checked) == 3
    assert processor.stats["records_invalid"] == 1
    assert checked["oil_production"].sum() == 350
    district = processor.aggregate_by_district(checked)
    assert district.set_index("district")["oil_production"].to_dict() == {
        "01": 300.0,
        "02": 50.0,
    }


def test_dataframe_with_nan_and_numpy_integer_dates():
    frame = pd.DataFrame(
        {
            "district": ["01", "01", "02"],
            "production_date": [np.int64(202301), np.nan, "2023-03"],
            "oil_production": [np.int64(100), np.int64(200), np.int64(50)],
        },
        dtype=object,
    )
    processor = ProductionProcessor()
    checked = processor.process(frame, validate=True)
    # The NaN date becomes None and is not date-checked; the NumPy integer
    # becomes "2023-01". All three rows are kept, as without validation.
    assert len(checked) == 3
    assert processor.stats["records_invalid"] == 0
    assert checked["production_date"].tolist()[0] == "2023-01"
    assert checked["production_date"].tolist()[1] is None
    assert checked["oil_production"].sum() == 350


def test_dataframe_without_a_date_column_keeps_rows():
    frame = pd.DataFrame(RECORDS).drop(columns="production_date")
    processor = ProductionProcessor()
    checked = processor.process(frame, validate=True)
    assert len(checked) == 3
    assert not math.isnan(checked["oil_production"].sum())
    assert checked["oil_production"].sum() == 350
