"""
Tests for RiskCalibrator, RiskCalibrationReport, CalibrationRecord.
25+ tests across 5 test classes.
"""

from __future__ import annotations

import pandas as pd
import pytest

from worldenergydata.well_planning.risk_calibrator import (
    HSE_TO_RISK_MAP,
    MIN_INCIDENTS_FOR_CALIBRATION,
    CalibrationRecord,
    RiskCalibrationReport,
    RiskCalibrator,
)
from worldenergydata.well_planning.risk_registry import WELL_PLANNING_RISKS

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def synthetic_df() -> pd.DataFrame:
    return RiskCalibrator.synthetic_hse_dataframe()


@pytest.fixture
def fitted_calibrator(synthetic_df: pd.DataFrame) -> RiskCalibrator:
    return RiskCalibrator().calibrate(synthetic_df)


# ---------------------------------------------------------------------------
# TestSyntheticDataFrame — 5 tests
# ---------------------------------------------------------------------------


class TestSyntheticDataFrame:
    def test_shape_default_rows(self, synthetic_df: pd.DataFrame) -> None:
        """Default n_incidents=150 produces exactly 150 rows."""
        assert len(synthetic_df) == 150

    def test_required_columns_present(self, synthetic_df: pd.DataFrame) -> None:
        """DataFrame must contain incident_type, sub_type, severity, date."""
        for col in ("incident_type", "sub_type", "severity", "date"):
            assert col in synthetic_df.columns

    def test_incident_types_valid(self, synthetic_df: pd.DataFrame) -> None:
        """All incident_type values must be keys in HSE_TO_RISK_MAP."""
        valid_types = {k[0] for k in HSE_TO_RISK_MAP.keys()}
        assert set(synthetic_df["incident_type"].unique()).issubset(valid_types)

    def test_sub_types_valid(self, synthetic_df: pd.DataFrame) -> None:
        """All sub_type values must be values (second element) in HSE_TO_RISK_MAP keys."""
        valid_sub = {k[1] for k in HSE_TO_RISK_MAP.keys()}
        assert set(synthetic_df["sub_type"].unique()).issubset(valid_sub)

    def test_custom_n_incidents(self) -> None:
        """n_incidents parameter controls row count."""
        df = RiskCalibrator.synthetic_hse_dataframe(n_incidents=75)
        assert len(df) == 75


# ---------------------------------------------------------------------------
# TestCalibrate — 6 tests
# ---------------------------------------------------------------------------


class TestCalibrate:
    def test_chainable_returns_self(self, synthetic_df: pd.DataFrame) -> None:
        """calibrate() returns the RiskCalibrator instance (chainable)."""
        cal = RiskCalibrator()
        result = cal.calibrate(synthetic_df)
        assert result is cal

    def test_fitted_flag_set_after_calibrate(self, synthetic_df: pd.DataFrame) -> None:
        """Internal _fitted flag is True after calibrate()."""
        cal = RiskCalibrator()
        assert not cal._fitted
        cal.calibrate(synthetic_df)
        assert cal._fitted

    def test_empty_dataframe_sets_fitted(self) -> None:
        """calibrate() with empty DataFrame still marks calibrator as fitted."""
        empty = pd.DataFrame(columns=["incident_type", "sub_type", "severity"])
        cal = RiskCalibrator().calibrate(empty)
        assert cal._fitted

    def test_missing_column_raises_value_error(self) -> None:
        """calibrate() raises ValueError when required columns are absent."""
        bad_df = pd.DataFrame({"incident_type": ["kick"]})
        with pytest.raises(ValueError, match="missing required columns"):
            RiskCalibrator().calibrate(bad_df)

    def test_missing_sub_type_raises_value_error(self) -> None:
        """calibrate() raises ValueError when sub_type column is absent."""
        bad_df = pd.DataFrame({"sub_type": ["pressure_control"]})
        with pytest.raises(ValueError, match="missing required columns"):
            RiskCalibrator().calibrate(bad_df)

    def test_runtime_error_before_calibrate(self) -> None:
        """calibration_report() raises RuntimeError before calibrate() is called."""
        cal = RiskCalibrator()
        with pytest.raises(RuntimeError, match="calibrate\\(\\) must be called"):
            cal.calibration_report()


# ---------------------------------------------------------------------------
# Calendar-year exposure regression tests
# ---------------------------------------------------------------------------


