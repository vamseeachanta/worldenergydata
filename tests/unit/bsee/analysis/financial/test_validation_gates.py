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


def test_table_without_a_volume_column_is_refused():
    frame = pd.DataFrame(
        {"YearMonth": pd.to_datetime(["2024-01-01"]), "LEASE_NUM": ["G00001"]}
    )
    assert validate_production_data(frame) == (False, ["No production volume column"])


@pytest.mark.parametrize("volume", [float("inf"), float("-inf"), "inf"])
def test_infinite_volume_is_refused(volume):
    frame = pd.DataFrame(
        {
            "YearMonth": pd.to_datetime(["2024-01-01"]),
            "LEASE_NUM": ["G00001"],
            "OIL_BBL": pd.array([volume], dtype="object"),
        }
    )
    assert validate_production_data(frame) == (
        False,
        ["Column 'OIL_BBL' contains 1 production values that are not finite"],
    )


def test_zero_volume_stays_valid():
    assert validate_production_data(_production([0.0])) == (True, [])


@pytest.mark.parametrize("column", ["DRILL_DAYS", "COMP_DAYS"])
@pytest.mark.parametrize("days", [float("inf"), float("-inf")])
def test_infinite_days_are_refused(column, days):
    assert validate_drilling_data(pd.DataFrame({column: [3.0, days]})) == (
        False,
        [f"{column} contains 1 values that are not finite"],
    )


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


class _Recorder:
    """Stands in for the CLI logger and keeps (level, message) pairs."""

    def __init__(self):
        self.records = []

    def __getattr__(self, level):
        if level.startswith("_"):
            raise AttributeError(level)
        return lambda message, *args, **kwargs: self.records.append((level, message))

    def lines(self, level):
        return [message for lvl, message in self.records if lvl == level]


@pytest.fixture
def recorder(monkeypatch):
    instance = _Recorder()
    monkeypatch.setattr(cli_interface, "logger", instance)
    return instance


def _mock_load(monkeypatch, production, drilling):
    monkeypatch.setattr(
        cli_interface.FinancialAnalyzer,
        "load_data",
        lambda self: (production, drilling),
    )


def test_cli_validate_reports_the_actual_errors(tmp_path, monkeypatch, recorder):
    _mock_load(
        monkeypatch,
        _production([10.0, -5.0]),
        pd.DataFrame({"DRILL_DAYS": ["12", "n/a"]}),
    )
    config = analyzer_module.AnalysisConfig(
        input_path=str(tmp_path), output_path=str(tmp_path / "out.xlsx")
    )
    assert cli_interface.validate_data(config) == 1
    # Failures are logged at ERROR, so they show at the default WARNING level.
    errors = recorder.lines("error")
    assert "❌ Data validation failed!" in errors
    assert "   Column 'MON_O_PROD_VOL' contains negative production values" in errors
    assert "   DRILL_DAYS contains 1 values that are not numbers" in errors
    assert not any("passed" in line for _, line in recorder.records)


VALIDATE_ONLY = ["--input-directory", ".", "--validate-only"]


def test_cli_exit_status_is_nonzero_for_invalid_data(monkeypatch, recorder):
    _mock_load(
        monkeypatch,
        _production([10.0, -5.0]),
        pd.DataFrame({"DRILL_DAYS": ["12", "n/a"]}),
    )
    assert cli_interface.main(VALIDATE_ONLY) == 1
    errors = recorder.lines("error")
    assert "   DRILL_DAYS contains 1 values that are not numbers" in errors


def test_cli_exit_status_is_nonzero_when_loading_fails(monkeypatch, recorder):
    def broken(self):
        raise OSError("production file not found")

    monkeypatch.setattr(cli_interface.FinancialAnalyzer, "load_data", broken)
    assert cli_interface.main(VALIDATE_ONLY) == 1
    message = "❌ Validation error: production file not found"
    assert recorder.lines("error") == [message]


def test_cli_exit_status_is_zero_for_valid_data(monkeypatch, recorder):
    _mock_load(monkeypatch, _production([10.0, 0.0]), None)
    assert cli_interface.main(VALIDATE_ONLY) == 0
    assert "✅ Data validation passed!" in recorder.lines("info")
    assert recorder.lines("error") == []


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


# --- The real pipeline: loader interface, calculation and summary (r2 review) ---
#
# Parameters: mid oil price 75 USD/bbl, royalty 1 - 0.875 = 0.125, tax 0.35,
# subsea variable OPEX 16 USD/bbl, MODU dayrate 250,000 USD/day, discount
# 10 %/yr, so the monthly factor is v = 1.1 ** (1 / 12); the first month is
# undiscounted. Per month: net cash flow = bbl x 75 x 0.875 - bbl x 16.
# 10 bbl: 656.25 - 160 = 496.25 USD. 20 bbl: 1312.5 - 320 = 992.5 USD.

V = 1.1 ** (1 / 12)


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    """The real analyzer; only the Excel report is not written."""
    config = analyzer_module.AnalysisConfig(
        input_path=str(tmp_path), output_path=str(tmp_path / "out.xlsx")
    )
    instance = analyzer_module.FinancialAnalyzer(config)
    monkeypatch.setattr(instance, "generate_report", lambda results, path: path)
    return instance


