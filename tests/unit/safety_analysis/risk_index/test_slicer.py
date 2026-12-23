"""Tests for HSE Risk Index multi-dimensional slicer."""

import pandas as pd
import pytest

from worldenergydata.safety_analysis.risk_index.slicer import RiskSlicer


def _make_incidents(n: int, **overrides) -> pd.DataFrame:
    """Create a minimal incident DataFrame for testing."""
    base = {
        "incident_date": pd.date_range("2020-01-01", periods=n, freq="ME"),
        "severity": ["minor"] * n,
        "incident_type": ["violation"] * n,
        "description": ["test incident"] * n,
        "field_name": ["Field A"] * n,
        "water_depth_ft": [1000.0] * n,
        "fatalities": [0] * n,
        "injuries": [0] * n,
    }
    base.update(overrides)
    return pd.DataFrame(base)


class TestSliceByField:
    """Group incidents by field and compute per-field risk metrics."""

    def test_single_field_returns_one_row(self):
        df = _make_incidents(10, field_name=["Alpha"] * 10)
        slicer = RiskSlicer()
        result = slicer.slice_by_field(df)
        assert len(result) == 1
        assert result.iloc[0]["group_key"] == "Alpha"

    def test_two_fields_returns_two_rows(self):
        df = _make_incidents(10, field_name=["Alpha"] * 5 + ["Beta"] * 5)
        slicer = RiskSlicer()
        result = slicer.slice_by_field(df)
        assert len(result) == 2
        keys = set(result["group_key"])
        assert keys == {"Alpha", "Beta"}

    def test_incident_count_per_field(self):
        df = _make_incidents(15, field_name=["Alpha"] * 10 + ["Beta"] * 5)
        slicer = RiskSlicer()
        result = slicer.slice_by_field(df)
        alpha = result[result["group_key"] == "Alpha"].iloc[0]
        beta = result[result["group_key"] == "Beta"].iloc[0]
        assert alpha["total_incidents"] == 10
        assert beta["total_incidents"] == 5

    def test_empty_input_returns_empty(self):
        df = pd.DataFrame(columns=["field_name", "severity", "fatalities", "injuries"])
        slicer = RiskSlicer()
        result = slicer.slice_by_field(df)
        assert len(result) == 0

    def test_missing_field_name_grouped_as_unknown(self):
        df = _make_incidents(5, field_name=[None, "Alpha", None, "Alpha", None])
        slicer = RiskSlicer()
        result = slicer.slice_by_field(df)
        assert "Unknown" in result["group_key"].values


class TestSliceByWaterDepth:
    """Group incidents by water depth band."""

    def test_three_bands(self):
        depths = [200, 300, 1000, 2000, 6000, 8000]
        df = _make_incidents(6, water_depth_ft=depths)
        slicer = RiskSlicer()
        result = slicer.slice_by_water_depth(df)
        keys = set(result["group_key"])
        assert "shallow" in keys
        assert "mid" in keys
        assert "deep" in keys

    def test_shallow_boundary_at_500(self):
        df = _make_incidents(2, water_depth_ft=[500, 501])
        slicer = RiskSlicer()
        result = slicer.slice_by_water_depth(df)
        shallow = result[result["group_key"] == "shallow"]
        mid = result[result["group_key"] == "mid"]
        assert len(shallow) == 1
        assert shallow.iloc[0]["total_incidents"] == 1
        assert len(mid) == 1

    def test_missing_depth_classified_as_unknown(self):
        df = _make_incidents(3, water_depth_ft=[None, 1000, None])
        slicer = RiskSlicer()
        result = slicer.slice_by_water_depth(df)
        assert "unknown" in result["group_key"].values


class TestSliceByEra:
    """Group incidents by geological era."""

    def test_groups_by_era(self):
        df = _make_incidents(
            6,
            geological_era=[
                "Oligocene",
                "Oligocene",
                "Eocene",
                "Eocene",
                "Paleocene",
                "Paleocene",
            ],
        )
        slicer = RiskSlicer()
        result = slicer.slice_by_era(df)
        assert len(result) == 3

    def test_missing_era_classified_as_unknown(self):
        df = _make_incidents(3, geological_era=[None, "Eocene", None])
        slicer = RiskSlicer()
        result = slicer.slice_by_era(df)
        assert "Unknown" in result["group_key"].values

    def test_incident_count_per_era(self):
        df = _make_incidents(
            5,
            geological_era=["Oligocene", "Oligocene", "Oligocene", "Eocene", "Eocene"],
        )
        slicer = RiskSlicer()
        result = slicer.slice_by_era(df)
        oligo = result[result["group_key"] == "Oligocene"].iloc[0]
        eocene = result[result["group_key"] == "Eocene"].iloc[0]
        assert oligo["total_incidents"] == 3
        assert eocene["total_incidents"] == 2


