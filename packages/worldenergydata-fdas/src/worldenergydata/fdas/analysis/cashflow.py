"""
FDAS Monthly Cashflow Modeling Engine

Generates monthly cashflow projections including CAPEX, OPEX, revenue,
and royalties for field development economic analysis.

Author: WorldEnergyData Team
Date: 2025-10-03
Source: Ported from FDAS generate_financial_summary.py
"""

import math
from calendar import monthrange
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from numbers import Real
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from worldenergydata.common.exceptions import ProcessingError
from worldenergydata.common.logging import get_logger

from ..core.config import AssumptionsManager
from ..core.financial import calculate_npv
from ..fiscal.terms import FiscalTerms
from .fx_basis import _require_mapping
from .gas_revenue import monthly_gas_revenue

logger = get_logger(__name__)


class CashflowError(ProcessingError):
    """Raised when cashflow calculation fails.

    Extends the common ProcessingError for cashflow-specific failures.
    """

    default_code = "FDAS_CASHFLOW_ERROR"

    def __init__(self, message: str, operation: str = "cashflow_calculation", **kwargs):
        super().__init__(message, operation=operation, **kwargs)


@dataclass
class MonthlyCashflowModel:
    """
    Monthly cashflow projection for a field development.

    Attributes:
        year_month: Year-month period
        oil_production_bbl: Oil production volume
        oil_revenue_usd: Gross oil revenue
        royalty_usd: Royalty payments
        variable_opex_usd: Variable operating costs
        fixed_opex_usd: Fixed operating costs
        drilling_capex_usd: Drilling & completion CAPEX
        facilities_capex_usd: Facilities CAPEX
        host_capex_usd: Host platform CAPEX
        net_cashflow_usd: Net cashflow (revenue - costs)
    """

    year_month: str
    oil_production_bbl: float = 0.0
    oil_revenue_usd: float = 0.0
    royalty_usd: float = 0.0
    variable_opex_usd: float = 0.0
    fixed_opex_usd: float = 0.0
    drilling_capex_usd: float = 0.0
    facilities_capex_usd: float = 0.0
    host_capex_usd: float = 0.0
    net_cashflow_usd: float = 0.0

    @property
    def total_revenue_usd(self) -> float:
        """Gross revenue in USD; the legacy model carries oil only."""
        return self.oil_revenue_usd

    def calculate_net_cashflow(self) -> float:
        """
        Calculate net cashflow.

        Returns:
            Net cashflow in USD
        """
        revenue = self.total_revenue_usd
        costs = (
            self.royalty_usd
            + self.variable_opex_usd
            + self.fixed_opex_usd
            + self.drilling_capex_usd
            + self.facilities_capex_usd
            + self.host_capex_usd
        )

        self.net_cashflow_usd = revenue - costs
        return self.net_cashflow_usd


@dataclass
class GasMonthlyCashflowModel(MonthlyCashflowModel):
    """Gas-enabled projection; legacy serialized rows stay unchanged.

    Gas volume is Mcf and gas revenue is USD, priced by a USD/Mcf deck.
    """

    gas_production_mcf: float = 0.0
    gas_revenue_usd: float = 0.0

    @property
    def total_revenue_usd(self) -> float:
        """Combined oil and gas gross revenue in USD."""
        return self.oil_revenue_usd + self.gas_revenue_usd


PRODUCTION_RATE_BASIS = "calendar-day average per month"


class SlidingScaleRoyalties(dict):
    """Monthly royalty values with the production-rate averaging basis."""

    production_rate_basis = PRODUCTION_RATE_BASIS


@dataclass
class SlidingScaleMonthlyCashflowModel(MonthlyCashflowModel):
    """Monthly oil projection with the rate used to select the royalty band."""

    production_rate_bpd: float = 0.0
    production_rate_basis: str = PRODUCTION_RATE_BASIS


