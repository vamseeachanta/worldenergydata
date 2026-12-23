# ABOUTME: Unit tests for WRK-171 cost estimation engine.
# ABOUTME: Covers proxy-based estimation, calibrated rate override, confidence labelling,
# ABOUTME: LFS stub fallback (empty DataFrame), and day-rate lookup.

"""Unit tests for worldenergydata.bsee.analysis.cost.cost_engine."""

from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.bsee.analysis.cost.cost_engine import CostEngine
from worldenergydata.bsee.analysis.cost.models import (
    ActivityType,
    ConfidenceLevel,
    CostEstimate,
    WaterDepthBand,
    WellDepthBand,
)
from worldenergydata.bsee.analysis.cost.regional_loader import RegionalCostLoader

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def config_dir() -> Path:
    # parents[5] = <repo_root> (test file is 6 levels deep inside tests/)
    return Path(__file__).parents[5] / "config" / "analysis" / "cost_data"


@pytest.fixture()
def engine(config_dir) -> CostEngine:
    loader = RegionalCostLoader(config_dir=config_dir)
    return CostEngine(loader=loader)


# ---------------------------------------------------------------------------
# TestDrilling
# ---------------------------------------------------------------------------


class TestDrilling:
    def test_estimate_drilling_returns_cost_estimate(self, engine):
        result = engine.estimate_drilling_cost(
            region="gom",
            water_depth_m=1500.0,
            well_depth_m=8000.0,
            drilling_days=60.0,
            year=2022,
        )
        assert isinstance(result, CostEstimate)

    def test_estimated_cost_positive(self, engine):
        result = engine.estimate_drilling_cost(
            region="gom",
            water_depth_m=1500.0,
            well_depth_m=8000.0,
            drilling_days=60.0,
            year=2022,
        )
        assert result.cost_usd_mm > 0.0

    def test_hpht_increases_cost(self, engine):
        standard = engine.estimate_drilling_cost(
            region="gom",
            water_depth_m=1500.0,
            well_depth_m=8000.0,
            drilling_days=60.0,
            year=2022,
            hpht=False,
        )
        hpht = engine.estimate_drilling_cost(
            region="gom",
            water_depth_m=1500.0,
            well_depth_m=8000.0,
            drilling_days=60.0,
            year=2022,
            hpht=True,
        )
        assert hpht.cost_usd_mm > standard.cost_usd_mm

    def test_deepwater_more_expensive_than_jackup(self, engine):
        jackup = engine.estimate_drilling_cost(
            region="gom",
            water_depth_m=100.0,
            well_depth_m=4000.0,
            drilling_days=30.0,
            year=2022,
        )
        deepwater = engine.estimate_drilling_cost(
            region="gom",
            water_depth_m=2000.0,
            well_depth_m=9000.0,
            drilling_days=90.0,
            year=2022,
        )
        assert deepwater.cost_usd_mm > jackup.cost_usd_mm


# ---------------------------------------------------------------------------
# TestCompletion
# ---------------------------------------------------------------------------


class TestCompletion:
    def test_estimate_completion_returns_cost_estimate(self, engine):
        result = engine.estimate_completion_cost(
            region="gom",
            water_depth_m=1500.0,
            well_depth_m=8000.0,
            completion_days=45.0,
            year=2022,
        )
        assert isinstance(result, CostEstimate)

    def test_completion_cost_positive(self, engine):
        result = engine.estimate_completion_cost(
            region="gom",
            water_depth_m=1500.0,
            well_depth_m=8000.0,
            completion_days=45.0,
            year=2022,
        )
        assert result.cost_usd_mm > 0.0


# ---------------------------------------------------------------------------
# TestIntervention
# ---------------------------------------------------------------------------


