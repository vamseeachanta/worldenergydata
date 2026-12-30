"""#1873: the financial pipeline must stop on invalid or missing production.

Two defects on main:
- ``run_analysis`` tested ``not validator.validate_production_data(df)``, but
  the method returns an ``(is_valid, errors)`` tuple, which is always truthy,
  so a failed check never stopped the run.
- ``validate_production_data`` used ``(df[col] < 0).any()``, which skips
  missing values, so NaN or ``pd.NA`` volumes passed as valid.
"""

import numpy as np
import pandas as pd
import pytest

from worldenergydata.bsee.analysis.financial.analyzer import FinancialAnalyzer
from worldenergydata.bsee.analysis.financial.validators import (
    DataValidator,
    validate_drilling_data,
    validate_production_data,
)

MONTHS = pd.to_datetime(["2024-01-01", "2024-02-01"])


def _analyzer(production, drilling=None):
    analyzer = object.__new__(FinancialAnalyzer)
    analyzer.validator = DataValidator()
    analyzer.load_data = lambda: (production, drilling)
    analyzer.processed = False

    def _process(*_args):
        analyzer.processed = True
        return {}

    analyzer.process_developments = _process
    return analyzer


def test_run_stops_on_negative_production():
    production = pd.DataFrame({"YearMonth": MONTHS, "OIL": [100.0, -5.0]})
    analyzer = _analyzer(production)
    result = analyzer.run_analysis(output_path="unused.xlsx")
    assert result.success is False
    assert "negative" in result.error_message
    assert analyzer.processed is False


def test_run_stops_on_negative_drilling_days():
    production = pd.DataFrame({"YearMonth": MONTHS, "OIL": [100.0, 50.0]})
    drilling = pd.DataFrame({"DRILL_DAYS": [30, -1]})
    analyzer = _analyzer(production, drilling)
    result = analyzer.run_analysis(output_path="unused.xlsx")
    assert result.success is False
    assert "DRILL_DAYS" in result.error_message
    assert analyzer.processed is False


@pytest.mark.parametrize(
    "column",
    [
        pd.Series([100.0, np.nan]),
        pd.Series([100.0, pd.NA], dtype="Float64"),
        pd.Series([100, pd.NA], dtype="Int64"),
    ],
    ids=["nan", "Float64-NA", "Int64-NA"],
)
def test_missing_volume_is_not_valid(column):
    df = pd.DataFrame({"YearMonth": MONTHS, "OIL": column})
    is_valid, errors = validate_production_data(df)
    assert is_valid is False
    assert any("missing" in e and "OIL" in e for e in errors)


def test_nullable_arithmetic_nan_stops_analysis():
    oil = pd.Series([100, 0], dtype="Float64") / pd.Series([1, 0], dtype="Float64")
    analyzer = _analyzer(pd.DataFrame({"YearMonth": MONTHS, "OIL": oil}))
    result = analyzer.run_analysis(output_path="unused.xlsx")
    assert analyzer.processed is False
    assert "1 missing" in result.error_message


@pytest.mark.parametrize("name", ["OIL", "OIL_BBL"])
@pytest.mark.parametrize("volumes, count", [([100.0, pd.NA], 1), ([None, None], 2)])
def test_missing_object_volumes_fail_comprehensive_validation(name, volumes, count):
    df = pd.DataFrame({"YearMonth": MONTHS, name: volumes})
    report = DataValidator().run_comprehensive_validation({"production": df})
    assert report["all_valid"] is False
    assert any(f"'{name}' has {count} missing" in e for e in report["errors"])


def test_fully_missing_volume_column_is_not_valid():
    df = pd.DataFrame({"YearMonth": MONTHS, "OIL": [np.nan, np.nan]})
    is_valid, errors = validate_production_data(df)
    assert is_valid is False
    assert any("2 missing" in e for e in errors)


def test_negative_nullable_volume_with_missing_value_is_caught():
    df = pd.DataFrame(
        {"YearMonth": MONTHS, "OIL": pd.Series([-5, pd.NA], dtype="Int64")}
    )
    is_valid, errors = validate_production_data(df)
    assert is_valid is False
    assert any("negative" in e for e in errors)
    assert any("missing" in e for e in errors)


def test_int32_volumes_stay_valid():
    df = pd.DataFrame({"YearMonth": MONTHS, "OIL": np.array([100, 0], dtype=np.int32)})
    assert validate_production_data(df) == (True, [])


def test_int32_negative_drilling_days_caught():
    df = pd.DataFrame({"DRILL_DAYS": np.array([30, -2], dtype=np.int32)})
    is_valid, errors = validate_drilling_data(df)
    assert is_valid is False


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(False),
        np.timedelta64(1, "D"),
        np.datetime64("2024-01-01"),
        1 + 2j,
    ],
)
def test_non_volume_scalars_are_not_converted_to_barrels(bad):
    df = pd.DataFrame({"YearMonth": MONTHS, "OIL": [bad, bad]})
    valid, errors = validate_production_data(df)
    assert not valid
    assert any("OIL" in error for error in errors)


def test_non_dataframe_production_is_invalid():
    valid, errors = validate_production_data(None)
    assert not valid
    assert any("DataFrame" in error for error in errors)