@dataclass
class SlidingScaleGasMonthlyCashflowModel(GasMonthlyCashflowModel):
    """Gas-enabled projection retaining the oil-rate royalty basis."""

    production_rate_bpd: float = 0.0
    production_rate_basis: str = PRODUCTION_RATE_BASIS


class CashflowEngine:
    """
    Generates monthly cashflow projections for field developments.

    Integrates production forecasts, cost assumptions, and price decks
    to create detailed financial models.
    """

    def __init__(
        self,
        assumptions_mgr: AssumptionsManager,
        dev_system: str = "subsea15",
        fiscal_terms: Optional[FiscalTerms] = None,
    ):
        """
        Initialize cashflow engine.

        Args:
            assumptions_mgr: Assumptions manager with cost parameters
            dev_system: Development system (dry, subsea15, subsea20)
            fiscal_terms: Optional country fiscal deck selecting royalty,
                oil price marker and NPV discount rate. Income tax remains
                declarative; all cashflows are pre-tax. ``None`` uses the
                selected assumptions version (implicit default: ``legacy-v1``).
        """
        self.assumptions = assumptions_mgr
        self.dev_system = dev_system
        self.fiscal_terms = fiscal_terms
        self.cost_notes: List[str] = []

    def calculate_host_capex_timing(
        self,
        total_capex_mm: float,
        first_oil_date: datetime,
        months_before_first_oil: int = 24,
    ) -> Dict[str, float]:
        """
        Allocate host platform CAPEX over time.

        Args:
            total_capex_mm: Total host CAPEX in million USD
            first_oil_date: Target first oil date
            months_before_first_oil: Months to spread CAPEX before first oil

        Returns:
            Dictionary mapping year-month to CAPEX amount

        Examples:
            >>> engine = CashflowEngine(assumptions_mgr)
            >>> capex = engine.calculate_host_capex_timing(
            ...     300.0,
            ...     datetime(2025, 1, 1),
            ...     24
            ... )
        """
        if total_capex_mm == 0:
            return {}

        # Distribute evenly over months
        monthly_capex = total_capex_mm / months_before_first_oil

        timing = {}
        current = first_oil_date
        for i in range(months_before_first_oil):
            # Go backwards from first oil
            month = current.replace(day=1)
            month_key = month.strftime("%Y-%m")
            timing[month_key] = monthly_capex

            # Move back one month
            if month.month == 1:
                current = month.replace(year=month.year - 1, month=12)
            else:
                current = month.replace(month=month.month - 1)

        return timing

    def calculate_drilling_capex(
        self, drilling_days_monthly: Dict[str, float], rig_rate_mm_per_day: float
    ) -> Dict[str, float]:
        """
        Calculate drilling CAPEX from drilling days.

        Args:
            drilling_days_monthly: Dict mapping year-month to drilling days
            rig_rate_mm_per_day: Rig rate in million USD per day

        Returns:
            Dictionary mapping year-month to drilling CAPEX in million USD

        Examples:
            >>> engine = CashflowEngine(assumptions_mgr)
            >>> capex = engine.calculate_drilling_capex(
            ...     {'2024-01': 30, '2024-02': 28},
            ...     0.8
            ... )
        """
        capex = {}
        for month, days in drilling_days_monthly.items():
            capex[month] = days * rig_rate_mm_per_day

        return capex

    def calculate_facilities_capex(
        self, completion_dates_monthly: Dict[str, int], surf_per_well_mm: float
    ) -> Dict[str, float]:
        """
        Calculate subsea facilities CAPEX.

        Args:
            completion_dates_monthly: Dict mapping year-month to well count
            surf_per_well_mm: SURF cost per well in million USD

        Returns:
            Dictionary mapping year-month to facilities CAPEX

        Examples:
            >>> engine = CashflowEngine(assumptions_mgr)
            >>> capex = engine.calculate_facilities_capex(
            ...     {'2024-06': 2, '2024-12': 1},
            ...     8.0
            ... )
        """
        capex = {}
        for month, well_count in completion_dates_monthly.items():
            capex[month] = well_count * surf_per_well_mm

        return capex

    def calculate_revenue(
        self,
        oil_production_monthly: Dict[str, float],
        wti_price_monthly: Dict[str, float],
        oil_differential: float = 0.0,
        *,
        oil_prices_by_marker: Optional[Dict[str, Dict[str, float]]] = None,
    ) -> Dict[str, float]:
        """
        Calculate oil revenue in USD from the selected oil benchmark.

        Args:
            oil_production_monthly: Dict mapping year-month to BBL
            wti_price_monthly: Dict mapping year-month to $/BBL
            oil_differential: Differential from the selected marker (USD/BBL)
            oil_prices_by_marker: Optional marker-keyed monthly USD/BBL series.
                Fiscal decks select their price_marker. A Brent deck requires
                an explicit Brent series; the legacy positional series is WTI.

        Returns:
            Dictionary mapping year-month to revenue

        Examples:
            >>> engine = CashflowEngine(assumptions_mgr)
            >>> revenue = engine.calculate_revenue(
            ...     {'2024-01': 100000},
            ...     {'2024-01': 75.0},
            ...     -2.0
            ... )
        """
        if self.fiscal_terms is not None or oil_prices_by_marker is not None:
            return self._fiscal_oil_revenue(
                oil_production_monthly,
                wti_price_monthly,
                oil_differential,
                oil_prices_by_marker,
            )
        revenue = {}
        for month, production in oil_production_monthly.items():
            wti_price = wti_price_monthly.get(month, 75.0)
            realized_price = wti_price + oil_differential
            revenue[month] = production * realized_price

        return revenue

    @staticmethod
    def _finite_number(value: float, label: str) -> float:
        if (
            isinstance(value, bool)
            or not isinstance(value, Real)
            or not math.isfinite(value)
        ):
            raise CashflowError(f"Invalid {label}: expected a finite number")
        return float(value)

    def _fiscal_oil_revenue(
        self,
        production: Dict[str, float],
        wti_prices: Dict[str, float],
        differential: float,
        by_marker: Optional[Dict[str, Dict[str, float]]],
    ) -> Dict[str, float]:
        self._require_usd()
        marker = self.fiscal_terms.price_marker if self.fiscal_terms else "wti"
        if marker not in ("wti", "brent"):
            raise CashflowError(f"Unsupported oil price_marker {marker!r}")
        if by_marker is not None:
            if marker not in by_marker:
                raise CashflowError(f"Missing oil price series for marker {marker}")
            prices = by_marker[marker]
        elif marker == "wti":
            prices = wti_prices
        else:
            raise CashflowError(f"Missing oil price series for marker {marker}")
        if not isinstance(prices, Mapping):
            raise CashflowError(
                f"Invalid {marker} oil price series: expected a mapping"
            )
        differential = self._finite_number(differential, "oil differential")
        revenue = {}
        for month, volume in production.items():
            volume = self._finite_number(volume, f"oil volume for {month}")
            if volume < 0:
                raise CashflowError(f"Invalid oil volume for {month}: negative volume")
            if month not in prices:
                raise CashflowError(
                    f"Missing {marker} oil price in USD/BBL for {month}"
                )
            price = self._finite_number(
                prices[month], f"{marker} oil price for {month}"
            )
            # Revenue = quantity * price: OpenStax, Principles of Economics
            # 3e (2022), section 8.2. Differential is a caller-supplied input.
            revenue[month] = self._finite_number(
                volume * (price + differential), f"oil revenue for {month}"
            )
        return revenue

    def _select_gas_prices(
        self,
        gas_prices: Optional[Dict[str, float]],
        by_marker: Optional[Dict[str, Dict[str, float]]],
    ) -> Optional[Dict[str, float]]:
        """Select one monthly USD/Mcf mapping, or None for unpriced gas.

        A deck naming a gas marker requires that key in ``by_marker``.
        Otherwise ``gas_prices`` is optional and ``by_marker`` must be absent.
        ``monthly_gas_revenue`` validates prices for each production month.
        """
        marker = self.fiscal_terms.gas_price_marker if self.fiscal_terms else None
        if gas_prices is not None and by_marker is not None:
            raise CashflowError(
                "Give either gas_prices or gas_prices_by_marker, not both"
            )
        if marker is None:
            if by_marker is not None:
                raise CashflowError(
                    "gas_prices_by_marker needs a fiscal deck with a gas_price_marker"
                )
            if gas_prices is None:
                return None
            label = "gas_prices"
        else:
            if not isinstance(by_marker, Mapping) or marker not in by_marker:
                raise CashflowError(
                    f"Missing gas price series for marker {marker} in gas_prices_by_marker"
                )
            self._require_usd()
            gas_prices = by_marker[marker]
            label = f"{marker} gas price series"
        try:
            _require_mapping(gas_prices, label)
        except ValueError as exc:
            raise CashflowError(str(exc)) from exc
        return gas_prices

    def _require_usd(self) -> None:
        if self.fiscal_terms is not None and self.fiscal_terms.currency != "USD":
            raise CashflowError(
                "Fiscal currency must be USD; no FX conversion is supplied"
            )

    def calculate_npv(
        self,
        cashflows: List[MonthlyCashflowModel],
        discount_rate_annual: Optional[float] = None,
    ) -> float:
        """Pre-tax USD NPV at the earliest supplied month (time zero).

        Explicit rate > fiscal-deck rate > deckless assumptions. A fiscal deck
        without a rate requires an explicit input. Months are sorted and gaps
        filled with zero cashflow; leading zero months are retained. Discounting
        delegates to core.financial.calculate_npv with its effective monthly
        compounding convention. No income tax or currency conversion is applied.
        """
        self._require_usd()
        if discount_rate_annual is None:
            discount_rate_annual = (
                self.fiscal_terms.discount_rate
                if self.fiscal_terms is not None
                else self.assumptions.get(self.dev_system, "DISCOUNT_RATE_ANNUAL", None)
            )
        rate = self._finite_number(discount_rate_annual, "annual discount rate")
        # Domain follows core.financial.calculate_npv; r=-1 has no finite PV.
        if not -1 < rate <= 1:
            raise CashflowError(
                "Annual discount rate must be greater than -1 and at most 1"
            )
        if not cashflows:
            raise CashflowError("Cashflow rows cannot be empty")
        values = {}
        for row in cashflows:
            try:
                date = datetime.strptime(row.year_month, "%Y-%m")
                if date.strftime("%Y-%m") != row.year_month:
                    raise ValueError("Noncanonical month")
            except (ValueError, TypeError) as exc:
                raise CashflowError("Cashflow year_month must be YYYY-MM") from exc
            if row.year_month in values:
                raise CashflowError(f"Duplicate cashflow month {row.year_month}")
            values[row.year_month] = self._finite_number(
                row.net_cashflow_usd, f"net cashflow for {row.year_month}"
            )
        months = pd.period_range(min(values), max(values), freq="M")
        array = np.array([values.get(str(month), 0.0) for month in months])
        # PV = sum(CF_t/(1+r)^t): OpenStax, Principles of Finance (2022),
        # section 16.2, equation 16.2; monthly conversion is delegated above.
        result = calculate_npv(array, rate, period="monthly")
        return self._finite_number(result, "net present value")

    def _uses_sliding_scale(self) -> bool:
        return (
            self.fiscal_terms is not None
            and self.fiscal_terms.royalty.model == "sliding_scale"
        )

    def _monthly_production_rates(self, volumes: Dict[str, float]) -> Dict[str, float]:
        """Divide each monthly barrel volume by that month's calendar days."""
        rates = {}
        for month, volume in volumes.items():
            if (
                not isinstance(volume, (int, float))
                or isinstance(volume, bool)
                or not math.isfinite(volume)
                or volume < 0
            ):
                raise ValueError(
                    f"production volume missing or invalid for month {month}"
                )
            period = datetime.strptime(month, "%Y-%m")
            rates[month] = volume / monthrange(period.year, period.month)[1]
        return rates

    def calculate_royalty(
        self,
        revenue_monthly: Dict[str, float],
        royalty_rate: Optional[float] = None,
        *,
        production_rate_bpd_monthly: Optional[Dict[str, float]] = None,
    ) -> Dict[str, float]:
        """
        Calculate royalty payments.

        A sliding-scale deck requires monthly production rates and selects its
        band for each month; an explicit flat-rate argument cannot bypass it.
        For flat, none and deckless paths, precedence is highest first:
            1. explicit ``royalty_rate`` argument;
            2. ``self.fiscal_terms`` deck, if set — ``flat`` model resolves the
               per-dev-system rate, ``none`` resolves to 0.0;
            3. the selected ``AssumptionsManager`` version's ROYALTY_RATE
               (deckless; implicit default ``legacy-v1`` retains rounded rates).

        Args:
            revenue_monthly: Dict mapping year-month to revenue
            royalty_rate: Royalty rate override for flat, none or deckless paths.
            production_rate_bpd_monthly: Calendar-day average per month in bpd.
                Required for every revenue month under sliding_scale.

        Returns:
            Dictionary mapping year-month to royalty. Sliding-scale results
            carry production_rate_basis; legacy results retain their dict shape.

        Examples:
            >>> engine = CashflowEngine(assumptions_mgr)
            >>> royalty = engine.calculate_royalty(
            ...     {'2024-01': 7500000},
            ...     0.188
            ... )
        """
        if self._uses_sliding_scale():
            royalty = SlidingScaleRoyalties()
            for month, revenue in revenue_monthly.items():
                if (
                    production_rate_bpd_monthly is None
                    or month not in production_rate_bpd_monthly
                ):
                    raise ValueError(f"production rate missing for month {month}")
                rate = self.fiscal_terms.royalty.rate_for(
                    self.dev_system,
                    production_rate_bpd=production_rate_bpd_monthly[month],
                )
                royalty[month] = revenue * rate
            return royalty

        if royalty_rate is None:
            if self.fiscal_terms is not None:
                royalty_rate = self.fiscal_terms.royalty.rate_for(self.dev_system)
            else:
                royalty_rate = self.assumptions.get(
                    self.dev_system, "ROYALTY_RATE", 0.188
                )

        royalty = {}
        for month, revenue in revenue_monthly.items():
            royalty[month] = revenue * royalty_rate

        return royalty

    def calculate_variable_opex(
        self,
        oil_production_monthly: Dict[str, float],
        opex_per_bbl: Optional[float] = None,
    ) -> Dict[str, float]:
        """
        Calculate variable operating expenses.

        Args:
            oil_production_monthly: Dict mapping year-month to BBL
            opex_per_bbl: OPEX in $/BBL (uses assumption if None)

        Returns:
            Dictionary mapping year-month to variable OPEX

        Examples:
            >>> engine = CashflowEngine(assumptions_mgr)
            >>> opex = engine.calculate_variable_opex({'2024-01': 100000}, 12.0)
        """
        if opex_per_bbl is None:
            opex_per_bbl = self.assumptions.get(self.dev_system, "VARIABLE_OPEX_$/BBL")

        opex = {}
        for month, production in oil_production_monthly.items():
            opex[month] = production * opex_per_bbl

        return opex

    def calculate_fixed_opex(
        self,
        first_production_month: str,
        last_production_month: str,
        annual_fixed_opex_mm: Optional[float] = None,
    ) -> Dict[str, float]:
        """
        Calculate fixed operating expenses.

        Args:
            first_production_month: First month of production
            last_production_month: Last month of production
            annual_fixed_opex_mm: Annual fixed OPEX in million USD

        Returns:
            Dictionary mapping year-month to fixed OPEX

        Examples:
            >>> engine = CashflowEngine(assumptions_mgr)
            >>> opex = engine.calculate_fixed_opex('2024-01', '2026-12', 25.0)
        """
        if annual_fixed_opex_mm is None:
            annual_fixed_opex_mm = self.assumptions.get(
                self.dev_system, "FIXED_OPEX_MM_PER_YEAR"
            )

        monthly_fixed = annual_fixed_opex_mm / 12.0

        # Generate month range
        start = pd.to_datetime(first_production_month)
        end = pd.to_datetime(last_production_month)
        months = pd.period_range(start, end, freq="M")

        opex = {}
        for month in months:
            opex[str(month)] = monthly_fixed

        return opex

    def generate_monthly_cashflow(
        self,
        production_monthly: pd.DataFrame,
        drilling_timeline: Dict[str, any],
        wti_prices: Dict[str, float],
        first_oil_date: datetime,
        gas_prices: Optional[Dict[str, float]] = None,
        *,
        oil_prices_by_marker: Optional[Dict[str, Dict[str, float]]] = None,
        gas_prices_by_marker: Optional[Dict[str, Dict[str, float]]] = None,
    ) -> List[MonthlyCashflowModel]:
        """
        Generate complete monthly cashflow projection.

        Args:
            production_monthly: One row per YEAR_MONTH (YYYY-MM) with
                MONTHLY_OIL_BBL. Pricing gas also requires MONTHLY_GAS_MCF.
                Gas volumes and prices must be finite, nonnegative real
                quantities, including NumPy integers or numeric text.
            drilling_timeline: Drilling/completion timeline dict
            wti_prices: WTI price deck
            first_oil_date: First oil date
            gas_prices: Optional YYYY-MM to realized USD/Mcf mapping when
                there is no gas marker. Supply a price for each production
                month or omit the mapping for oil-only output.
            oil_prices_by_marker: Explicit marker-keyed monthly USD/BBL series,
                passed to calculate_revenue. Required for a Brent fiscal deck.
            gas_prices_by_marker: Marker-keyed monthly realized USD/Mcf series
                (#824). Required when the fiscal deck names a gas marker.
                Supply that marker's series and omit ``gas_prices``. No FX,
                heating value or marker basis conversion is applied.

        Returns:
            List of MonthlyCashflowModel objects

        Examples:
            >>> engine = CashflowEngine(assumptions_mgr, 'subsea15')
            >>> cashflow = engine.generate_monthly_cashflow(
            ...     production_df,
            ...     timeline,
            ...     wti_prices,
            ...     datetime(2025, 1, 1)
            ... )
        """
        # Extract parameters from assumptions
        host_capex_mm = self.assumptions.get(self.dev_system, "HOST_CAPEX_MM")
        surf_per_well_mm = self.assumptions.get(self.dev_system, "SURF_PER_WELL_MM")
        annual_fixed_opex_mm = self.assumptions.get(
            self.dev_system, "FIXED_OPEX_MM_PER_YEAR"
        )
        rig_rate_mm = self.assumptions.get(self.dev_system, "MODU_LOADED_DAYRATE_MM")

        # Calculate CAPEX timing
        host_capex_monthly = self.calculate_host_capex_timing(
            host_capex_mm, first_oil_date
        )

        # Honesty guard (#715 review B1): a missing/empty drilling timeline
        # silently yields ZERO drilling CAPEX — the largest capital line — which
        # would understate NPV without any error. A non-US country with no
        # per-well spud source (STANDARD_COLUMNS can't carry it) hits exactly
        # this. Make it loud rather than silent.
        drilling_monthly = drilling_timeline.get("drilling_monthly", {})
        if not drilling_monthly:
            logger.warning(
                "No drilling timeline for dev_system=%r — drilling CAPEX is 0; "
                "NPV understates capital. Supply a wells/spud source (see #715 "
                "wells/drilling follow-on).",
                self.dev_system,
            )
        drilling_capex_mm = self.calculate_drilling_capex(drilling_monthly, rig_rate_mm)

        # The month-keyed dict below keeps only the last row of a repeated
        # month, so the earlier rows' oil would leave revenue without a message.
        production_months = production_monthly["YEAR_MONTH"].astype(str)
        repeated = production_months.duplicated(keep=False)
        if repeated.any():
            raise CashflowError(
                f"Duplicate production months in cashflow: {int(repeated.sum())} "
                f"rows share {production_monthly.loc[repeated, 'YEAR_MONTH'].nunique()}"
                " month(s); aggregate them to one row per month first"
            )

        # Convert production to dict (ensure string keys)
        prod_dict = {
            str(k): v
            for k, v in production_monthly.set_index("YEAR_MONTH")["MONTHLY_OIL_BBL"]
            .to_dict()
            .items()
        }

        production_rates = (
            self._monthly_production_rates(prod_dict)
            if self._uses_sliding_scale()
            else None
        )

        gas_prices = self._select_gas_prices(gas_prices, gas_prices_by_marker)

        # Calculate revenue and costs. Validate gas only when explicitly priced.
        gas_volumes: Dict[str, float] = {}
        gas_revenues: Dict[str, float] = {}
        oil_revenues = self.calculate_revenue(
            prod_dict, wti_prices, oil_prices_by_marker=oil_prices_by_marker
        )
        revenue_monthly = oil_revenues
        if gas_prices is not None:
            try:
                gas_volumes, gas_revenues = monthly_gas_revenue(
                    production_monthly, gas_prices
                )
            except ValueError as exc:
                raise CashflowError(str(exc)) from exc
            revenue_monthly = {
                month: oil_revenues[month] + gas_revenues[month] for month in prod_dict
            }
        royalty_monthly = self.calculate_royalty(
            revenue_monthly, production_rate_bpd_monthly=production_rates
        )
        variable_opex_monthly = self.calculate_variable_opex(prod_dict)

        # PRO-106: fixed OPEX and facilities CAPEX were written as 0.0 although
        # both inputs were read. Fixed OPEX now runs from the first to the last
        # producing month. Facilities CAPEX needs a well count per month
        # (``completions_monthly`` in the timeline); without one it is not
        # computed and the omission is recorded in ``self.cost_notes``.
        self.cost_notes = []
        if self.fiscal_terms is None and oil_prices_by_marker is None:
            unpriced = sorted(m for m in prod_dict if m not in wti_prices)
            if unpriced:
                note = (
                    f"{len(unpriced)} production month(s) have no WTI price and "
                    "are priced at the default 75.0 USD/BBL, first "
                    f"{unpriced[0]}"
                )
                self.cost_notes.append(note)
                logger.warning(note)
        producing_mask = production_monthly["MONTHLY_OIL_BBL"].fillna(0) > 0
        if gas_prices is not None:
            # Use the same validated volumes for production timing and revenue.
            producing_mask |= production_months.map(gas_volumes) > 0
        elif "MONTHLY_GAS_MCF" in production_monthly:
            producing_mask |= production_monthly["MONTHLY_GAS_MCF"].fillna(0) > 0
        producing = sorted(production_months[producing_mask])
        fixed_opex_monthly: Dict[str, float] = {}
        if producing:
            fixed_opex_monthly = self.calculate_fixed_opex(
                producing[0], producing[-1], annual_fixed_opex_mm
            )
        completions_monthly = drilling_timeline.get("completions_monthly")
        facilities_capex_mm: Dict[str, float] = {}
        if completions_monthly:
            facilities_capex_mm = self.calculate_facilities_capex(
                {str(k): v for k, v in completions_monthly.items()},
                surf_per_well_mm,
            )
        elif surf_per_well_mm:
            note = (
                f"facilities CAPEX not included: SURF_PER_WELL_MM="
                f"{surf_per_well_mm} for dev_system={self.dev_system!r} needs "
                "completions_monthly (wells per month) in the drilling timeline; "
                "NPV overstates value by the omitted SURF cost"
            )
            self.cost_notes.append(note)
            logger.warning(note)

        # Get date range (all keys as strings)
        months = sorted(
            set(
                list(prod_dict.keys())
                + list(host_capex_monthly.keys())
                + list(drilling_capex_mm.keys())
                + list(facilities_capex_mm.keys())
                + list(fixed_opex_monthly.keys())
            )
        )

        # Build cashflow models
        cashflows = []
        for month in months:
            cf = MonthlyCashflowModel(
                year_month=month,
                oil_production_bbl=prod_dict.get(month, 0.0),
                oil_revenue_usd=oil_revenues.get(month, 0.0),
                royalty_usd=royalty_monthly.get(month, 0.0),
                variable_opex_usd=variable_opex_monthly.get(month, 0.0),
                fixed_opex_usd=fixed_opex_monthly.get(month, 0.0) * 1_000_000,
                drilling_capex_usd=drilling_capex_mm.get(month, 0.0) * 1_000_000,
                facilities_capex_usd=facilities_capex_mm.get(month, 0.0) * 1_000_000,
                # The timing table is in million USD, like the drilling line
                # above; it was added unconverted (PRO-97: 300 instead of 3.0e8).
                host_capex_usd=host_capex_monthly.get(month, 0.0) * 1_000_000,
            )
            if gas_prices is not None:
                cf = GasMonthlyCashflowModel(
                    **vars(cf),
                    gas_production_mcf=gas_volumes.get(month, 0.0),
                    gas_revenue_usd=gas_revenues.get(month, 0.0),
                )
            if production_rates is not None and month in production_rates:
                model = (
                    SlidingScaleGasMonthlyCashflowModel
                    if gas_prices is not None
                    else SlidingScaleMonthlyCashflowModel
                )
                cf = model(**vars(cf), production_rate_bpd=production_rates[month])
            cf.calculate_net_cashflow()
            cashflows.append(cf)

        return cashflows


