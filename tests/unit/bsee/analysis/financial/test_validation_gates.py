"""The financial pipeline stops on failed input validation (refs #1873).

``DataValidator.validate_production_data`` returns ``(is_valid, errors)``.
The analyzer tested the tuple itself, which is always truthy, so a run that
got past loading passed negative or missing production on to the
calculation. On main the production loader itself failed (APIData has no
production reader), so no real run got that far; the tests below that read
files go through the real loader. All values below are synthetic.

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


NO_OIL = (
    "No oil volume column (OIL_BBL or MON_O_PROD_VOL); "
    "gas or water volumes are not oil"
)


@pytest.mark.parametrize(
    "columns",
    [
        {"LEASE_NUM": ["G00001"]},
        # r3 review: an API number was summed as 608,124,003,300 bbl of oil.
        {"LEASE_NUM": ["G00001"], "API": ["608124003300"]},
        {"LEASE_NUM": ["G00001"], "API12": ["608124003300"]},
        # A wide table (one column per well) is not read any more.
        {"WELL_A": [10.0], "WELL_B": [20.0]},
        {"GAS_MCF": [10.0]},
    ],
)
def test_table_without_an_oil_column_is_refused(columns):
    frame = pd.DataFrame({"YearMonth": pd.to_datetime(["2024-01-01"]), **columns})
    assert validate_production_data(frame) == (False, [NO_OIL])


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


def test_a_missing_month_stops_the_run(pipeline, monkeypatch):
    # February is missing between January and March. The calculator refused
    # the stream; since r4 the shared input check (the one --validate-only
    # runs) stops it first. A run in which every development fails is tested
    # with a blank drilling day below.
    production = _oil(["2024-01-01", "2024-03-01"], [10.0, 20.0])
    monkeypatch.setattr(pipeline, "load_data", lambda: (production, None))
    result = pipeline.run_analysis()
    assert result.success is False
    assert result.error_message == "All_Leases: no production rows for 2024-02"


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


# --- r3 review points: real loader, identifiers, development filter, workbook,
# --- validate-only requirements and the written workbook ---


def _write_production(directory, rows):
    path = directory / "production_2024.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def test_real_loader_reads_a_one_row_file(pipeline):
    # r3 point 1: no loader patch; the configured input holds one CSV row.
    _write_production(
        pipeline.data_loader.data_path,
        {
            "YearMonth": ["2024-01-01"],
            "API_WELL_NUMBER": ["608124003300"],
            "LEASE_NUM": ["1"],
            "OIL_BBL": [10],
        },
    )
    result = pipeline.run_analysis()
    assert result.success is True, result.error_message
    metrics = result.development_results["All_Leases"]["metrics"]
    assert metrics["total_oil_bbls"] == pytest.approx(10.0)
    assert metrics["npv"] == pytest.approx(496.25)


def test_real_loader_keeps_unreadable_text_for_validation(pipeline):
    _write_production(
        pipeline.data_loader.data_path,
        {"YearMonth": ["2024-01-01", "2024-01-01"], "OIL_BBL": ["10", "n/a"]},
    )
    result = pipeline.run_analysis()
    assert result.success is False
    assert "Column 'OIL_BBL' contains 1 production values that are not numbers" in (
        result.error_message
    )


def test_real_loader_without_a_production_file_fails(pipeline):
    result = pipeline.run_analysis()
    assert result.success is False
    assert result.error_message.startswith("no production file in ")


def test_identifier_is_not_oil(pipeline, monkeypatch):
    # r3 point 2: January, lease and API only; no volume was supplied.
    frame = pd.DataFrame(
        {
            "YearMonth": pd.to_datetime(["2024-01-01"]),
            "LEASE_NUM": ["G00001"],
            "API": ["608124003300"],
        }
    )
    monkeypatch.setattr(
        pipeline.data_loader, "load_production_data", lambda dev_name=None: frame
    )
    assert pipeline.validator.validate_production_data(frame) == (False, [NO_OIL])
    result = pipeline.run_analysis()
    assert result.success is False
    assert result.error_message == f"Production data validation failed: {NO_OIL}"


def _two_developments():
    frame = _oil(["2024-01-01", "2024-01-01"], [10.0, 20.0])
    frame["API_WELL_NUMBER"] = ["608124003300", "608124003400"]
    frame["DEV_NAME"] = ["A", "B"]
    return frame


def test_only_the_requested_development_is_evaluated(pipeline, monkeypatch):
    # r3 point 3: A alone is 10 bbl, 10 x 75 x 0.875 - 10 x 16 = 496.25 USD;
    # A and B together were 30 bbl and 1,488.75 USD.
    monkeypatch.setattr(pipeline, "load_data", lambda: (_two_developments(), None))
    pipeline.config.developments = ["a"]
    result = pipeline.run_analysis()
    assert result.success is True, result.error_message
    assert list(result.development_results) == ["a"]
    assert result.metrics_summary["total_oil_bbls"] == pytest.approx(10.0)
    assert result.metrics_summary["total_npv"] == pytest.approx(496.25)


@pytest.mark.parametrize(
    "requested, message",
    [
        (["C"], "no production for requested developments: C"),
        (["A", "C"], "no production for requested developments: C"),
    ],
)
def test_a_requested_development_without_production_fails(
    pipeline, monkeypatch, requested, message
):
    monkeypatch.setattr(pipeline, "load_data", lambda: (_two_developments(), None))
    pipeline.config.developments = requested
    result = pipeline.run_analysis()
    assert result.success is False
    assert result.error_message == message


def _workbook(path, **columns):
    frame = pd.DataFrame(
        {
            "YearMonth": ["2023-12-01"] * len(next(iter(columns.values()))),
            "API_WELL_NUMBER": "608124003300",
            **columns,
        }
    )
    frame.to_excel(path, index=False)
    return str(path)


@pytest.fixture
def jan_feb(pipeline, monkeypatch):
    production = _oil(["2024-01-01", "2024-02-01"], [10.0, 20.0])
    monkeypatch.setattr(
        pipeline.data_loader, "load_production_data", lambda dev_name=None: production
    )
    return pipeline


@pytest.mark.parametrize(
    "columns, message",
    [
        # r3 point 4: COMP_DAYS without DRILL_DAYS gave $0 CAPEX and no
        # warning; the known completion alone is 1 x 250,000 USD. Since r4
        # the sheet itself is refused.
        (
            {"COMP_DAYS": [1]},
            "drilling workbook sheet 'Sheet1' has COMP_DAYS but no DRILL_DAYS: "
            "its CAPEX cannot be established",
        ),
        (
            {"NOTE": ["rig schedule"]},
            "has no sheet with a well, a month, DRILL_DAYS and COMP_DAYS",
        ),
    ],
)
def test_unusable_drilling_workbook_is_refused(jan_feb, tmp_path, columns, message):
    jan_feb.config.drilling_path = _workbook(tmp_path / "dc.xlsx", **columns)
    result = jan_feb.run_analysis()
    assert result.success is False
    assert result.error_message.endswith(message)


def test_unreadable_drilling_text_in_a_workbook_is_refused(jan_feb, tmp_path):
    jan_feb.config.drilling_path = _workbook(
        tmp_path / "dc.xlsx", DRILL_DAYS=[2, "n/a"], COMP_DAYS=[1, 1]
    )
    result = jan_feb.run_analysis()
    assert result.success is False
    assert result.error_message == (
        "Drilling data validation failed: DRILL_DAYS contains 1 values that are "
        "not numbers"
    )


def test_a_blank_drilling_day_leaves_capex_unknown(jan_feb, tmp_path):
    # The blank passes validation, but 2 + unknown is unknown, not 2: the
    # run had 4 x 250,000 = 1,000,000 USD CAPEX and NPV -648,530.82 USD.
    jan_feb.config.drilling_path = _workbook(
        tmp_path / "dc.xlsx", DRILL_DAYS=[2, None], COMP_DAYS=[1, 1]
    )
    result = jan_feb.run_analysis()
    assert result.success is False
    assert result.error_message.startswith("No development was evaluated: All_Leases")
    assert "not established" in result.error_message


def test_a_complete_drilling_workbook_still_counts(jan_feb, tmp_path):
    # December 2023: (2 + 1) x 250,000 = 750,000 USD; NPV -486,030.82 USD.
    jan_feb.config.drilling_path = _workbook(
        tmp_path / "dc.xlsx", DRILL_DAYS=[2], COMP_DAYS=[1]
    )
    result = jan_feb.run_analysis()
    assert result.success is True, result.error_message
    metrics = result.development_results["All_Leases"]["metrics"]
    assert metrics["total_capex"] == pytest.approx(750_000.0)
    assert metrics["npv"] == pytest.approx(-486_030.82, abs=0.01)


def _january(**change):
    frame = pd.DataFrame(
        {"YearMonth": pd.to_datetime(["2024-01-01"]), "OIL_BBL": [10.0]}
    )
    for name, value in change.items():
        frame[name] = value
    return frame


@pytest.mark.parametrize(
    "frame, message",
    [
        (_january().iloc[0:0], "No production rows"),
        (_january(YearMonth=pd.NaT), "YearMonth is missing or not a date at 1 rows"),
        (_january().drop(columns="OIL_BBL").assign(GAS_MCF=10.0), NO_OIL),
    ],
)
def test_cli_validate_refuses_what_the_analysis_cannot_use(
    monkeypatch, recorder, frame, message
):
    # r3 point 5: each returned 0 although the analysis failed.
    _mock_load(monkeypatch, frame, None)
    assert cli_interface.main(VALIDATE_ONLY) == 1
    assert f"   {message}" in recorder.lines("error")


def test_cli_validate_accepts_a_measured_zero(monkeypatch, recorder):
    _mock_load(monkeypatch, _january(OIL_BBL=0.0), None)
    assert cli_interface.main(VALIDATE_ONLY) == 0


@pytest.fixture
def writer(tmp_path, monkeypatch):
    """The real analyzer and the real report writer."""
    config = analyzer_module.AnalysisConfig(
        input_path=str(tmp_path), output_path=str(tmp_path)
    )
    return analyzer_module.FinancialAnalyzer(config)


def _summary_row(path):
    from openpyxl import load_workbook

    sheet = load_workbook(path)["Executive Summary (V20)"]
    header = [cell.value for cell in sheet[1]]
    return dict(zip(header, [cell.value for cell in sheet[2]]))


def test_workbook_labels_the_npv_with_the_configured_rate(writer, monkeypatch):
    # r3 point 6: at 20 %/yr, 496.25 + 992.5 / 1.2 ** (1 / 12) = 1,473.78 USD
    # was written under "NPV10 afterTax" (at 10 % it would be 1,480.90 USD).
    writer.config.discount_rate = 0.20
    writer._init_economics()
    production = _oil(["2024-01-01", "2024-02-01"], [10.0, 20.0])
    monkeypatch.setattr(writer, "load_data", lambda: (production, None))
    result = writer.run_analysis()
    assert result.success is True, result.error_message
    row = _summary_row(result.output_file)
    assert "NPV10 afterTax" not in row
    assert row["NPV20 afterTax"] == pytest.approx(496.25 + 992.5 / 1.2 ** (1 / 12))
    assert row["NPV20 afterTax"] == pytest.approx(1473.78, abs=0.01)


@pytest.mark.parametrize("npv", [pd.NA, "1.0", float("inf"), None])
def test_workbook_and_summary_agree_on_an_npv_that_is_not_a_number(
    writer, monkeypatch, npv
):
    monkeypatch.setattr(
        writer, "load_data", lambda: (_oil(["2024-01-01"], [10.0]), None)
    )
    monkeypatch.setattr(
        writer,
        "process_developments",
        lambda production, drilling: {"A": {"metrics": {"npv": npv}}},
    )
    result = writer.run_analysis()
    assert result.success is True, result.error_message
    assert result.metrics_summary["not_evaluated"]["total_npv"] == ["A"]
    assert _summary_row(result.output_file)["NPV10 afterTax"] == "not evaluated"


# --- r4 review points. Default period and economics, real loader, fresh
# --- input directory. 10 bbl nets 10 x (75 x 0.875 - 16) = 496.25 USD; 20 bbl
# --- in the second month 992.5 / 1.1 ** (1 / 12) = 984.65, together 1,480.90.

JAN_FEB_NPV = 496.25 + 992.5 / V


def _csv(directory, name, text):
    (directory / name).write_text(text)
    return directory / name


def test_bsee_yyyymm_month_is_read_not_taken_as_nanoseconds(pipeline, recorder):
    # r4.1: 202401 was read as 1970-01-01 plus 202,401 ns and dropped by the
    # period filter, so the run reported 20 bbl and 992.50 USD.
    directory = pipeline.data_loader.data_path
    _csv(directory, "production0.csv", "PRODUCTION_DATE,MON_O_PROD_VOL\n202401,10\n")
    _csv(
        directory, "production1.csv", "PRODUCTION_DATE,MON_O_PROD_VOL\n2024-02-01,20\n"
    )
    argv = ["--input-directory", str(directory), "--validate-only"]
    assert cli_interface.main(argv) == 0
    result = pipeline.run_analysis()
    assert result.success is True, result.error_message
    metrics = result.development_results["All_Leases"]["metrics"]
    assert metrics["total_oil_bbls"] == pytest.approx(30.0)
    assert metrics["npv"] == pytest.approx(JAN_FEB_NPV)
    assert metrics["npv"] == pytest.approx(1480.90, abs=0.01)


def test_a_yyyymm_file_alone_is_one_month_of_production(pipeline):
    _csv(
        pipeline.data_loader.data_path,
        "production0.csv",
        "PRODUCTION_DATE,MON_O_PROD_VOL\n202401,10\n",
    )
    result = pipeline.run_analysis()
    assert result.success is True, result.error_message
    assert result.metrics_summary["total_npv"] == pytest.approx(496.25)


@pytest.mark.parametrize(
    "month", [202413, 202400, 2024, 20240101, "20241", "2024", True, 202401.5]
)
def test_an_invalid_month_encoding_is_refused(month):
    frame = pd.DataFrame({"YearMonth": pd.array([month], dtype=object), "OIL_BBL": [1]})
    assert validate_production_data(frame) == (
        False,
        ["YearMonth is missing or not a date at 1 rows"],
    )


@pytest.mark.parametrize(
    "month", [202401, "202401", " 202401 ", "2024-01-01", "2024-01", 202401.0]
)
def test_january_2024_encodings_are_one_month(month):
    from worldenergydata.bsee.analysis.financial.data_loader import parse_months

    months = parse_months(pd.Series([month], dtype=object))
    assert months.tolist() == [pd.Timestamp("2024-01-01")]


def _named(names, volumes, wells=None):
    frame = _oil(["2024-01-01"] * len(names), volumes)
    frame["DEV_NAME"] = names
    if wells is not None:
        frame["API_WELL_NUMBER"] = wells
    return frame


@pytest.mark.parametrize("requested", ["Dryco", "dryco", " DRYCO "])
def test_development_spelling_does_not_change_the_cost(
    pipeline, monkeypatch, requested
):
    # r4.2: a dry-tree development (10 USD/bbl): 10 x 65.625 - 10 x 10 =
    # 556.25 USD. "anchor" fell back to subsea (16 USD/bbl), 60 USD less.
    # Dryco is fictional and mapped explicitly (r7.5: Anchor is subsea).
    monkeypatch.setattr(pipeline, "load_data", lambda: (_named(["Dryco"], [10]), None))
    pipeline.config.development_types = {"Dryco": "dry_tree"}
    pipeline.config.developments = [requested]
    result = pipeline.run_analysis()
    assert result.success is True, result.error_message
    assert list(result.development_results) == [requested]
    assert result.development_results[requested]["development_type"] == "dry_tree"
    assert result.metrics_summary["total_npv"] == pytest.approx(556.25)


def test_development_names_that_differ_in_case_are_one_development(
    pipeline, monkeypatch
):
    # Two wells named A and a, 10 and 20 bbl: 30 x 49.625 = 1,488.75 USD,
    # not the 20 bbl and 992.50 USD of the group that overwrote the other.
    production = _named(["A", "a"], [10, 20], wells=["608124003300", "608124003400"])
    monkeypatch.setattr(pipeline, "load_data", lambda: (production, None))
    pipeline.config.developments = ["A"]
    result = pipeline.run_analysis()
    assert result.success is True, result.error_message
    assert result.metrics_summary["total_oil_bbls"] == pytest.approx(30.0)
    assert result.metrics_summary["total_npv"] == pytest.approx(1488.75)


def test_one_development_requested_twice_is_refused(pipeline, monkeypatch):
    # ["A", "a"] counted the 10 bbl twice: 20 bbl and 992.50 USD.
    monkeypatch.setattr(pipeline, "load_data", lambda: (_named(["A"], [10]), None))
    pipeline.config.developments = ["A", "a"]
    result = pipeline.run_analysis()
    assert result.success is False
    assert result.error_message == "developments requested more than once: A, a"


def _two_sheet_workbook(path, second):
    first = pd.DataFrame(
        {
            "YearMonth": ["2023-12-01"],
            "API_WELL_NUMBER": ["608124003300"],
            "DRILL_DAYS": [2],
            "COMP_DAYS": [1],
        }
    )
    with pd.ExcelWriter(path) as excel:
        first.to_excel(excel, sheet_name="Well 1", index=False)
        pd.DataFrame(second).to_excel(excel, sheet_name="Well 2", index=False)
    return str(path)


def test_a_partial_second_sheet_is_refused(jan_feb, tmp_path):
    # r4.3: sheet 2 had COMP_DAYS only and was skipped; the run reported
    # 750,000 USD CAPEX although its completion alone is 250,000 USD more.
    jan_feb.config.drilling_path = _two_sheet_workbook(
        tmp_path / "dc.xlsx",
        {
            "YearMonth": ["2023-12-01"],
            "API_WELL_NUMBER": ["608124003400"],
            "COMP_DAYS": [1],
        },
    )
    result = jan_feb.run_analysis()
    assert result.success is False
    assert result.error_message == (
        "drilling workbook sheet 'Well 2' has COMP_DAYS but no DRILL_DAYS: "
        "its CAPEX cannot be established"
    )


def test_an_unrelated_sheet_is_still_ignored(jan_feb, tmp_path):
    jan_feb.config.drilling_path = _two_sheet_workbook(
        tmp_path / "dc.xlsx", {"NOTE": ["rig schedule"]}
    )
    result = jan_feb.run_analysis()
    assert result.success is True, result.error_message
    metrics = result.development_results["All_Leases"]["metrics"]
    assert metrics["total_capex"] == pytest.approx(750_000.0)
    assert metrics["npv"] == pytest.approx(-486_030.82, abs=0.01)


def test_an_excel_date_is_not_oil(pipeline):
    # r4.4: an Excel date of 2024-01-01 was read as 19,723 days in ns,
    # 1,704,067,200,000,000,000 bbl of oil.
    pd.DataFrame(
        {"YearMonth": ["2024-01-01"], "OIL_BBL": [pd.Timestamp("2024-01-01")]}
    ).to_excel(pipeline.data_loader.data_path / "production.xlsx", index=False)
    result = pipeline.run_analysis()
    assert result.success is False
    assert "Column 'OIL_BBL' contains 1 production values that are not numbers" in (
        result.error_message
    )


def test_a_boolean_is_not_oil(pipeline):
    # A CSV TRUE was read as 1 bbl and 49.625 USD.
    _csv(
        pipeline.data_loader.data_path,
        "production.csv",
        "YearMonth,OIL_BBL\n2024-01-01,TRUE\n",
    )
    result = pipeline.run_analysis()
    assert result.success is False
    assert "Column 'OIL_BBL' contains 1 production values that are not numbers" in (
        result.error_message
    )


@pytest.mark.parametrize(
    "value",
    [True, pd.Timestamp("2024-01-01"), pd.Timedelta(days=2)],
)
def test_dates_durations_and_booleans_are_not_volumes_or_days(value):
    production = _production([10, value], dtype="object")
    assert validate_production_data(production) == (
        False,
        ["Column 'MON_O_PROD_VOL' contains 1 production values that are not numbers"],
    )
    for column in ("DRILL_DAYS", "COMP_DAYS"):
        days = pd.DataFrame({column: pd.array([2, value], dtype=object)})
        assert validate_drilling_data(days) == (
            False,
            [f"{column} contains 1 values that are not numbers"],
        )


@pytest.mark.parametrize("dtype", ["datetime64[ns]", "timedelta64[ns]", "bool"])
def test_a_date_duration_or_boolean_column_is_not_a_volume(dtype):
    values = {
        "datetime64[ns]": [pd.Timestamp("2024-01-01")],
        "timedelta64[ns]": [pd.Timedelta(days=2)],
        "bool": [True],
    }[dtype]
    frame = pd.DataFrame(
        {"YearMonth": ["2024-01-01"], "OIL_BBL": pd.Series(values, dtype=dtype)}
    )
    assert validate_production_data(frame) == (
        False,
        ["Column 'OIL_BBL' contains 1 production values that are not numbers"],
    )


def test_workbook_rate_follows_the_config_at_run_time(writer):
    # r4.5: without the private _init_economics() call the run discounted at
    # 10 % (1,480.90 USD) and labelled it NPV20. At 20 %:
    # 496.25 + 992.5 / 1.2 ** (1 / 12) = 496.25 + 977.53 = 1,473.78 USD.
    directory = writer.data_loader.data_path
    _csv(
        directory, "production.csv", "YearMonth,OIL_BBL\n2024-01-01,10\n2024-02-01,20\n"
    )
    writer.config.discount_rate = 0.20
    result = writer.run_analysis()
    assert result.success is True, result.error_message
    row = _summary_row(result.output_file)
    assert row["NPV20 afterTax"] == pytest.approx(1473.78, abs=0.01)
    assert result.metrics_summary["total_npv"] == pytest.approx(1473.78, abs=0.01)


def test_cli_validate_refuses_a_requested_development_without_production(
    tmp_path, recorder
):
    # r4.6: validate-only returned 0, the analysis then failed.
    _csv(tmp_path, "production.csv", "YearMonth,DEV_NAME,OIL_BBL\n2024-01-01,A,10\n")
    argv = ["--input-directory", str(tmp_path), "--validate-only"]
    assert cli_interface.main(argv + ["--developments", "C"]) == 1
    assert "   no production for requested developments: C" in recorder.lines("error")
    assert cli_interface.main(argv + ["--developments", "A"]) == 0


def test_cli_validate_refuses_a_missing_month(tmp_path, recorder):
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,OIL_BBL\n2024-01-01,10\n2024-03-01,20\n",
    )
    argv = ["--input-directory", str(tmp_path), "--validate-only"]
    assert cli_interface.main(argv) == 1
    assert "   All_Leases: no production rows for 2024-02" in recorder.lines("error")


def test_each_selected_history_is_checked_for_gaps(tmp_path, recorder):
    # A has January and March, B February: together every month is present,
    # but A on its own misses February.
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,DEV_NAME,OIL_BBL\n2024-01-01,A,10\n2024-02-01,B,5\n"
        "2024-03-01,A,20\n",
    )
    argv = ["--input-directory", str(tmp_path), "--validate-only"]
    assert cli_interface.main(argv) == 0
    assert cli_interface.main(argv + ["--developments", "A,B"]) == 1
    assert "   A: no production rows for 2024-02" in recorder.lines("error")


def test_months_added_only_for_drilling_are_not_gaps(jan_feb, tmp_path, recorder):
    # December 2023 drilling before January production is not a gap.
    jan_feb.config.drilling_path = _workbook(
        tmp_path / "dc.xlsx", DRILL_DAYS=[2], COMP_DAYS=[1]
    )
    production, drilling = jan_feb.load_data()
    assert drilling["YearMonth"].tolist() == [pd.Timestamp("2023-12-01")]
    assert jan_feb.input_errors(production) == []


# --- r5 review points. Default economics, real loader and, where named, the
# --- real CLI. A subsea barrel nets 75 x 0.875 - 16 = 49.625 USD, so 10 bbl
# --- in the first month is 496.25 USD; a dry-tree barrel 55.625 USD.

R5_DRILL = "YearMonth,API,DRILL_DAYS,COMP_DAYS,DEV_NAME".split(",")


def _sheets(path, *rows, columns=R5_DRILL):
    """One sheet per row; each row is written with its own columns."""
    with pd.ExcelWriter(path) as excel:
        for number, row in enumerate(rows, 1):
            names = columns[: len(row)]
            pd.DataFrame([row], columns=names).to_excel(
                excel, sheet_name=f"Well {number}", index=False
            )
    return str(path)


def _r5_config(directory, **change):
    return analyzer_module.AnalysisConfig(
        input_path=str(directory), output_path=str(directory), **change
    )


def _validate_and_run(config):
    status = cli_interface.validate_data(config)
    return status, analyzer_module.FinancialAnalyzer(config).run_analysis()


def test_r5_1_a_csv_true_in_a_second_file_is_not_oil(tmp_path, recorder):
    # Two files concatenated as [10, True] were read as [10, 1]: 11 bbl and
    # 496.25 + 49.625 / 1.1 ** (1 / 12) = 545.48 USD.
    _csv(tmp_path, "production.csv", "YearMonth,DEV_NAME,OIL_BBL\n202401,A,10\n")
    _csv(tmp_path, "production2.csv", "YearMonth,DEV_NAME,OIL_BBL\n202402,A,TRUE\n")
    argv = ["--input-directory", str(tmp_path), "--validate-only"]
    assert cli_interface.main(argv) == 1
    status, result = _validate_and_run(_r5_config(tmp_path))
    assert status == 1
    assert result.success is False
    assert "Column 'OIL_BBL' contains 1 production values that are not numbers" in (
        result.error_message
    )


def test_r5_1_an_xlsx_true_after_a_number_is_not_oil(tmp_path, recorder):
    pd.DataFrame(
        {"YearMonth": [202401, 202402], "DEV_NAME": ["A", "A"], "OIL_BBL": [10, True]},
        dtype=object,
    ).to_excel(tmp_path / "production.xlsx", index=False)
    status, result = _validate_and_run(_r5_config(tmp_path))
    assert status == 1
    assert result.success is False
    assert "1 production values that are not numbers" in result.error_message


def _a_jan_feb(directory):
    _csv(
        directory,
        "production.csv",
        "YearMonth,DEV_NAME,OIL_BBL\n202401,A,10\n202402,A,20\n",
    )


def test_r5_1_a_true_drilling_day_on_a_second_sheet_is_refused(tmp_path, recorder):
    # TRUE was read as 1 day: 2 + 1 + 1 + 1 = 5 days, 1,250,000 USD CAPEX.
    _a_jan_feb(tmp_path)
    path = _sheets(
        tmp_path / "dc.xlsx", [202312, "X", 2, 1, "A"], [202312, "X", True, 1, "A"]
    )
    status, result = _validate_and_run(
        _r5_config(tmp_path, developments=["A"], drilling_path=path)
    )
    assert status == 1
    assert result.success is False
    assert "DRILL_DAYS contains 1 values that are not numbers" in result.error_message


def test_r5_2_both_sheets_named_charge_both(tmp_path, recorder):
    # (2 + 1 + 0 + 1) x 250,000 = 1,000,000 USD; NPV -648,530.82 USD.
    _a_jan_feb(tmp_path)
    path = _sheets(
        tmp_path / "dc.xlsx", [202312, "X", 2, 1, "A"], [202312, "X", 0, 1, "A"]
    )
    status, result = _validate_and_run(
        _r5_config(tmp_path, developments=["A"], drilling_path=path)
    )
    assert status == 0
    assert result.success is True, result.error_message
    assert result.metrics_summary["total_capex"] == pytest.approx(1_000_000.0)
    assert result.metrics_summary["total_npv"] == pytest.approx(-648_530.82, abs=0.01)


def test_r5_2_a_drilling_row_without_a_development_is_refused(tmp_path, recorder):
    # Sheet 2 without DEV_NAME was dropped: 750,000 USD and -486,030.82 USD,
    # an NPV 250,000 x 0.65 = 162,500 USD too high.
    _a_jan_feb(tmp_path)
    path = _sheets(tmp_path / "dc.xlsx", [202312, "X", 2, 1, "A"], [202312, "X", 0, 1])
    status, result = _validate_and_run(
        _r5_config(tmp_path, developments=["A"], drilling_path=path)
    )
    assert status == 1
    assert result.success is False
    assert result.error_message == (
        "drilling rows without DEV_NAME cannot be assigned to a requested "
        "development: rows [1]"
    )


@pytest.mark.parametrize("requested", ["All_Leases", "all_leases"])
def test_r5_3_a_development_named_all_leases_is_filtered_like_any(
    tmp_path, recorder, requested
):
    # All_Leases was charged B's 750,000 USD: -487,500 + 492.32 = -487,007.68.
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,DEV_NAME,OIL_BBL\n202401,All_Leases,10\n202401,B,20\n",
    )
    path = _sheets(tmp_path / "dc.xlsx", [202312, "X", 2, 1, "B"])
    status, result = _validate_and_run(
        _r5_config(tmp_path, developments=[requested], drilling_path=path)
    )
    assert status == 0
    assert result.success is True, result.error_message
    assert result.metrics_summary["total_capex"] == 0.0
    assert result.metrics_summary["total_npv"] == pytest.approx(496.25)


def test_r5_4_auto_detect_keeps_the_dry_tree_cost(tmp_path, recorder):
    # A dry-tree development alone was priced subsea: 496.25 instead of
    # 10 x 55.625 = 556.25. Dryco is fictional and mapped explicitly.
    _csv(tmp_path, "production.csv", "YearMonth,DEV_NAME,OIL_BBL\n202401,Dryco,10\n")
    report = tmp_path / "report.xlsx"
    config = _r5_config(tmp_path, development_types={"Dryco": "dry_tree"})
    result = analyzer_module.FinancialAnalyzer(config).run_analysis(str(report))
    assert result.success is True, result.error_message
    row = _summary_row(report)
    assert row["NPV10 afterTax"] == pytest.approx(556.25)


def test_r5_4_one_aggregate_of_two_cost_types_is_refused(tmp_path, recorder):
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,DEV_NAME,OIL_BBL\n202401,Dryco,10\n202401,Stones,20\n",
    )
    types = {"Dryco": "dry_tree", "Stones": "subsea"}
    message = (
        "All_Leases mixes development types (dry_tree, subsea): "
        "request the developments separately"
    )
    status, result = _validate_and_run(_r5_config(tmp_path, development_types=types))
    assert status == 1
    assert message in recorder.lines("error")[-1]
    assert result.success is False
    assert result.error_message == message
    status, result = _validate_and_run(
        _r5_config(tmp_path, developments=["Dryco", "Stones"], development_types=types)
    )
    # Separately: 556.25 + 20 x 49.625 = 556.25 + 992.50 = 1,548.75 USD.
    assert status == 0
    assert result.metrics_summary["total_npv"] == pytest.approx(1548.75)


def test_r5_5_summary_npvs_share_one_valuation_month(tmp_path, recorder):
    # A from January, B from February: 496.25 + 992.5 / 1.1 ** (1 / 12)
    # = 1,480.90 USD, the unfiltered figure, not 496.25 + 992.50 = 1,488.75.
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,DEV_NAME,OIL_BBL\n202401,A,10\n202402,B,20\n",
    )
    _, together = _validate_and_run(_r5_config(tmp_path))
    status, apart = _validate_and_run(_r5_config(tmp_path, developments=["A", "B"]))
    assert status == 0
    assert apart.success is True, apart.error_message
    # Each development keeps its own NPV, at its own first month.
    assert apart.development_results["B"]["metrics"]["npv"] == pytest.approx(992.5)
    summary = apart.metrics_summary
    assert summary["npv_valuation_month"] == pd.Timestamp("2024-01-01")
    assert summary["total_npv"] == pytest.approx(JAN_FEB_NPV)
    assert summary["total_npv"] == pytest.approx(1480.90, abs=0.01)
    assert summary["total_npv"] == pytest.approx(together.metrics_summary["total_npv"])
    assert summary["average_npv"] == pytest.approx(JAN_FEB_NPV / 2)


def test_r5_5_an_undated_npv_is_not_added_to_dated_ones():
    summary = analyzer_module.FinancialAnalyzer._calculate_summary_metrics(
        None, {"A": {"metrics": {"npv": 1.0}}, "B": {"metrics": {"npv": 2.0}}}
    )
    assert summary["total_npv"] is None
    assert summary["not_evaluated"]["total_npv"] == ["A", "B"]


@pytest.mark.parametrize(
    "interests",
    [
        {"working_interest": 0.5, "net_revenue_interest": 0.4375},
        {"working_interest": 0.0, "net_revenue_interest": 0.0},
    ],
)
def test_r5_6_a_working_interest_below_one_is_refused(tmp_path, recorder, interests):
    # WI 0.5 charged the full OPEX: 750 x 0.4375 - 160 = 168.125 USD, not
    # 328.125 - 80 = 248.125 USD. Costs are charged at 100 %, so only WI 1
    # is accepted.
    with pytest.raises(ValueError, match="working interest other than 1"):
        _r5_config(tmp_path, **interests)
    _csv(tmp_path, "production.csv", "YearMonth,OIL_BBL\n202401,10\n")
    argv = ["--input-directory", str(tmp_path), "--validate-only"]
    assert cli_interface.main(argv + ["--working-interest", "0.5"]) == 1
    assert cli_interface.main(argv) == 0


def test_r5_7_an_invalid_drilling_month_fails_validation(tmp_path, recorder):
    _a_jan_feb(tmp_path)
    path = _sheets(
        tmp_path / "dc.xlsx", [202312, "X", 2, 1, "A"], [202413, "X", 2, 1, "A"]
    )
    status, result = _validate_and_run(
        _r5_config(tmp_path, developments=["A"], drilling_path=path)
    )
    assert status == 1
    assert "   YearMonth is missing or not a date at 1 drilling rows" in (
        recorder.lines("error")
    )
    assert result.success is False
    assert "Drilling data validation failed" in result.error_message


def test_r5_7_conflicting_cost_types_fail_validation(tmp_path, recorder):
    _csv(tmp_path, "production.csv", "YearMonth,DEV_NAME,OIL_BBL\n202401,A,10\n")
    types = {"A": "subsea", "a": "dry_tree"}
    status, result = _validate_and_run(
        _r5_config(tmp_path, developments=["A"], development_types=types)
    )
    assert status == 1
    assert "   development a is configured with two types" in recorder.lines("error")
    assert result.success is False
    assert result.error_message == "development a is configured with two types"


def test_r5_8_a_numpy_boolean_is_not_an_npv(writer, monkeypatch):
    np = pytest.importorskip("numpy")
    monkeypatch.setattr(
        writer, "load_data", lambda: (_oil(["2024-01-01"], [10.0]), None)
    )
    monkeypatch.setattr(
        writer,
        "process_developments",
        lambda production, drilling: {"A": {"metrics": {"npv": np.bool_(True)}}},
    )
    result = writer.run_analysis()
    assert result.success is True, result.error_message
    assert result.metrics_summary["total_npv"] is None
    assert "Development A has no finite NPV" in result.warnings
    assert _summary_row(result.output_file)["NPV10 afterTax"] == "not evaluated"


# --- r6 review points. Same set-up as r5: default economics, real loader,
# --- real CLI where named. MODU 250,000 USD/day, dry tree 150,000 USD/day.


def _xlsx(path, rows, columns=("YearMonth", "DEV_NAME", "OIL_BBL")):
    pd.DataFrame(rows, columns=list(columns), dtype=object).to_excel(path, index=False)
    return path


@pytest.mark.parametrize("name", ["production.xlsx", "production.csv"])
def test_r6_1_the_report_never_overwrites_its_input(tmp_path, recorder, name):
    source = tmp_path / name
    if name.endswith(".csv"):
        _csv(tmp_path, name, "YearMonth,DEV_NAME,OIL_BBL\n202401,A,10\n")
    else:
        _xlsx(source, [[202401, "A", 10]])
    before = source.read_bytes()
    argv = ["--input-directory", str(tmp_path), "--output-file", str(source)]
    assert cli_interface.main(argv) == 1
    assert source.read_bytes() == before
    assert any("is an input" in line for line in recorder.lines("error"))


def test_r6_1_the_report_never_overwrites_the_drilling_workbook(tmp_path, recorder):
    _a_jan_feb(tmp_path)
    path = _sheets(tmp_path / "dc.xlsx", [202312, "X", 2, 1, "A"])
    before = (tmp_path / "dc.xlsx").read_bytes()
    result = analyzer_module.FinancialAnalyzer(
        _r5_config(tmp_path, drilling_path=path)
    ).run_analysis(output_path=path)
    assert result.success is False
    assert "is an input" in result.error_message
    assert (tmp_path / "dc.xlsx").read_bytes() == before


def test_r6_2_a_dry_run_writes_no_file(tmp_path, recorder):
    _xlsx(tmp_path / "production.xlsx", [[202401, "A", 10]])
    before = sorted(p.name for p in tmp_path.iterdir())
    argv = ["--input-directory", str(tmp_path), "--dry-run"]
    assert cli_interface.main(argv + ["--output-file", str(tmp_path / "o.xlsx")]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_r6_3_dry_tree_developments_with_two_first_oils_are_not_combined(
    tmp_path, recorder
):
    # B's January day precedes B's February first oil: MODU, 250,000 USD.
    # Combined with A's January first oil it was charged 150,000 USD, an NPV
    # (250,000 - 150,000) x 0.65 = 65,000 USD too high.
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,DEV_NAME,OIL_BBL\n202401,A,10\n202402,B,20\n",
    )
    path = _sheets(tmp_path / "dc.xlsx", [202401, "X", 1, 0, "B"])
    types = {"A": "dry_tree", "B": "dry_tree"}
    status, result = _validate_and_run(
        _r5_config(tmp_path, drilling_path=path, development_types=types)
    )
    assert status == 1
    assert result.success is False
    assert "request them separately" in result.error_message
    status, result = _validate_and_run(
        _r5_config(
            tmp_path,
            drilling_path=path,
            development_types=types,
            developments=["A", "B"],
        )
    )
    # 556.25 + 1,112.50 / v - 250,000 x 0.65 = 1,659.95 - 162,500.
    assert status == 0
    assert result.metrics_summary["total_capex"] == pytest.approx(250_000)
    assert result.metrics_summary["total_npv"] == pytest.approx(
        556.25 + 1112.5 / V - 162_500
    )
    assert result.metrics_summary["total_npv"] == pytest.approx(-160840.05, abs=0.01)


def test_r6_4_interests_changed_after_construction_are_refused(tmp_path, recorder):
    # 750 x 0.4375 - 160 = 168.125 USD charged the full OPEX.
    _csv(tmp_path, "production.csv", "YearMonth,DEV_NAME,OIL_BBL\n202401,A,10\n")
    config = _r5_config(tmp_path)
    built = analyzer_module.FinancialAnalyzer(config)
    config.working_interest = 0.5
    config.net_revenue_interest = 0.4375
    assert cli_interface.validate_data(config) == 1
    assert "working interest other than 1" in recorder.lines("error")[-1]
    with pytest.raises(ValueError, match="working interest other than 1"):
        analyzer_module.FinancialAnalyzer(config)
    # An analyzer built before the change reads the config again at run time.
    result = built.run_analysis()
    assert result.success is False
    assert "working interest other than 1" in result.error_message
    config.working_interest = 1.0
    config.net_revenue_interest = 1.5
    assert cli_interface.validate_data(config) == 1
    assert built.run_analysis().success is False


def _two_header_sheets(path, first, second):
    with pd.ExcelWriter(path) as excel:
        for number, (columns, row) in enumerate((first, second), 1):
            pd.DataFrame([row], columns=columns).to_excel(
                excel, sheet_name=f"Well {number}", index=False
            )
    return str(path)


@pytest.mark.parametrize(
    "second",
    [
        # r6.5: mixed-case day headers.
        (
            ["YearMonth", "API", "Drill_Days", "Comp_Days", "DEV_NAME"],
            [202312, "X", 0, 1, "A"],
        ),
        # r6.6b: another well, identified by WELL instead of API.
        (
            ["YearMonth", "WELL", "DRILL_DAYS", "COMP_DAYS", "DEV_NAME"],
            [202312, "Y", 0, 1, "A"],
        ),
    ],
)
def test_r6_5_and_6_every_sheet_spelling_keeps_its_days(tmp_path, recorder, second):
    # (2 + 1 + 0 + 1) x 250,000 = 1,000,000 USD; NPV -648,530.82 USD. The
    # skipped sheet gave 750,000 USD and -486,030.82 USD.
    _a_jan_feb(tmp_path)
    path = _two_header_sheets(
        tmp_path / "dc.xlsx", (R5_DRILL, [202312, "X", 2, 1, "A"]), second
    )
    status, result = _validate_and_run(
        _r5_config(tmp_path, developments=["A"], drilling_path=path)
    )
    assert status == 0
    assert result.success is True, result.error_message
    assert result.metrics_summary["total_capex"] == pytest.approx(1_000_000)
    assert result.metrics_summary["total_npv"] == pytest.approx(-648530.82, abs=0.01)


def test_r6_6_an_invalid_development_type_fails_validation(tmp_path, recorder):
    _csv(tmp_path, "production.csv", "YearMonth,DEV_NAME,OIL_BBL\n202401,A,10\n")
    status, result = _validate_and_run(
        _r5_config(tmp_path, developments=["A"], development_types={"A": "dry-tree"})
    )
    assert status == 1
    assert result.success is False
    assert "development A has type 'dry-tree'" in result.error_message


@pytest.mark.parametrize("month", ["12:00", "Jan", "15", "3pm"])
def test_r6_7_a_month_without_a_year_is_refused(tmp_path, recorder, month):
    from worldenergydata.bsee.analysis.financial.data_loader import parse_months

    assert parse_months(pd.Series([month], dtype=object)).isna().all()
    _csv(
        tmp_path,
        "production.csv",
        f"YearMonth,DEV_NAME,OIL_BBL\n202401,A,10\n{month},A,20\n",
    )
    status, result = _validate_and_run(_r5_config(tmp_path))
    assert status == 1
    assert result.success is False
    assert "YearMonth is missing or not a date at 1 rows" in result.error_message


@pytest.mark.parametrize("month", ["Jan 2024", "January 2024", "2024/01/15"])
def test_r6_7_written_dates_with_a_year_still_read(month):
    from worldenergydata.bsee.analysis.financial.data_loader import parse_months

    months = parse_months(pd.Series([month], dtype=object))
    assert months.tolist() == [pd.Timestamp("2024-01-01")]


def _api_files(directory):
    _csv(
        directory,
        "production.csv",
        "YearMonth,DEV_NAME,API,OIL_BBL\n202401,A,608124003300,10\n",
    )
    _xlsx(
        directory / "production2.xlsx",
        [[202402, "A", 608124003300, 20]],
        columns=("YearMonth", "DEV_NAME", "API", "OIL_BBL"),
    )


def test_r6_8_one_api_in_csv_and_excel_is_one_well(tmp_path, recorder):
    _api_files(tmp_path)
    status, result = _validate_and_run(_r5_config(tmp_path))
    assert status == 0
    assert result.success is True, result.error_message
    assert result.metrics_summary["total_oil_bbls"] == pytest.approx(30)
    assert result.development_results["All_Leases"]["producer_count"] == 1


def test_r6_8_well_identifiers_keep_leading_zeros():
    from worldenergydata.bsee.analysis.financial.data_loader import well_ids

    ids = pd.Series(["0608124003300", " 608124003300 ", 608124003300, 608124003300.0])
    assert well_ids(ids).tolist() == ["0608124003300"] + ["608124003300"] * 3


def test_r6_9_list_developments_reads_dev_name(tmp_path, recorder):
    _api_files(tmp_path)
    _csv(
        tmp_path, "production3.csv", "YearMonth,DEV_NAME,API,OIL_BBL\n202403, a ,1,5\n"
    )
    argv = ["--input-directory", str(tmp_path), "--list-developments", "-v"]
    assert cli_interface.main(argv) == 0
    info = recorder.lines("info")
    assert "   1. A" in info
    assert "\nTotal: 1 developments found" in info


# --- r7 review points. Same set-up as r5 and r6. A subsea barrel nets
# --- 49.625 USD and a dry-tree barrel 55.625 USD; MODU 250,000 USD/day and
# --- dry tree 150,000 USD/day, 0.65 of either after the 35 % tax saving.

ONE_A = "YearMonth,DEV_NAME,OIL_BBL\n202401,A,10\n"


def test_r7_1_a_hard_link_to_an_input_is_not_overwritten(tmp_path, recorder):
    source = _csv(tmp_path, "production.csv", ONE_A)
    alias = tmp_path / "alias.xlsx"
    alias.hardlink_to(source)
    before = source.read_bytes()
    argv = ["--input-directory", str(tmp_path), "--output-file", str(alias)]
    assert cli_interface.main(argv) == 1
    assert source.read_bytes() == before
    assert any("is an input" in line for line in recorder.lines("error"))


def test_r7_2_the_guard_and_the_loader_read_one_directory(tmp_path, recorder):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    original = _csv(first, "production.csv", ONE_A)
    _csv(second, "production.csv", "YearMonth,DEV_NAME,OIL_BBL\n202401,B,20\n")
    config = _r5_config(first)
    pipeline = analyzer_module.FinancialAnalyzer(config)
    config.input_path = str(second)
    result = pipeline.run_analysis(write_report=False)
    # The directory set last is read: 20 x 49.625 = 992.50 USD, not 496.25.
    assert result.success is True, result.error_message
    assert result.metrics_summary["total_oil_bbls"] == pytest.approx(20)
    assert result.metrics_summary["total_npv"] == pytest.approx(992.5)
    # A report is an .xlsx workbook; any other name is refused before I/O.
    before = original.read_bytes()
    result = pipeline.run_analysis(original)
    assert result.success is False
    assert ".xlsx" in result.error_message
    assert original.read_bytes() == before


def test_r7_3_drilling_of_another_type_is_not_in_the_aggregate(tmp_path, recorder):
    # B (subsea, MODU) drilled 1 day; only A (dry tree) produced. Costing B's
    # day at the dry rate gave 150,000 USD and -96,943.75 USD instead of
    # 556.25 - 250,000 x 0.65 = -161,943.75 USD, 65,000 USD too high.
    _csv(tmp_path, "production.csv", ONE_A)
    types = {"A": "dry_tree", "B": "subsea"}
    path = _sheets(tmp_path / "dc.xlsx", [202401, "X", 1, 0, "B"])
    status, result = _validate_and_run(
        _r5_config(tmp_path, drilling_path=path, development_types=types)
    )
    assert status == 1
    assert result.success is False
    assert "mixes development types (dry_tree, subsea)" in result.error_message
    # Control: A's own day in its first-oil month, at the dry rate:
    # 556.25 - 150,000 x 0.65 = 556.25 - 97,500 = -96,943.75 USD.
    path = _sheets(tmp_path / "dc2.xlsx", [202401, "X", 1, 0, "A"])
    status, result = _validate_and_run(
        _r5_config(tmp_path, drilling_path=path, development_types=types)
    )
    assert status == 0
    assert result.metrics_summary["total_capex"] == pytest.approx(150_000)
    assert result.metrics_summary["total_npv"] == pytest.approx(-96943.75)


def test_r7_4_a_dry_tree_rate_needs_first_oil_in_the_period(tmp_path, recorder):
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,DEV_NAME,OIL_BBL\n202401,A,0\n202402,A,10\n",
    )
    path = _sheets(tmp_path / "dc.xlsx", [202312, "X", 1, 0, "A"])
    types = {"A": "dry_tree"}
    # Ending in January hides February's first oil; December was charged the
    # dry rate (150,000 USD, -97,500 USD). The rate is withheld instead.
    status, result = _validate_and_run(
        _r5_config(
            tmp_path, drilling_path=path, development_types=types, end_date="2024-01-31"
        )
    )
    assert status == 1
    assert result.success is False
    assert "first oil" in result.error_message
    # Through February: December precedes first oil, MODU. NPV
    # -162,500 + 556.25 / 1.1 ** (2 / 12) = -162,500 + 547.48 = -161,952.52.
    status, result = _validate_and_run(
        _r5_config(tmp_path, drilling_path=path, development_types=types)
    )
    assert status == 0
    assert result.metrics_summary["total_capex"] == pytest.approx(250_000)
    assert result.metrics_summary["total_npv"] == pytest.approx(
        -162_500 + 556.25 / 1.1 ** (2 / 12)
    )
    assert result.metrics_summary["total_npv"] == pytest.approx(-161952.52, abs=0.01)


def test_r7_4_production_before_the_period_withholds_the_dry_rate(tmp_path, recorder):
    # First oil in 2023 lies before the period: in-period first oil (Feb)
    # would charge January's day MODU although the rig follows first oil.
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,DEV_NAME,OIL_BBL\n202312,A,5\n202401,A,0\n202402,A,10\n",
    )
    path = _sheets(tmp_path / "dc.xlsx", [202401, "X", 1, 0, "A"])
    status, result = _validate_and_run(
        _r5_config(
            tmp_path,
            drilling_path=path,
            development_types={"A": "dry_tree"},
            start_date="2024-01-01",
        )
    )
    assert status == 1
    assert "first oil" in result.error_message


def test_r7_5_anchor_defaults_to_subsea(tmp_path, recorder):
    # Chevron (12 Aug 2024): Anchor's wells are subsea, tied back to a
    # semisubmersible. 10 x 49.625 = 496.25 USD, not 10 x 55.625 = 556.25.
    _csv(tmp_path, "production.csv", "YearMonth,DEV_NAME,OIL_BBL\n202408,Anchor,10\n")
    status, result = _validate_and_run(_r5_config(tmp_path))
    assert status == 0
    assert result.development_results["All_Leases"]["development_type"] == "subsea"
    assert result.metrics_summary["total_npv"] == pytest.approx(496.25)


@pytest.mark.parametrize(
    "extra",
    [
        ["--oil-price", "custom", "--custom-oil-price", "100"],
        ["--oil-price", "custom"],
        ["--custom-oil-price", "100"],
    ],
)
def test_r7_6_a_custom_oil_price_is_refused(tmp_path, recorder, extra):
    # 100 USD/bbl was accepted and 75 USD/bbl used: 496.25 instead of
    # 10 x (100 x 0.875 - 16) = 715 USD. The options are cut: argparse
    # refuses them (exit 2) before anything is read or written.
    _csv(tmp_path, "production.csv", ONE_A)
    report = tmp_path / "report.xlsx"
    argv = ["--input-directory", str(tmp_path), "--output-file", str(report)]
    with pytest.raises(SystemExit) as stop:
        cli_interface.main(argv + extra)
    assert stop.value.code == 2
    assert not report.exists()
    with pytest.raises(ValueError, match="oil price scenario"):
        _r5_config(tmp_path, oil_price_scenario="custom")


def test_r7_7_a_repeated_oil_header_is_refused(tmp_path, recorder):
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,DEV_NAME,OIL_BBL,OIL_BBL\n202401,A,10,-5\n",
    )
    status, result = _validate_and_run(_r5_config(tmp_path))
    assert status == 1
    assert result.success is False
    assert "more than one OIL_BBL column" in result.error_message


def test_r7_7_a_repeated_day_header_is_refused(tmp_path, recorder):
    _a_jan_feb(tmp_path)
    columns = "YearMonth,API,DRILL_DAYS,COMP_DAYS,COMP_DAYS,DEV_NAME".split(",")
    path = _sheets(tmp_path / "dc.xlsx", [202312, "X", 2, 1, -5, "A"], columns=columns)
    status, result = _validate_and_run(_r5_config(tmp_path, drilling_path=path))
    assert status == 1
    assert result.success is False
    assert "more than one COMP_DAYS column" in result.error_message


def test_r7_8_each_file_keeps_its_own_well_column(tmp_path, recorder):
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,DEV_NAME,API,OIL_BBL\n202401,A,608124003300,10\n",
    )
    _csv(
        tmp_path,
        "production2.csv",
        "YearMonth,DEV_NAME,API12,OIL_BBL\n202402,A,608124003301,20\n",
    )
    status, result = _validate_and_run(_r5_config(tmp_path))
    assert status == 0
    assert result.metrics_summary["total_oil_bbls"] == pytest.approx(30)
    assert result.development_results["All_Leases"]["producer_count"] == 2


def test_r7_8_a_file_without_well_ids_withholds_the_count(tmp_path, recorder):
    _csv(
        tmp_path,
        "production.csv",
        "YearMonth,DEV_NAME,API,OIL_BBL\n202401,A,608124003300,10\n",
    )
    _csv(tmp_path, "production2.csv", "YearMonth,DEV_NAME,OIL_BBL\n202402,A,20\n")
    status, result = _validate_and_run(_r5_config(tmp_path))
    assert status == 0
    assert result.development_results["All_Leases"]["producer_count"] is None
