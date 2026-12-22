"""The financial pipeline stops on failed input validation (refs #1873).

``DataValidator.validate_production_data`` returns ``(is_valid, errors)``.
The analyzer tested the tuple itself, which is always truthy, so negative or
missing production reached the cash-flow calculation. The results check it
called afterwards did not exist, so every run ended as a failure after the
work was done. All values below are synthetic.
"""

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.financial import analyzer as analyzer_module
from worldenergydata.bsee.analysis.financial.validators import (
    DataValidator,
    validate_drilling_data,
    validate_production_data,
)


def _production(volumes, dtype="float64"):
    return pd.DataFrame(
        {
            "YearMonth": pd.to_datetime(["2024-01-01"] * len(volumes)),
            "LEASE_NUM": ["G00001"] * len(volumes),
            "MON_O_PROD_VOL": pd.array(volumes, dtype=dtype),
        }
    )


@pytest.fixture
def analyzer(tmp_path, monkeypatch):
    config = analyzer_module.AnalysisConfig(
        input_path=str(tmp_path), output_path=str(tmp_path / "out.xlsx")
    )
    instance = analyzer_module.FinancialAnalyzer(config)
    processed = []
    monkeypatch.setattr(
        instance,
        "process_developments",
        lambda production, drilling: processed.append(production)
        or {"A": {"metrics": {"npv": 1.0}}},
    )
    monkeypatch.setattr(instance, "generate_report", lambda results, path: path)
    monkeypatch.setattr(instance, "_calculate_summary_metrics", lambda results: {})
    return instance, processed


@pytest.mark.parametrize(
    "volumes, dtype, message",
    [
        ([10.0, -5.0], "float64", "negative"),
        ([10.0, None], "Float64", "missing"),
        ([10.0, float("nan")], "float64", "missing"),
    ],
)
def test_invalid_production_stops_before_calculation(
    analyzer, monkeypatch, volumes, dtype, message
):
    instance, processed = analyzer
    monkeypatch.setattr(
        instance, "load_data", lambda: (_production(volumes, dtype), None)
    )
    result = instance.run_analysis()
    assert result.success is False
    assert "Production data validation failed" in result.error_message
    assert message in result.error_message
    assert processed == []


def test_valid_production_reaches_calculation(analyzer, monkeypatch):
    instance, processed = analyzer
    monkeypatch.setattr(instance, "load_data", lambda: (_production([10.0]), None))
    result = instance.run_analysis()
    assert len(processed) == 1
    assert result.success is True, result.error_message


def test_nullable_missing_volume_is_reported():
    """pd.NA < 0 is NA, and any() skips it; the missing cell must still show."""
    valid, errors = validate_production_data(_production([1.0, None], "Float64"))
    assert valid is False
    assert errors == ["Column 'MON_O_PROD_VOL' contains 1 missing production values"]


def test_unreadable_drilling_days_are_reported():
    frame = pd.DataFrame({"DRILL_DAYS": ["12", "n/a"], "COMP_DAYS": [3, 4]})
    valid, errors = validate_drilling_data(frame)
    assert valid is False
    assert errors == ["DRILL_DAYS contains 1 values that are not numbers"]


def test_blank_drilling_days_stay_allowed():
    """A blank day count is unknown, not unreadable; it is not a number error."""
    frame = pd.DataFrame({"DRILL_DAYS": [12.0, None]})
    assert validate_drilling_data(frame) == (True, [])


def test_results_check_flags_failed_developments():
    validator = DataValidator()
    assert validator.validate_results({"A": {"metrics": {"npv": 1.0}}}) is True
    assert validator.validate_results({"B": {"error": "no production"}}) is False
    assert (
        validator.validate_results({"C": {"metrics": {"npv": float("nan")}}}) is False
    )
