"""Tests for incident aggregation."""

import pandas as pd
import pytest

from worldenergydata.safety_analysis.analysis.incident_aggregation import (
    aggregate_by_group,
    aggregate_by_severity,
    aggregate_by_time,
    compute_hurt_index,
    compute_time_series_hurt_index,
)


@pytest.fixture
def incidents_df():
    return pd.DataFrame(
        {
            "asset_id": ["RIG-001", "RIG-001", "RIG-002", "RIG-002", "RIG-001"],
            "occurred_at": pd.to_datetime(
                [
                    "2024-01-01",
                    "2024-01-01",
                    "2024-01-02",
                    "2024-01-03",
                    "2024-01-03",
                ]
            ),
            "actual_severity": ["no_hurt", "minor", "moderate", "minor", "severe"],
            "potential_severity": [
                "minor",
                "moderate",
                "severe",
                "moderate",
                "fatality",
            ],
            "work_activity": [
                "Drilling",
                "Pipe handling",
                "Drilling",
                "Lifting",
                "Drilling",
            ],
        }
    )


class TestAggregation:
    def test_aggregate_by_severity(self, incidents_df):
        result = aggregate_by_severity(incidents_df)
        assert "actual_severity" in result.columns
        assert "count" in result.columns
        assert result["count"].sum() == 5

    def test_aggregate_by_time(self, incidents_df):
        result = aggregate_by_time(incidents_df, freq="D")
        assert "occurred_at" in result.columns
        assert "count" in result.columns

    def test_aggregate_by_group(self, incidents_df):
        result = aggregate_by_group(incidents_df, ["work_activity"])
        assert result[result["work_activity"] == "Drilling"]["count"].iloc[0] == 3

    def test_compute_hurt_index(self, incidents_df):
        result = compute_hurt_index(incidents_df, "work_activity")
        assert "hurt_index" in result.columns
        drilling_idx = result[result["work_activity"] == "Drilling"]["hurt_index"].iloc[
            0
        ]
        # Drilling: no_hurt(0) + moderate(2) + severe(3) = 5
        assert drilling_idx == 5.0

    def test_compute_time_series_hurt_index(self, incidents_df):
        result = compute_time_series_hurt_index(incidents_df, freq="D")
        assert "actual_hurt_index" in result.columns
        assert "potential_hurt_index" in result.columns
        assert len(result) == 3  # 3 unique dates


# --- missing severity is counted, not scored as "No Hurt" (#1873) -------------
def test_hurt_index_states_missing_and_unknown_severity():
    incidents = pd.DataFrame(
        {
            "group": ["a", "a", "a", "a", "b"],
            "actual_severity": pd.array(
                ["fatality", pd.NA, "not a level", "minor", "no_hurt"],
                dtype="string",
            ),
        }
    )
    result = compute_hurt_index(incidents, "group").set_index("group")
    # Hand calculation: a = fatality 4 + minor 1 = 5, with 2 rows unscored.
    assert result.loc["a", "hurt_index"] == 5
    assert result.loc["a", "severity_missing"] == 2
    assert result.loc["b", "hurt_index"] == 0
    assert result.loc["b", "severity_missing"] == 0


def test_time_series_hurt_index_states_missing_per_period():
    from worldenergydata.safety_analysis.analysis.incident_aggregation import (
        compute_time_series_hurt_index,
    )

    incidents = pd.DataFrame(
        {
            "occurred_at": ["2026-01-01", "2026-01-01", "2026-01-02"],
            "actual_severity": ["severe", None, "minor"],
            "potential_severity": [None, None, "fatality"],
        }
    )
    result = compute_time_series_hurt_index(incidents, freq="D")
    assert result["actual_hurt_index"].tolist() == [3, 1]
    assert result["actual_severity_missing"].tolist() == [1, 0]
    assert result["potential_hurt_index"].tolist() == [0, 4]
    assert result["potential_severity_missing"].tolist() == [2, 0]
