# ABOUTME: WRK-171 cost estimation engine — proxy + calibrated rates with confidence labelling.
# ABOUTME: Supports drilling, completion, and intervention cost estimation. Handles LFS stubs.

"""Cost estimation engine (WRK-171).

Provides proxy-based and calibrated cost estimates for:
- Drilling (day rate × drilling days)
- Completion (day rate × completion days)
- Intervention (day rate × intervention days)
- Combined estimate via ``estimate_with_confidence``

When a ``MultivariateCalibration`` instance is provided, the calibrated model
overrides proxy rates and marks confidence as HIGH.  Without calibration,
proxy rates are used with confidence MEDIUM.  Zero-day inputs (LFS stub
fallback) return LOW-confidence estimates.
"""

from __future__ import annotations

import logging
import math

from worldenergydata.bsee.analysis.cost.models import (
    ActivityType,
    ConfidenceLevel,
    CostEstimate,
    WellDepthBand,
    classify_water_depth_band,
    classify_well_depth_band,
)
from worldenergydata.bsee.analysis.cost.regional_loader import RegionalCostLoader

logger = logging.getLogger(__name__)

_DEFAULT_COMPLETION_DAYS = 45.0
_DEFAULT_DRILLING_DAYS = 60.0


def _finite(name: str, value) -> float:
    """Return ``value`` as a finite float or raise, naming the input.

    NaN fails every band comparison and lands in the deepest band, so a
    missing depth would be priced as ultra-deep water.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number, got {value!r}") from None
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return number


class CostEngine:
    """Proxy + calibrated cost estimator.

    Args:
        loader: RegionalCostLoader instance providing day-rate database.
        calibration: Optional fitted MultivariateCalibration.  When provided,
            calibrated predictions override proxy rates.
    """

    def __init__(
        self,
        loader: RegionalCostLoader,
        calibration=None,  # Optional[MultivariateCalibration] — avoid circular import
    ) -> None:
        self._loader = loader
        self._calibration = calibration

    def _check_selectors(
        self, region: str, water_depth_m: float, well_depth_m: float, year
    ) -> None:
        """Reject non-finite selectors and regions the pricing path lacks.

        Checked before the pricing path is chosen: the calibrated model
        one-hot encodes its own region list and would price an unknown
        region with every region indicator at zero.
        """
        _finite("water_depth_m", water_depth_m)
        _finite("well_depth_m", well_depth_m)
        _finite("year", year)
        known = set(self._loader.available_regions())
        if self._calibration is not None and self._calibration.is_fitted:
            # Only regions with training rows are calibrated; the fixed
            # one-hot list would let an unfitted region through as HIGH.
            from worldenergydata.bsee.analysis.cost._calibration_features import (
                PROXY_REGIONS,
            )

            fitted = self._calibration.fitted_regions & set(PROXY_REGIONS)
            known = {r for r in known if r.lower() in fitted}
        if region not in known:
            raise KeyError(f"unknown_region {region!r}. Available: {sorted(known)}")

    # ------------------------------------------------------------------
    # Public API — drilling
    # ------------------------------------------------------------------

    def estimate_drilling_cost(
        self,
        region: str,
        water_depth_m: float,
        well_depth_m: float,
        drilling_days: float,
        year: int,
        hpht: bool = False,
        subsea: bool = True,
    ) -> CostEstimate:
        """Estimate drilling cost.

        Args:
            region: Region key.
            water_depth_m: Water depth in metres.
            well_depth_m: Well TVD in metres.
            drilling_days: Duration of drilling activity in days.
            year: Year of drilling.
            hpht: HPHT flag.
            subsea: Subsea flag.

        Returns:
            CostEstimate with confidence labelled per data availability.
        """
        self._check_selectors(region, water_depth_m, well_depth_m, year)
        water_band = classify_water_depth_band(water_depth_m)
        well_band = classify_well_depth_band(well_depth_m)

        if self._calibration is not None and self._calibration.is_fitted:
            cost_mm = self._calibration.predict(
                region=region,
                water_depth_m=water_depth_m,
                well_depth_m=well_depth_m,
                activity_type=ActivityType.DRILLING,
                year=year,
                hpht=hpht,
                subsea=subsea,
            )
            effective_days = max(drilling_days, _DEFAULT_DRILLING_DAYS)
            day_rate = (cost_mm * 1_000_000) / effective_days
            confidence = ConfidenceLevel.HIGH
            source = "calibrated_model"
        else:
            day_rate = self._loader.get_day_rate(
                region=region,
                water_depth_band=water_band,
                activity_type=ActivityType.DRILLING,
                year=year,
                hpht=hpht,
            )
            cost_mm = (day_rate * drilling_days) / 1_000_000
            confidence = ConfidenceLevel.MEDIUM
            source = "proxy_day_rate"

        return CostEstimate(
            activity_type=ActivityType.DRILLING,
            region=region,
            water_depth_band=water_band,
            well_depth_band=well_band,
            cost_usd_mm=round(cost_mm, 4),
            cost_per_day_usd=round(day_rate, 2),
            duration_days=drilling_days,
            confidence=confidence,
            source=source,
            year=year,
        )

    # ------------------------------------------------------------------
    # Public API — completion
    # ------------------------------------------------------------------

    def estimate_completion_cost(
        self,
        region: str,
        water_depth_m: float,
        well_depth_m: float,
        completion_days: float,
        year: int,
        hpht: bool = False,
        subsea: bool = True,
    ) -> CostEstimate:
        """Estimate completion cost.

        Args:
            region: Region key.
            water_depth_m: Water depth in metres.
            well_depth_m: Well TVD in metres.
            completion_days: Duration of completion activity in days.
            year: Year of completion.
            hpht: HPHT flag.
            subsea: Subsea flag.

        Returns:
            CostEstimate with confidence labelled per data availability.
        """
        self._check_selectors(region, water_depth_m, well_depth_m, year)
        water_band = classify_water_depth_band(water_depth_m)
        well_band = classify_well_depth_band(well_depth_m)

        if self._calibration is not None and self._calibration.is_fitted:
            cost_mm = self._calibration.predict(
                region=region,
                water_depth_m=water_depth_m,
                well_depth_m=well_depth_m,
                activity_type=ActivityType.COMPLETION,
                year=year,
                hpht=hpht,
                subsea=subsea,
            )
            effective_days = max(completion_days, _DEFAULT_COMPLETION_DAYS)
            day_rate = (cost_mm * 1_000_000) / effective_days
            confidence = ConfidenceLevel.HIGH
            source = "calibrated_model"
        else:
            day_rate = self._loader.get_day_rate(
                region=region,
                water_depth_band=water_band,
                activity_type=ActivityType.COMPLETION,
                year=year,
                hpht=hpht,
            )
            cost_mm = (day_rate * completion_days) / 1_000_000
            confidence = ConfidenceLevel.MEDIUM
            source = "proxy_day_rate"

        return CostEstimate(
            activity_type=ActivityType.COMPLETION,
            region=region,
            water_depth_band=water_band,
            well_depth_band=well_band,
            cost_usd_mm=round(cost_mm, 4),
            cost_per_day_usd=round(day_rate, 2),
            duration_days=completion_days,
            confidence=confidence,
            source=source,
            year=year,
        )

    # ------------------------------------------------------------------
    # Public API — intervention
    # ------------------------------------------------------------------

    def estimate_intervention_cost(
        self,
        region: str,
        water_depth_m: float,
        intervention_days: float,
        year: int,
        workover_type: str = "workover_rig",
    ) -> CostEstimate:
        """Estimate intervention / workover cost.

        Args:
            region: Region key.
            water_depth_m: Water depth in metres.
            intervention_days: Duration in days.
            year: Year of intervention.
            workover_type: Workover category (``"workover_rig"``,
                ``"coiled_tubing"``, ``"wireline"``).

        Returns:
            CostEstimate with MEDIUM confidence (no calibration for intervention).
        """
        water_band = classify_water_depth_band(water_depth_m)
        well_band = WellDepthBand.MEDIUM  # not applicable for intervention

        day_rate = self._loader.get_day_rate(
            region=region,
            water_depth_band=water_band,
            activity_type=ActivityType.INTERVENTION,
            year=year,
            workover_type=workover_type,
        )
        cost_mm = (day_rate * intervention_days) / 1_000_000

        return CostEstimate(
            activity_type=ActivityType.INTERVENTION,
            region=region,
            water_depth_band=water_band,
            well_depth_band=well_band,
            cost_usd_mm=round(cost_mm, 4),
            cost_per_day_usd=round(day_rate, 2),
            duration_days=intervention_days,
            confidence=ConfidenceLevel.MEDIUM,
            source="proxy_day_rate",
            year=year,
        )

    # ------------------------------------------------------------------
    # Public API — combined estimate with LFS stub handling
    # ------------------------------------------------------------------

    def estimate_with_confidence(self, well_data: dict) -> CostEstimate:
        """Estimate total well cost from a well data dict.

        Handles LFS stub inputs: if drilling_days is 0 or missing, returns a
        LOW-confidence benchmark estimate using typical durations for the depth.
        Missing or non-finite ``region``, ``water_depth_m``, ``well_depth_m``
        or ``year`` raises ``ValueError``; a region outside the loader's table
        (or, when calibrated, outside the calibrated regions) raises
        ``KeyError`` before either pricing path is chosen. A NaN duration is
        treated as missing.

        Args:
            well_data: Dict with keys: ``region``, ``water_depth_m``,
                ``well_depth_m``, ``drilling_days``, ``completion_days``, ``year``.

        Returns:
            CostEstimate representing combined drilling cost.
        """
        # Region, depths and year select the rate; a missing one is not
        # replaced by "gom", 0 m (the shallow band) or 2022. Only the
        # duration may be absent: that is the labelled LOW-confidence stub.
        missing = [
            key
            for key in ("region", "water_depth_m", "well_depth_m", "year")
            if well_data.get(key) is None
        ]
        if missing:
            raise ValueError(
                f"well_data has no {', '.join(missing)}; "
                "a cost cannot be estimated without them"
            )
        region = str(well_data["region"])
        water_depth_m = _finite("water_depth_m", well_data["water_depth_m"])
        well_depth_m = _finite("well_depth_m", well_data["well_depth_m"])
        year = int(_finite("year", well_data["year"]))
        self._check_selectors(region, water_depth_m, well_depth_m, year)
        # A missing duration (absent, None or NaN) is the LOW-confidence stub
        # in every form; a negative or infinite one is bad input.
        raw_days = well_data.get("drilling_days")
        if raw_days is None or (isinstance(raw_days, float) and math.isnan(raw_days)):
            drilling_days = 0.0
        else:
            drilling_days = _finite("drilling_days", raw_days)
            if drilling_days < 0:
                raise ValueError(f"drilling_days must be >= 0, got {raw_days!r}")

        # LFS stub — no real duration data
        if drilling_days == 0.0:
            water_band = classify_water_depth_band(water_depth_m)
            well_band = classify_well_depth_band(well_depth_m)
            # An unknown region raises KeyError from the loader; no invented
            # generic day rate stands in for a region with no benchmark.
            day_rate = self._loader.get_day_rate(
                region=region,
                water_depth_band=water_band,
                activity_type=ActivityType.DRILLING,
                year=year,
            )
            logger.warning(
                "LFS stub: drilling_days=0 for region=%s depth=%.0fm. "
                "Using benchmark estimate.",
                region,
                water_depth_m,
            )
            # Use 60-day typical duration as low-confidence benchmark
            cost_mm = (day_rate * _DEFAULT_DRILLING_DAYS) / 1_000_000
            return CostEstimate(
                activity_type=ActivityType.DRILLING,
                region=region,
                water_depth_band=water_band,
                well_depth_band=well_band,
                cost_usd_mm=round(cost_mm, 4),
                cost_per_day_usd=round(day_rate, 2),
                duration_days=0.0,
                confidence=ConfidenceLevel.LOW,
                source="benchmark_stub",
                year=year,
                notes="LFS stub: no duration data available",
            )

        return self.estimate_drilling_cost(
            region=region,
            water_depth_m=water_depth_m,
            well_depth_m=well_depth_m,
            drilling_days=drilling_days,
            year=year,
        )