class TestSliceMetrics:
    """Verify that sliced results contain required metric columns."""

    def test_has_required_columns(self):
        df = _make_incidents(10)
        slicer = RiskSlicer()
        result = slicer.slice_by_field(df)
        required = {
            "group_key",
            "group_type",
            "total_incidents",
            "fatalities",
            "injuries",
            "fatality_rate",
            "injury_rate",
        }
        assert required.issubset(set(result.columns))

    def test_fatality_rate_computed(self):
        df = _make_incidents(10, fatalities=[1, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        slicer = RiskSlicer()
        result = slicer.slice_by_field(df)
        assert result.iloc[0]["fatality_rate"] == pytest.approx(0.1)

    def test_injury_rate_computed(self):
        df = _make_incidents(5, injuries=[1, 1, 0, 0, 0])
        slicer = RiskSlicer()
        result = slicer.slice_by_field(df)
        assert result.iloc[0]["injury_rate"] == pytest.approx(0.4)


class TestSliceCountsNotSilentlyZero:
    """Casualty counts and depths are not read as zero or unknown (#2511)."""

    def test_thousands_separator_raises(self):
        # On main "1,234" was coerced to NaN and summed as 0: fatalities 3
        # instead of 1,237 (understated by 1,234, 1 of 3 rows).
        df = _make_incidents(3, fatalities=[1, "1,234", 2])
        with pytest.raises(ValueError, match="fatalities: 1 of 3"):
            RiskSlicer().slice_by_field(df)

    def test_text_count_raises(self):
        df = _make_incidents(2, injuries=["n/a", 1])
        with pytest.raises(ValueError, match="injuries: 1 of 2"):
            RiskSlicer().slice_by_era(df.assign(geological_era="Eocene"))

    def test_blank_count_is_counted_as_unknown(self):
        df = _make_incidents(
            4,
            field_name=["Alpha", "Alpha", "Beta", "Beta"],
            fatalities=[1, None, 2, 0],
            injuries=[0, 0, "", 3],
        )
        result = RiskSlicer().slice_by_field(df)
        alpha = result[result["group_key"] == "Alpha"].iloc[0]
        beta = result[result["group_key"] == "Beta"].iloc[0]
        assert alpha["fatalities"] == 1
        assert beta["fatalities"] == 2
        assert beta["injuries"] == 3
        assert result.attrs["casualties_unknown"] == {
            "fatalities": {"Alpha": 1},
            "injuries": {"Beta": 1},
        }

    def test_absent_count_column_is_unknown_not_zero(self):
        df = _make_incidents(3).drop(columns=["injuries"])
        result = RiskSlicer().slice_by_field(df)
        assert result.iloc[0]["injuries"] == 0
        assert result.attrs["casualties_unknown"]["injuries"] == {"Field A": 3}

    def test_complete_counts_report_no_unknowns(self):
        result = RiskSlicer().slice_by_field(_make_incidents(3))
        assert result.attrs["casualties_unknown"] == {
            "fatalities": {},
            "injuries": {},
        }

    def test_depth_with_thousands_separator_raises(self):
        # On main "1,234" ft fell into the "unknown" band without a message.
        df = _make_incidents(2, water_depth_ft=["1,234", 300])
        with pytest.raises(ValueError, match="water_depth_ft: 1 of 2"):
            RiskSlicer().slice_by_water_depth(df)

    # Review of #2618: an all-NaT (datetime-typed) column reached
    # pd.to_numeric, which reads datetimes as their int64 nanoseconds, so NaT
    # became -9223372036854775808 and was not counted as unknown.
    def test_nat_count_is_unknown_not_int64_min(self):
        df = _make_incidents(1, injuries=[pd.NaT])
        result = RiskSlicer().slice_by_field(df)
        assert result.iloc[0]["injuries"] == 0
        assert result.attrs["casualties_unknown"]["injuries"] == {"Field A": 1}

    def test_two_nat_counts_do_not_wrap_to_zero_unreported(self):
        # Two int64 minima wrap to 0 on summing, which hid both blanks.
        df = _make_incidents(2, injuries=[pd.NaT, pd.NaT])
        result = RiskSlicer().slice_by_field(df)
        assert result.iloc[0]["injuries"] == 0
        assert result.attrs["casualties_unknown"]["injuries"] == {"Field A": 2}

    def test_nat_depth_is_unknown_band_not_shallow(self):
        df = _make_incidents(1, water_depth_ft=[pd.NaT])
        result = RiskSlicer().slice_by_water_depth(df)
        assert result.iloc[0]["group_key"] == "unknown"