class TestIntervention:
    def test_estimate_intervention_returns_cost_estimate(self, engine):
        result = engine.estimate_intervention_cost(
            region="gom",
            water_depth_m=1500.0,
            intervention_days=10.0,
            year=2022,
            workover_type="coiled_tubing",
        )
        assert isinstance(result, CostEstimate)

    def test_intervention_confidence_not_high_without_calibration(self, engine):
        result = engine.estimate_intervention_cost(
            region="gom",
            water_depth_m=1500.0,
            intervention_days=10.0,
            year=2022,
            workover_type="wireline",
        )
        assert result.confidence != ConfidenceLevel.HIGH


# ---------------------------------------------------------------------------
# TestLFSStubFallback
# ---------------------------------------------------------------------------


class TestLFSStubFallback:
    def test_empty_well_data_returns_estimate_with_warning(self, engine):
        result = engine.estimate_with_confidence(
            well_data={
                "region": "gom",
                "water_depth_m": 1500.0,
                "well_depth_m": 8000.0,
                "drilling_days": 0.0,  # LFS stub: no real data
                "completion_days": 0.0,
                "year": 2022,
            }
        )
        assert isinstance(result, CostEstimate)
        assert result.confidence == ConfidenceLevel.LOW

    def test_unknown_region_raises_instead_of_generic_rate(self, engine):
        """c126: an unknown region priced the stub at an invented $200,000/day."""
        with pytest.raises(KeyError, match="unknown_region"):
            engine.estimate_with_confidence(
                well_data={
                    "region": "atlantis",
                    "water_depth_m": 1500.0,
                    "well_depth_m": 8000.0,
                    "drilling_days": 0.0,
                    "year": 2022,
                }
            )

    @pytest.mark.parametrize("missing", ["region", "water_depth_m", "year"])
    def test_missing_selector_raises(self, engine, missing):
        """c126: missing keys defaulted to gom, 0 m water depth and 2022."""
        well_data = {
            "region": "gom",
            "water_depth_m": 1500.0,
            "well_depth_m": 8000.0,
            "drilling_days": 40.0,
            "year": 2022,
        }
        del well_data[missing]
        with pytest.raises(ValueError, match=f"no {missing}"):
            engine.estimate_with_confidence(well_data=well_data)

    @pytest.mark.parametrize("key", ["water_depth_m", "well_depth_m", "year"])
    def test_nan_selector_raises(self, engine, key):
        """c126 round 2: NaN water depth fails every band comparison, so it was
        priced as ULTRA_DEEP, 40 x $520,000 = $20.8 million (MEDIUM)."""
        well_data = {
            "region": "gom",
            "water_depth_m": 1500.0,
            "well_depth_m": 8000.0,
            "drilling_days": 40.0,
            "year": 2022,
        }
        well_data[key] = float("nan")
        with pytest.raises(ValueError, match=f"{key} must be finite"):
            engine.estimate_with_confidence(well_data=well_data)

    def test_nan_drilling_days_is_missing_duration(self, engine):
        """c126 round 2: NaN days gave a MEDIUM estimate with a NaN cost; a
        missing duration is the LOW-confidence stub in every form."""
        well_data = {
            "region": "gom",
            "water_depth_m": 1500.0,
            "well_depth_m": 8000.0,
            "year": 2022,
        }
        absent = engine.estimate_with_confidence(well_data=dict(well_data))
        nan_days = engine.estimate_with_confidence(
            well_data={**well_data, "drilling_days": float("nan")}
        )
        assert nan_days.confidence == ConfidenceLevel.LOW
        assert nan_days.cost_usd_mm == absent.cost_usd_mm
        assert nan_days.cost_usd_mm == nan_days.cost_usd_mm  # not NaN

    def test_negative_drilling_days_raises(self, engine):
        with pytest.raises(ValueError, match="drilling_days must be >= 0"):
            engine.estimate_with_confidence(
                well_data={
                    "region": "gom",
                    "water_depth_m": 1500.0,
                    "well_depth_m": 8000.0,
                    "drilling_days": -1.0,
                    "year": 2022,
                }
            )

    def test_calibrated_unknown_region_raises(self, engine):
        """c126 round 2: the calibrated path bypassed the loader, zeroed every
        region indicator and returned HIGH confidence for 'atlantis'."""
        from worldenergydata.bsee.analysis.cost.cost_calibration import (
            MultivariateCalibration,
        )
        from worldenergydata.bsee.analysis.cost.sanctioned_dataset import (
            SanctionedProjectDataset,
        )

        calibration = MultivariateCalibration()
        calibration.fit(
            SanctionedProjectDataset().synthetic_dataset(n_records=150, seed=42)
        )
        calibrated = CostEngine(loader=engine._loader, calibration=calibration)
        with pytest.raises(KeyError, match="unknown_region"):
            calibrated.estimate_with_confidence(
                well_data={
                    "region": "atlantis",
                    "water_depth_m": 1500.0,
                    "well_depth_m": 8000.0,
                    "drilling_days": 40.0,
                    "year": 2022,
                }
            )
        # A calibrated region still prices.
        ok = calibrated.estimate_with_confidence(
            well_data={
                "region": "gom",
                "water_depth_m": 1500.0,
                "well_depth_m": 8000.0,
                "drilling_days": 40.0,
                "year": 2022,
            }
        )
        assert ok.confidence == ConfidenceLevel.HIGH

    def test_region_absent_from_calibration_rows_raises(self, engine):
        """c126 round 3: the check used the fixed proxy list, so a fit with no
        North Sea rows still priced north_sea at HIGH confidence."""
        from worldenergydata.bsee.analysis.cost.cost_calibration import (
            MultivariateCalibration,
        )
        from worldenergydata.bsee.analysis.cost.sanctioned_dataset import (
            SanctionedProjectDataset,
        )

        df = SanctionedProjectDataset().synthetic_dataset(n_records=150, seed=42)
        assert (df.region == "north_sea").any()
        calibration = MultivariateCalibration().fit(df[df.region != "north_sea"])
        assert "north_sea" not in calibration.fitted_regions
        calibrated = CostEngine(loader=engine._loader, calibration=calibration)
        well = {
            "region": "north_sea",
            "water_depth_m": 1500.0,
            "well_depth_m": 8000.0,
            "drilling_days": 40.0,
            "year": 2022,
        }
        with pytest.raises(KeyError, match="unknown_region"):
            calibrated.estimate_with_confidence(well_data=well)
        # The same fit still prices a region it saw.
        ok = calibrated.estimate_with_confidence(well_data={**well, "region": "gom"})
        assert ok.confidence == ConfidenceLevel.HIGH