def generate_monthly_cashflow(
    production_df: pd.DataFrame,
    assumptions_mgr: AssumptionsManager,
    dev_system: str = "subsea15",
    **kwargs,
) -> pd.DataFrame:
    """
    Convenience function to generate monthly cashflow.

    Args:
        production_df: Monthly production data
        assumptions_mgr: Assumptions manager
        dev_system: Development system
        **kwargs: Additional parameters

    Returns:
        DataFrame with monthly cashflow

    Examples:
        >>> cashflow_df = generate_monthly_cashflow(
        ...     production_df,
        ...     assumptions_mgr,
        ...     'subsea15'
        ... )
    """
    engine = CashflowEngine(
        assumptions_mgr, dev_system, fiscal_terms=kwargs.get("fiscal_terms")
    )

    # Extract required parameters from kwargs
    drilling_timeline = kwargs.get("drilling_timeline", {})
    wti_prices = kwargs.get("wti_prices", {})
    first_oil_date = kwargs.get("first_oil_date", datetime.now())

    cashflows = engine.generate_monthly_cashflow(
        production_df,
        drilling_timeline,
        wti_prices,
        first_oil_date,
        gas_prices=kwargs.get("gas_prices"),
        oil_prices_by_marker=kwargs.get("oil_prices_by_marker"),
        gas_prices_by_marker=kwargs.get("gas_prices_by_marker"),
    )

    # Convert to DataFrame; omitted cost lines travel beside the rows.
    frame = pd.DataFrame([vars(cf) for cf in cashflows])
    frame.attrs["cost_notes"] = list(engine.cost_notes)
    return frame
