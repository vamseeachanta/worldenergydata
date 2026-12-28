# ABOUTME: Tests for DataValidator in src/validators/data_validator.py
# ABOUTME: Covers validate_dataframe quality scoring, missing data, and report generation

import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../src"))

from validators.data_validator import DataValidator


@pytest.fixture
def validator():
    return DataValidator()


@pytest.fixture
def clean_df():
    return pd.DataFrame(
        {
            "id": [1, 2, 3],
            "name": ["a", "b", "c"],
            "value": [10.0, 20.0, 30.0],
        }
    )


class TestDataValidatorInit:
    @pytest.mark.parametrize(
        "content", ["", "validation:", "validation:\n  numeric_fields:"]
    )
    def test_empty_settings_use_defaults(self, tmp_path, content):
        cfg = tmp_path / "val.yaml"
        cfg.write_text(content)
        result = DataValidator(cfg).validate_dataframe(pd.DataFrame({"value": ["bad"]}))
        assert result["type_issues"] == ["value: 1 non-numeric values"]

    def test_scalar_numeric_field_is_one_column(self, tmp_path):
        cfg = tmp_path / "val.yaml"
        cfg.write_text("validation:\n  numeric_fields: pressure")
        result = DataValidator(cfg).validate_dataframe(
            pd.DataFrame({"pressure": ["bad"]})
        )
        assert result["type_issues"] == ["pressure: 1 non-numeric values"]

    def test_malformed_field_list_is_rejected(self, tmp_path):
        cfg = tmp_path / "val.yaml"
        cfg.write_text("validation:\n  numeric_fields: [false]")
        with pytest.raises(ValueError, match="numeric_fields"):
            DataValidator(cfg).validate_dataframe(pd.DataFrame({"value": [1]}))

    def test_init_without_config(self):
        v = DataValidator()
        assert v.config == {}

    def test_init_with_config_file(self, tmp_path):
        cfg = tmp_path / "val.yaml"
        cfg.write_text("validation:\n  numeric_fields: [amount]\n")
        v = DataValidator(config_path=cfg)
        assert v.config["validation"]["numeric_fields"] == ["amount"]

    def test_init_with_missing_config_file_returns_empty(self, tmp_path):
        v = DataValidator(config_path=tmp_path / "nonexistent.yaml")
        assert v.config == {}