def _oil(months, volumes):
    return pd.DataFrame(
        {
            "YearMonth": pd.to_datetime(months),
            "API_WELL_NUMBER": ["608124003300"] * len(months),
            "LEASE_NUM": ["G00001"] * len(months),
            "OIL_BBL": volumes,
        }
    )


def test_one_month_reaches_a_real_calculation(pipeline, monkeypatch):
    # The reviewer's case: one January 2024 row of 10 bbl and no drilling.
    monkeypatch.setattr(
        pipeline, "load_data", lambda: (_oil(["2024-01-01"], [10.0]), None)
    )
    result = pipeline.run_analysis()
    assert result.success is True, result.error_message
    assert result.metrics_summary["successful_count"] == 1
    metrics = result.development_results["All_Leases"]["metrics"]
    assert metrics["npv"] == pytest.approx(496.25)
    assert metrics["total_oil_bbls"] == pytest.approx(10.0)
    assert result.metrics_summary["total_npv"] == pytest.approx(496.25)
    first_oil = result.development_results["All_Leases"]["first_oil"]
    assert first_oil == pd.Timestamp("2024-01-01")
    assert result.warnings == [analyzer_module.NO_DRILLING_WARNING]


def test_drilling_days_become_capex_and_npv_is_discounted(pipeline, monkeypatch):
    # December 2023: 2 drilling + 1 completion day x 250,000 = 750,000 CAPEX,
    # tax saving 0.35 x 750,000 = 262,500, net cash flow -487,500 USD.
    drilling = pd.DataFrame(
        {
            "YearMonth": pd.to_datetime(["2023-12-01"]),
            "API_WELL_NUMBER": ["608124003300"],
            "DRILL_DAYS": [2.0],
            "COMP_DAYS": [1.0],
        }
    )
    production = _oil(["2024-01-01", "2024-02-01"], [10.0, 20.0])
    monkeypatch.setattr(pipeline, "load_data", lambda: (production, drilling))
    result = pipeline.run_analysis()
    assert result.success is True, result.error_message
    metrics = result.development_results["All_Leases"]["metrics"]
    assert metrics["total_capex"] == pytest.approx(750_000.0)
    assert metrics["total_oil_bbls"] == pytest.approx(30.0)
    assert metrics["total_revenue"] == pytest.approx(30 * 75.0)
    assert metrics["total_opex"] == pytest.approx(30 * 16.0)
    # -487,500 + 496.25 / v + 992.5 / v**2 = -486,030.82 USD
    assert metrics["npv"] == pytest.approx(-487_500 + 496.25 / V + 992.5 / V**2)
    assert metrics["npv"] == pytest.approx(-486_030.82, abs=0.01)
    assert result.warnings == []


def test_run_fails_when_every_development_fails(pipeline, monkeypatch):
    # February is missing between January and March: the calculator refuses
    # the stream, so no development is evaluated.
    production = _oil(["2024-01-01", "2024-03-01"], [10.0, 20.0])
    monkeypatch.setattr(pipeline, "load_data", lambda: (production, None))
    result = pipeline.run_analysis()
    assert result.success is False
    assert result.error_message.startswith(
        "No development was evaluated: All_Leases: production not established"
    )


def test_load_data_uses_the_loader_interface(pipeline, monkeypatch):
    def load_production_data(dev_name=None):  # the loader takes no dates
        return _oil(["2019-12-01", "2020-01-01"], [5.0, 10.0])

    monkeypatch.setattr(
        pipeline.data_loader, "load_production_data", load_production_data
    )
    production, drilling = pipeline.load_data()
    # The default period starts on 2020-01-01; no drilling workbook is set.
    assert production["YearMonth"].tolist() == [pd.Timestamp("2020-01-01")]
    assert drilling is None


def test_load_data_reads_a_configured_drilling_workbook(pipeline, monkeypatch):
    monthly = pd.DataFrame(
        {
            "YearMonth": pd.to_datetime(["2020-02-01"]),
            "API_WELL_NUMBER": ["608124003300"],
            "DRILL_DAYS": [3.0],
            "COMP_DAYS": [1.0],
        }
    )
    paths = []
    monkeypatch.setattr(
        pipeline.data_loader,
        "load_production_data",
        lambda dev_name=None: _oil(["2020-01-01"], [10.0]),
    )
    monkeypatch.setattr(
        pipeline.data_loader,
        "load_drilling_completion_data",
        lambda path: paths.append(path) or (monthly, pd.DataFrame()),
    )
    pipeline.config.drilling_path = "dc.xlsx"
    _, drilling = pipeline.load_data()
    assert paths == ["dc.xlsx"]
    assert drilling["DRILL_DAYS"].tolist() == [3.0]


@pytest.mark.parametrize("npv", [pd.NA, "1.0", float("inf"), None])
def test_summary_and_warning_for_an_npv_that_is_not_a_number(
    pipeline, monkeypatch, npv
):
    monkeypatch.setattr(
        pipeline, "load_data", lambda: (_oil(["2024-01-01"], [10.0]), None)
    )
    monkeypatch.setattr(
        pipeline,
        "process_developments",
        lambda production, drilling: {"A": {"metrics": {"npv": npv}}},
    )
    result = pipeline.run_analysis()
    assert result.success is True, result.error_message
    assert result.metrics_summary["total_npv"] is None
    assert result.metrics_summary["not_evaluated"]["total_npv"] == ["A"]
    assert result.warnings == [
        analyzer_module.NO_DRILLING_WARNING,
        "Development A has no finite NPV",
    ]
