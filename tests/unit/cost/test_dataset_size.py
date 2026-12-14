"""
ABOUTME: Coverage of public cost data and the optional WRK-171 calibration set.
"""

from __future__ import annotations

from worldenergydata.cost.data_collection.calibration_schema import (
    Confidence,
    CostDataPoint,
    WaterDepthBand,
)
from worldenergydata.cost.data_collection.public_dataset import load_public_dataset


class TestDatasetSizeRequirements:
    """Measure public coverage separately from derived calibration offsets."""

    def test_derived_offsets_require_opt_in(self):
        public = load_public_dataset()
        calibration = load_public_dataset(include_derived=True)
        assert len(calibration) >= 100
        assert public == [r for r in calibration if r.provenance != "derived"]
        offsets = [r for r in calibration if r.provenance == "derived"]
        assert len(offsets) == 29
        assert all("calibration offset" in r.project_name for r in offsets)
        assert all("calibration offset" not in r.project_name for r in public)

    def test_all_records_are_valid_cost_data_points(self):
        """Every record is a valid CostDataPoint instance."""
        records = load_public_dataset()
        for rec in records:
            assert isinstance(rec, CostDataPoint)

    def test_dataset_covers_at_least_five_regions(self):
        """Dataset spans at least 5 distinct geographic regions."""
        records = load_public_dataset()
        regions = {r.region for r in records}
        assert (
            len(regions) >= 5
        ), f"Expected >= 5 regions, got {len(regions)}: {regions}"

    def test_dataset_includes_all_water_depth_bands(self):
        """Dataset contains records in all four water depth bands."""
        records = load_public_dataset()
        bands = {r.water_depth_band for r in records}
        assert bands == set(
            WaterDepthBand
        ), f"Missing depth bands: {set(WaterDepthBand) - bands}"

    def test_reported_sanction_year_coverage(self):
        """The previous 2008 start came from a manufactured Mad Dog offset."""
        years = {r.year_sanction for r in load_public_dataset()}
        assert {2010, 2023} <= years
        calibration = load_public_dataset(include_derived=True)
        assert {r.year_sanction for r in calibration} == years

    def test_dataset_includes_hpht_records(self):
        """At least some records are HPHT (high-pressure high-temperature)."""
        records = load_public_dataset()
        hpht_count = sum(1 for r in records if r.hpht)
        assert hpht_count >= 3, f"Expected >= 3 HPHT records, got {hpht_count}"

    def test_high_confidence_records_present(self):
        """At least half the records have high or medium confidence."""
        records = load_public_dataset()
        high_or_medium = sum(
            1 for r in records if r.confidence in (Confidence.HIGH, Confidence.MEDIUM)
        )
        assert (
            high_or_medium >= len(records) * 0.5
        ), f"Too many low-confidence records: {high_or_medium}/{len(records)}"