class TestValidateDataframe:
    def test_valid_clean_dataframe(self, validator, clean_df):
        result = validator.validate_dataframe(clean_df)
        assert result["valid"] is True
        assert result["total_rows"] == 3
        assert result["total_columns"] == 3
        assert result["quality_score"] == 100.0

    def test_empty_dataframe_is_invalid(self, validator):
        result = validator.validate_dataframe(pd.DataFrame())
        assert result["valid"] is False
        assert result["quality_score"] == 0.0
        assert "empty" in result["issues"][0].lower()

    def test_all_required_fields_present(self, validator, clean_df):
        result = validator.validate_dataframe(clean_df, required_fields=["id", "name"])
        assert result["valid"] is True
        assert not any("Missing required" in i for i in result["issues"])

    def test_missing_required_field_reduces_score(self, validator, clean_df):
        result = validator.validate_dataframe(
            clean_df, required_fields=["id", "missing_col"]
        )
        assert result["valid"] is False
        assert result["quality_score"] <= 80.0
        assert any("Missing required" in i for i in result["issues"])

    def test_no_duplicates_when_unique_field_clean(self, validator, clean_df):
        result = validator.validate_dataframe(clean_df, unique_field="id")
        assert not any("duplicate" in i for i in result["issues"])

    def test_duplicate_unique_field_adds_issue(self, validator):
        df = pd.DataFrame({"id": [1, 1, 2], "name": ["a", "b", "c"]})
        result = validator.validate_dataframe(df, unique_field="id")
        assert any("duplicate" in i for i in result["issues"])
        assert result["valid"] is False

    def test_missing_unique_field_fails(self, validator):
        result = validator.validate_dataframe(
            pd.DataFrame({"x": [1]}), unique_field="id"
        )
        assert result["valid"] is False
        assert "id" in result["issues"][0]

    @pytest.mark.parametrize(
        "values",
        [
            ["offline", "bad"],
            pd.Series(["offline", "bad"], dtype="string"),
            pd.Series(["offline", "offline"], dtype="category"),
            [True, False],
            [float("inf"), -float("inf")],
            pd.to_datetime(["2025-01-01", "2025-01-02"]),
            pd.to_datetime(["2025-01-01", "2025-01-02"], utc=True),
            pd.to_timedelta(["10:00:00", "11:00:00"]),
            [1 + 2j, 3 + 0j],
            pd.Series([np.ma.masked, np.bool_(True)], dtype=object),
        ],
    )
    def test_no_usable_measurements(self, validator, values):
        result = validator.validate_dataframe(pd.DataFrame({"value": values}))
        assert result["valid"] is False
        assert result["quality_score"] == 95
        assert result["type_issues"] == ["value: 2 non-numeric values"]

    def test_zero_filled_sparse_measurements(self, validator):
        values = pd.Series(
            [0.0, 0.0, 25.0, 0.0, 0.0], dtype=pd.SparseDtype("float64", 0)
        )
        result = validator.validate_dataframe(pd.DataFrame({"value": values}))
        assert result["valid"] is True
        assert result["quality_score"] == 100
        assert result["issues"] == []

    def test_mixed_measurements_count_only_finite_reals(self, validator):
        values = pd.Series(
            [
                np.int32(0),
                "2.5",
                True,
                np.bool_(False),
                np.ma.masked,
                np.timedelta64(1, "ns"),
                np.datetime64("2025-01-01"),
                datetime(2025, 1, 1),
                timedelta(hours=1),
                np.complex128(2),
                "bad",
            ],
            dtype=object,
        )
        result = validator.validate_dataframe(pd.DataFrame({"value": values}))
        assert result["valid"] is True
        assert result["type_issues"] == ["value: 9 non-numeric values"]

    def test_fully_missing_measurements_only_penalize_missingness(self, validator):
        df = pd.DataFrame({"value": [None, np.nan]})
        result = validator.validate_dataframe(df)
        assert result["valid"] is False
        assert result["quality_score"] == 60
        assert not result.get("type_issues")

    def test_missing_threshold_before_rounding(self, validator):
        df = pd.DataFrame({"a": [None] * 61 + [1] * 142})
        result = validator.validate_dataframe(df)
        assert result["valid"] is False
        assert result["quality_score"] == 60

    def test_null_is_not_a_type_error(self, validator):
        df = pd.DataFrame({"value": [1, 2, 3, 4, None]})
        result = validator.validate_dataframe(df)
        assert not result.get("type_issues")
        assert result["quality_score"] == 80

    def test_duplicate_columns_fail(self, validator):
        df = pd.DataFrame([[1, 2]], columns=["id", "id"])
        result = validator.validate_dataframe(df)
        assert result["valid"] is False
        assert "duplicate column" in result["issues"][0].lower()

    def test_high_missing_data_marks_invalid(self, validator):
        df = pd.DataFrame(
            {
                "a": [None, None, None, None, 1.0],  # 80% missing
                "b": [None, None, None, None, 1.0],
            }
        )
        result = validator.validate_dataframe(df)
        assert result["valid"] is False
        assert any("missing" in i.lower() for i in result["issues"])

    def test_moderate_missing_data_reduces_score(self, validator):
        # ~20% missing — between 15% and 30% threshold
        data = {"a": [None, None, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]}
        df = pd.DataFrame(data)
        result = validator.validate_dataframe(df)
        assert any("missing" in i.lower() for i in result["issues"])

    def test_quality_score_never_below_zero(self, validator):
        df = pd.DataFrame({"x": [None] * 10})
        result = validator.validate_dataframe(df)
        assert result["quality_score"] >= 0.0


class TestCheckMissingData:
    def test_no_missing_returns_empty_dict(self, validator, clean_df):
        result = validator._check_missing_data(clean_df)
        assert result == {}

    def test_missing_column_returns_percentage(self, validator):
        df = pd.DataFrame({"a": [1.0, None, None, None, None]})
        result = validator._check_missing_data(df)
        assert "a" in result
        assert result["a"] == pytest.approx(0.8, abs=0.01)

    def test_fully_present_column_not_in_result(self, validator):
        df = pd.DataFrame({"a": [1, 2, 3], "b": [None, None, None]})
        result = validator._check_missing_data(df)
        assert "a" not in result
        assert "b" in result


class TestGetQualityColor:
    def test_score_above_80_is_green(self, validator):
        assert validator._get_quality_color(90) == "green"
        assert validator._get_quality_color(80) == "green"

    def test_score_between_60_and_80_is_yellow(self, validator):
        assert validator._get_quality_color(75) == "yellow"
        assert validator._get_quality_color(60) == "yellow"

    def test_score_below_60_is_red(self, validator):
        assert validator._get_quality_color(59) == "red"
        assert validator._get_quality_color(0) == "red"


class TestGenerateReport:
    def test_valid_result_shows_pass(self, validator, clean_df):
        results = validator.validate_dataframe(clean_df)
        report = validator.generate_report(results)
        assert "PASS" in report
        assert "100.0" in report

    def test_invalid_result_shows_fail(self, validator):
        results = validator.validate_dataframe(pd.DataFrame())
        report = validator.generate_report(results)
        assert "FAIL" in report

    def test_report_includes_row_and_column_counts(self, validator, clean_df):
        results = validator.validate_dataframe(clean_df)
        report = validator.generate_report(results)
        assert "3" in report  # 3 rows and 3 columns

    def test_report_includes_issue_list(self, validator):
        df = pd.DataFrame({"id": [1, 2]})
        results = validator.validate_dataframe(df, required_fields=["missing_col"])
        report = validator.generate_report(results)
        assert "Issues Found" in report