class TestCalendarYearExposure:
    @pytest.mark.parametrize(
        ("years", "expected"),
        [
            ([2020, 2021], 2.0),
            ([2014, 2023], 10.0),
            ([2020, 2020], 1.0),
            ([2022, 2020, 2022], 3.0),
            (["2020", "2021"], 2.0),
            ([2020, None, 2021], 2.0),
        ],
    )
    def test_inclusive_calendar_span(self, years, expected) -> None:
        """Count the full calendar span, including years without incident rows.

        Source: OpenStax, College Algebra 2e (2021), section 9.2,
        "Explicit Formula for an Arithmetic Sequence": an = a1 + d(n - 1).
        Consecutive calendar years have d = 1, so n = last - first + 1.
        Independent hand counts for the synthetic inputs above:
        2020, 2021 -> two years; 2014 through 2023 -> ten years;
        2020 alone -> one year; 2020, 2021, 2022 -> three years.
        Duplicate rows, ordering, numeric strings and missing rows do not
        change the endpoints of these spans. No approximate tolerance is needed.
        """
        df = pd.DataFrame(
            {
                "year": years,
                "incident_type": "kick",
                "sub_type": "pressure_control",
            }
        )
        report = RiskCalibrator().calibrate(df).calibration_report()
        assert report.years_covered == expected

    def test_inclusive_span_sets_annual_incident_rate(self) -> None:
        """Four unit-weight incidents over two calendar years give two per year.

        Hand calculation: 2020 and 2021 are two calendar years (OpenStax,
        College Algebra 2e, 2021, section 9.2; endpoint counting as above).
        Four synthetic recordable rows each have unit weight under the local
        assumption documented in well_planning/docs/agent-pack.md, revision 1
        (2026), section 3 (not an empirically validated calibration value).
        Thus weighted count = 1 + 1 + 1 + 1 = 4; rate = 4 / 2 = 2.
        This tests the denominator, without validating probability coefficients.
        """
        df = pd.DataFrame(
            {
                "year": [2020, 2021, 2020, 2021],
                "incident_type": "kick",
                "sub_type": "pressure_control",
                "severity": "recordable",
            }
        )
        report = RiskCalibrator().calibrate(df).calibration_report()
        record = next(r for r in report.records if r.risk_id == "OP-002")
        assert record.events_per_year == 2.0

    @pytest.mark.parametrize("column", ["date", "incident_date"])
    @pytest.mark.parametrize(
        "values", [[2020, 2021], [2020.0, None], ["2020", "2021"], [2020, "2021-01-01"]]
    )
    def test_years_in_a_date_column_are_rejected(self, column, values) -> None:
        """#1283: pandas reads 2020 as 2,020 ns after 1970, a span of zero days."""
        df = pd.DataFrame(
            {column: values, "incident_type": "kick", "sub_type": "pressure_control"}
        )
        with pytest.raises(ValueError, match=f"{column}.*'year' column"):
            RiskCalibrator().calibrate(df)

    @pytest.mark.parametrize(
        "values",
        [
            ["2020-01-01", "2024-01-01"],
            [pd.Timestamp("2020-01-01"), pd.Timestamp("2024-01-01")],
            ["2020-01-01", None, "2024-01-01"],
        ],
    )
    def test_real_dates_keep_their_elapsed_span(self, values) -> None:
        """1 Jan 2020 to 1 Jan 2024 is 4 * 365 + 1 (leap day 2020) = 1461 days."""
        df = pd.DataFrame(
            {"date": values, "incident_type": "kick", "sub_type": "pressure_control"}
        )
        report = RiskCalibrator().calibrate(df).calibration_report()
        assert report.years_covered == 1461 / 365.25


def test_synthetic_rows_name_no_real_company(synthetic_df) -> None:
    """Same rule as #1240: synthetic incidents use neutral codenames."""
    assert set(synthetic_df["operator"]) == {f"OPERATOR-{c}" for c in "ABCDE"}


# ---------------------------------------------------------------------------
# TestCalibrationReport — 6 tests
# ---------------------------------------------------------------------------


class TestCalibrationReport:
    def test_report_type(self, fitted_calibrator: RiskCalibrator) -> None:
        """calibration_report() returns a RiskCalibrationReport instance."""
        report = fitted_calibrator.calibration_report()
        assert isinstance(report, RiskCalibrationReport)

    def test_records_list_of_calibration_records(
        self, fitted_calibrator: RiskCalibrator
    ) -> None:
        """All entries in report.records are CalibrationRecord instances."""
        report = fitted_calibrator.calibration_report()
        for rec in report.records:
            assert isinstance(rec, CalibrationRecord)

    def test_events_per_year_non_negative(
        self, fitted_calibrator: RiskCalibrator
    ) -> None:
        """All events_per_year values are >= 0."""
        report = fitted_calibrator.calibration_report()
        for rec in report.records:
            assert rec.events_per_year >= 0.0

    def test_coverage_pct_between_0_and_100(
        self, fitted_calibrator: RiskCalibrator
    ) -> None:
        """coverage_pct is within [0, 100]."""
        report = fitted_calibrator.calibration_report()
        assert 0.0 <= report.coverage_pct <= 100.0

    def test_total_incidents_used_positive(
        self, fitted_calibrator: RiskCalibrator
    ) -> None:
        """total_incidents_used is > 0 when synthetic data is used."""
        report = fitted_calibrator.calibration_report()
        assert report.total_incidents_used > 0

    def test_to_dataframe_columns(self, fitted_calibrator: RiskCalibrator) -> None:
        """to_dataframe() returns a DataFrame with the expected columns."""
        df = fitted_calibrator.calibration_report().to_dataframe()
        expected_cols = {
            "risk_id",
            "category",
            "events_per_year",
            "calibrated_probability",
            "baseline_probability",
            "confidence",
            "data_driven",
        }
        assert expected_cols.issubset(set(df.columns))