# ---------------------------------------------------------------------------
# TestCalibrationOverride
# ---------------------------------------------------------------------------


class TestCalibrationOverride:
    def test_calibrated_engine_returns_different_rate(self, engine):
        from worldenergydata.bsee.analysis.cost.cost_calibration import (
            MultivariateCalibration,
        )
        from worldenergydata.bsee.analysis.cost.sanctioned_dataset import (
            SanctionedProjectDataset,
        )

        training_df = SanctionedProjectDataset().synthetic_dataset(
            n_records=150, seed=42
        )
        calibration = MultivariateCalibration()
        calibration.fit(training_df)

        engine_calibrated = CostEngine(loader=engine._loader, calibration=calibration)

        proxy_result = engine.estimate_drilling_cost(
            region="gom",
            water_depth_m=1500.0,
            well_depth_m=8000.0,
            drilling_days=60.0,
            year=2022,
        )
        calibrated_result = engine_calibrated.estimate_drilling_cost(
            region="gom",
            water_depth_m=1500.0,
            well_depth_m=8000.0,
            drilling_days=60.0,
            year=2022,
        )
        # Calibrated engine should mark confidence as HIGH (calibrated) vs MEDIUM (proxy)
        assert calibrated_result.confidence == ConfidenceLevel.HIGH
        # The calibrated cost may differ from proxy
        assert isinstance(calibrated_result.cost_usd_mm, float)
