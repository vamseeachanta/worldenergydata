"""The financial pipeline stops on failed input validation (refs #1873).

``DataValidator.validate_production_data`` returns ``(is_valid, errors)``.
The analyzer tested the tuple itself, which is always truthy, so negative or
missing production reached the cash-flow calculation. The results check it
called afterwards did not exist, so every run ended as a failure after the
work was done. All values below are synthetic.

Expected counts are by inspection of each input list: [10, -5] has one
negative, [10, None] and [10, NaN] one missing value each, ["12", "n/a"] one
value that is not a number, and [3, 4] none of these.
"""

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.financial import analyzer as analyzer_module
from worldenergydata.bsee.analysis.financial import cli_interface
from worldenergydata.bsee.analysis.financial.validators import (
    DataValidator,
    validate_drilling_data,
    validate_production_data,
)


def _production(volumes, dtype="float64", **extra):
    frame = pd.DataFrame(
        {
            "YearMonth": pd.to_datetime(["2024-01-01"] * len(volumes)),
            "LEASE_NUM": ["G00001"] * len(volumes),
            "MON_O_PROD_VOL": pd.array(volumes, dtype=dtype),
        }
    )
    for name, values in extra.items():
        frame[name] = values
    return frame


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
        lambda production, drilling: (
            processed.append(production) or {"A": {"metrics": {"npv": 1.0}}}
        ),
    )
    monkeypatch.setattr(instance, "generate_report", lambda results, path: path)
    monkeypatch.setattr(instance, "_calculate_summary_metrics", lambda results: {})
    return instance, processed


@pytest.mark.parametrize(
    "volumes, dtype, message",
    [
        ([10.0, -5.0], "float64", "negative production values"),
        ([10.0, None], "Float64", "1 missing production values"),
        ([10.0, float("nan")], "float64", "1 missing production values"),
        # Volumes read as text keep the object dtype; they are still checked.
        (["10", None], "object", "1 missing production values"),
        (["10", "-5"], "object", "negative production values"),
        (["10", ""], "object", "1 missing production values"),
        (["10", "n/a"], "object", "1 production values that are not numbers"),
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


@pytest.mark.parametrize("dtype", ["float64", "object"])
def test_valid_production_reaches_calculation(analyzer, monkeypatch, dtype):
    instance, processed = analyzer
    volumes = [10.0, 0.0] if dtype == "float64" else ["10", " 0 "]
    monkeypatch.setattr(
        instance, "load_data", lambda: (_production(volumes, dtype), None)
    )
    result = instance.run_analysis()
    assert len(processed) == 1
    assert result.success is True, result.error_message


def test_missing_numeric_metadata_is_not_missing_production():
    """Only volume columns are production; a blank day count is not."""
    frame = _production([10.0, 20.0], DAYS_ON_PROD=[30.0, None])
    assert validate_production_data(frame) == (True, [])


def test_wide_table_checks_every_well_column_whatever_its_dtype():
    frame = pd.DataFrame(
        {
            "YearMonth": pd.to_datetime(["2024-01-01", "2024-02-01"]),
            "WELL_A": [1.0, 2.0],
            "WELL_B": pd.array(["3", None], dtype="object"),
        }
    )
    valid, errors = validate_production_data(frame)
    assert valid is False
    assert errors == ["Column 'WELL_B' contains 1 missing production values"]


def test_nullable_missing_volume_is_reported():
    """pd.NA < 0 is NA, and any() skips it; the missing cell must still show."""
    valid, errors = validate_production_data(_production([1.0, None], "Float64"))
    assert valid is False
    assert errors == ["Column 'MON_O_PROD_VOL' contains 1 missing production values"]


@pytest.mark.parametrize("column", ["DRILL_DAYS", "COMP_DAYS"])
@pytest.mark.parametrize(
    "values, expected",
    [
        (["12", "n/a"], ["{col} contains 1 values that are not numbers"]),
        ([12.0, -1.0], ["{col} contains negative values"]),
        (["12", "-1"], ["{col} contains negative values"]),
        ([3, 4], []),
        # Blank day counts are unknown and stay allowed, as text or as null.
        (["12", ""], []),
        (["12", "   "], []),
        (["12", None], []),
        ([12.0, float("nan")], []),
        (pd.array([12, None], dtype="Int64"), []),
    ],
)
def test_day_columns(column, values, expected):
    frame = pd.DataFrame({column: values})
    valid, errors = validate_drilling_data(frame)
    assert errors == [e.format(col=column) for e in expected]
    assert valid is (not expected)


@pytest.mark.parametrize(
    "days, message",
    [
        (["12", "n/a"], "DRILL_DAYS contains 1 values that are not numbers"),
        ([12.0, -1.0], "DRILL_DAYS contains negative values"),
    ],
)
def test_invalid_drilling_stops_before_calculation(
    analyzer, monkeypatch, days, message
):
    instance, processed = analyzer
    drilling = pd.DataFrame({"DRILL_DAYS": days, "COMP_DAYS": [3, 4]})
    monkeypatch.setattr(
        instance, "load_data", lambda: (_production([10.0, 20.0]), drilling)
    )
    result = instance.run_analysis()
    assert result.success is False
    assert result.error_message.endswith(f"Drilling data validation failed: {message}")
    assert processed == []


def test_valid_drilling_with_blank_days_reaches_calculation(analyzer, monkeypatch):
    instance, processed = analyzer
    drilling = pd.DataFrame({"DRILL_DAYS": ["12", ""], "COMP_DAYS": [3, None]})
    monkeypatch.setattr(
        instance, "load_data", lambda: (_production([10.0, 20.0]), drilling)
    )
    result = instance.run_analysis()
    assert result.success is True, result.error_message
    assert len(processed) == 1


def test_cli_validate_reports_the_actual_errors(tmp_path, monkeypatch):
    production = _production([10.0, -5.0])
    drilling = pd.DataFrame({"DRILL_DAYS": ["12", "n/a"]})
    monkeypatch.setattr(
        cli_interface.FinancialAnalyzer,
        "load_data",
        lambda self: (production, drilling),
    )
    lines = []

    class Recorder:
        def info(self, message, *args, **kwargs):
            lines.append(message)

    monkeypatch.setattr(cli_interface, "logger", Recorder())
    config = analyzer_module.AnalysisConfig(
        input_path=str(tmp_path), output_path=str(tmp_path / "out.xlsx")
    )
    cli_interface.validate_data(config)
    assert "❌ Data validation failed!" in lines
    assert "   Column 'MON_O_PROD_VOL' contains negative production values" in lines
    assert "   DRILL_DAYS contains 1 values that are not numbers" in lines
    assert not any("passed" in line for line in lines)


@pytest.mark.parametrize(
    "result, expected",
    [
        ({"metrics": {"npv": 1.0}}, True),
        ({"metrics": {"npv": 0}}, True),
        ({"error": "no production"}, False),
        ({"metrics": {"npv": float("nan")}}, False),
        ({"metrics": {"npv": float("inf")}}, False),
        ({"metrics": {"npv": None}}, False),
        ({"metrics": {"npv": pd.NA}}, False),
        ({"metrics": {"npv": "1.0"}}, False),
        ({"metrics": {}}, False),
    ],
)
def test_results_check_flags_failed_developments(result, expected):
    validator = DataValidator()
    assert validator.validate_results({"A": result}) is expected
    warnings = validator._validation_report["warnings"]
    assert len(warnings) == (0 if expected else 1)
    if not expected:
        assert warnings[0].startswith("Development A ")