# ---------------------------------------------------------------------------
# TestRiskProbability — 5 tests
# ---------------------------------------------------------------------------


class TestRiskProbability:
    def test_return_type_is_float_bool(self, fitted_calibrator: RiskCalibrator) -> None:
        """risk_probability() returns (float, bool)."""
        prob, is_data_driven = fitted_calibrator.risk_probability("OP-002")
        assert isinstance(prob, float)
        assert isinstance(is_data_driven, bool)

    def test_probability_in_range(self, fitted_calibrator: RiskCalibrator) -> None:
        """All calibrated probabilities are in [0.05, 0.95]."""
        for risk in WELL_PLANNING_RISKS:
            prob, _ = fitted_calibrator.risk_probability(risk.risk_id)
            assert (
                0.05 <= prob <= 0.95
            ), f"{risk.risk_id} probability {prob} out of range"

    def test_unfitted_fallback_returns_baseline(self) -> None:
        """Unfitted calibrator returns baseline probability and is_data_driven=False."""
        cal = RiskCalibrator()
        # OP-001 has baseline 0.6
        prob, is_data_driven = cal.risk_probability("OP-001")
        assert not is_data_driven
        assert prob == pytest.approx(0.6)

    def test_data_driven_detection(self, synthetic_df: pd.DataFrame) -> None:
        """Risks with enough incidents are flagged as data_driven=True."""
        cal = RiskCalibrator().calibrate(synthetic_df)
        any_data_driven = False
        for risk in WELL_PLANNING_RISKS:
            _, is_dd = cal.risk_probability(risk.risk_id)
            if is_dd:
                any_data_driven = True
                break
        assert (
            any_data_driven
        ), "Expected at least one data-driven risk after calibration"

    def test_unknown_risk_id_fallback(self, fitted_calibrator: RiskCalibrator) -> None:
        """Unknown risk_id returns (0.5, False) from baseline fallback."""
        prob, is_data_driven = fitted_calibrator.risk_probability("XX-999")
        assert not is_data_driven
        assert prob == pytest.approx(0.5)


# ---------------------------------------------------------------------------
# TestCalibrateRegistry — 5 tests
# ---------------------------------------------------------------------------


class TestCalibrateRegistry:
    def test_returns_list(self, fitted_calibrator: RiskCalibrator) -> None:
        """calibrate_registry() returns a list."""
        result = fitted_calibrator.calibrate_registry()
        assert isinstance(result, list)

    def test_all_risks_present(self, fitted_calibrator: RiskCalibrator) -> None:
        """calibrate_registry() returns exactly as many risks as the registry."""
        result = fitted_calibrator.calibrate_registry()
        assert len(result) == len(WELL_PLANNING_RISKS)

    def test_all_risk_ids_present(self, fitted_calibrator: RiskCalibrator) -> None:
        """All original risk_ids appear in the calibrated list."""
        result = fitted_calibrator.calibrate_registry()
        original_ids = {r.risk_id for r in WELL_PLANNING_RISKS}
        calibrated_ids = {r.risk_id for r in result}
        assert original_ids == calibrated_ids

    def test_updated_probabilities_in_range(
        self, fitted_calibrator: RiskCalibrator
    ) -> None:
        """All updated probability values are within [0.05, 0.95]."""
        result = fitted_calibrator.calibrate_registry()
        for risk in result:
            assert (
                0.05 <= risk.probability <= 0.95
            ), f"{risk.risk_id} probability {risk.probability} out of range"

    def test_risk_score_consistent_with_probability(
        self, fitted_calibrator: RiskCalibrator
    ) -> None:
        """risk_score equals severity.value * probability (within floating tolerance)."""
        result = fitted_calibrator.calibrate_registry()
        for risk in result:
            expected_score = risk.severity.value * risk.probability
            assert risk.risk_score == pytest.approx(expected_score, abs=1e-3), (
                f"{risk.risk_id}: score {risk.risk_score} != "
                f"severity {risk.severity.value} * prob {risk.probability}"
            )
