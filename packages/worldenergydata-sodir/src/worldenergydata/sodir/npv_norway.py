"""
Norwegian NPV calculation module.

This module implements Net Present Value calculations specifically for
Norwegian petroleum fiscal regime, including petroleum tax, uplift, and
depreciation rules.
"""

import logging
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

import pandas as pd

from worldenergydata.common.finance import (
    PAYBACK_NOT_APPLICABLE,
    internal_rate_of_return,
    payback_point,
)
from worldenergydata.common.units import MCF_PER_BOE_REPORTING

from .cross_regional import CrossRegionalAnalyzer

logger = logging.getLogger(__name__)


class TaxRegime(Enum):
    """Norwegian tax regimes"""

    PETROLEUM_TAX = "petroleum_tax"  # Standard petroleum tax system
    SPECIAL_TAX = "special_tax"  # Special petroleum tax
    TEMPORARY_TAX = "temporary_tax"  # Temporary tax changes


@dataclass
class NorwegianFinancialParameters:
    """Financial parameters for Norwegian NPV calculations"""

    # Discount rate
    discount_rate: float = 0.08

    # Tax rates (Norwegian petroleum tax system)
    petroleum_tax_rate: float = (
        0.78  # Total petroleum tax rate (special tax + corporate tax)
    )
    corporate_tax_rate: float = 0.22  # Standard corporate tax
    special_tax_rate: float = 0.56  # Additional special petroleum tax

    # Uplift parameters (investment incentive)
    uplift_rate: float = 0.056  # Annual uplift rate (5.6%)
    uplift_years: int = 4  # Number of years for uplift

    # Depreciation
    depreciation_years: int = 6  # Linear depreciation over 6 years
    depreciation_method: str = "linear"

    # Working interest and revenue interest
    working_interest: float = 1.0  # Ownership share
    net_revenue_interest: float = (
        1.0  # Revenue share after royalties (Norway has no royalties)
    )

    # Price assumptions
    oil_price_usd: float = 80.0  # USD per barrel
    gas_price_nok_per_sm3: float = 2.5  # NOK per standard cubic meter
    nok_usd_rate: float = 10.0  # Exchange rate NOK/USD

    # Operating costs
    opex_per_boe: float = 15.0  # USD per BOE
    abandonment_cost_pct: float = 0.10  # % of CAPEX for abandonment

    # Capital costs
    capex_schedule: List[float] = field(default_factory=list)  # Million USD by year

    # Inflation
    inflation_rate: float = 0.02

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            "discount_rate": self.discount_rate,
            "petroleum_tax_rate": self.petroleum_tax_rate,
            "corporate_tax_rate": self.corporate_tax_rate,
            "special_tax_rate": self.special_tax_rate,
            "uplift_rate": self.uplift_rate,
            "uplift_years": self.uplift_years,
            "depreciation_years": self.depreciation_years,
            "working_interest": self.working_interest,
            "oil_price_usd": self.oil_price_usd,
            "gas_price_nok_per_sm3": self.gas_price_nok_per_sm3,
            "nok_usd_rate": self.nok_usd_rate,
            "opex_per_boe": self.opex_per_boe,
            "capex_schedule": self.capex_schedule,
        }


@dataclass
class CashFlowResult:
    """Results from cash flow analysis"""

    npv: float  # Net Present Value
    irr: Optional[float]  # Internal Rate of Return
    payback_period: Optional[float]  # Years to payback
    cash_flows: pd.DataFrame  # Detailed cash flows by year
    tax_payments: pd.DataFrame  # Tax payment schedule
    metrics: Dict[str, float]  # Additional metrics
    # reached, not_reached (payback_period is inf) or not_applicable (None:
    # no investment to recover); the note states it in words (PRO-160).
    payback_status: Optional[str] = None
    payback_note: Optional[str] = None

    def summary(self) -> Dict[str, Any]:
        """Get summary of results"""
        return {
            "npv_mmusd": self.npv / 1e6,  # npv is in USD
            # An IRR of exactly 0 exists; only a missing IRR is None.
            "irr_pct": self.irr * 100 if self.irr is not None else None,
            "payback_years": self.payback_period,
            "payback_status": self.payback_status,
            "payback_note": self.payback_note,
            "total_revenue": self.cash_flows["revenue"].sum(),
            "total_opex": self.cash_flows["opex"].sum(),
            "total_capex": self.cash_flows["capex"].sum(),
            "total_tax": self.tax_payments["total_tax"].sum(),
            "profit_to_investment_ratio": self.metrics.get("pi_ratio"),
        }


class NorwayNPVCalculator:
    """NPV calculator for Norwegian petroleum projects"""

    def __init__(self, params: NorwegianFinancialParameters):
        """
        Initialize NPV calculator.

        Args:
            params: Financial parameters for calculations
        """
        self.params = params
        self.tax_regime = TaxRegime.PETROLEUM_TAX

    def calculate_npv(
        self,
        production_profile: pd.DataFrame,
        capex_schedule: Optional[List[float]] = None,
        opex_override: Optional[pd.DataFrame] = None,
    ) -> CashFlowResult:
        """
        Calculate NPV for a Norwegian petroleum project.

        Args:
            production_profile: DataFrame with oil and gas production by year
            capex_schedule: Capital expenditure schedule (optional, uses params if not provided)
            opex_override: Optional DataFrame with custom OPEX by year

        Returns:
            CashFlowResult with NPV and detailed cash flows
        """
        # Use provided capex or from parameters
        if capex_schedule is None:
            capex_schedule = self.params.capex_schedule

        # Calculate revenues
        revenue_df = self.calculate_revenue(production_profile)

        # Calculate operating costs
        if opex_override is not None:
            opex_df = opex_override
        else:
            opex_df = self.calculate_opex(production_profile)

        # Build capex dataframe
        capex_df = self._build_capex_dataframe(capex_schedule, len(production_profile))

        # Calculate depreciation
        depreciation_df = self.calculate_depreciation(capex_df)

        # Calculate uplift
        uplift_df = self.calculate_uplift_schedule(capex_df)

        # Calculate taxable income
        taxable_income = (
            revenue_df["total_revenue"]
            - opex_df["total_opex"]
            - depreciation_df["depreciation"]
        )

        # Apply uplift deduction
        taxable_income_after_uplift = taxable_income - uplift_df["uplift"]

        # Calculate taxes
        tax_df = self.calculate_tax_schedule(taxable_income_after_uplift)

        # Calculate free cash flow
        fcf = (
            revenue_df["total_revenue"]
            - opex_df["total_opex"]
            - capex_df["capex"]
            - tax_df["total_tax"]
        )

        # Apply working interest
        fcf = fcf * self.params.working_interest

        # Build complete cash flow dataframe
        cash_flows = pd.DataFrame(
            {
                "year": production_profile.get("year", range(len(production_profile))),
                "revenue": revenue_df["total_revenue"],
                "opex": opex_df["total_opex"],
                "capex": capex_df["capex"],
                "depreciation": depreciation_df["depreciation"],
                "uplift": uplift_df["uplift"],
                "taxable_income": taxable_income_after_uplift,
                "taxes": tax_df["total_tax"],
                "free_cash_flow": fcf,
            }
        )

        # Calculate NPV
        npv = self._calculate_npv_from_cashflows(fcf, self.params.discount_rate)

        # Calculate IRR
        try:
            # For IRR calculation, we need to include initial investment as negative cash flow
            # If capex is spread over multiple years, it's already in the fcf
            # But if we need an initial outlay, we should prepend it
            irr_cashflows = fcf.values

            # Check if we have negative cash flows (investments) and positive ones (returns)
            has_negative = any(cf < 0 for cf in irr_cashflows)
            has_positive = any(cf > 0 for cf in irr_cashflows)

            if has_negative and has_positive and len(irr_cashflows) > 1:
                irr = internal_rate_of_return(irr_cashflows)
            else:
                irr = None
        except Exception:
            irr = None

        # Calculate payback period
        payback, payback_status, payback_note = self._payback(fcf)

        # Calculate additional metrics
        metrics = {
            "pi_ratio": self._calculate_profitability_index(
                fcf, capex_df["capex"].sum()
            ),
            "breakeven_oil_price": self._calculate_breakeven_price(
                production_profile, cash_flows
            ),
            "government_take": (
                tax_df["total_tax"].sum() / revenue_df["total_revenue"].sum()
                if revenue_df["total_revenue"].sum() > 0
                else 0
            ),
        }

        return CashFlowResult(
            npv=npv,
            irr=irr,
            payback_period=payback,
            cash_flows=cash_flows,
            tax_payments=tax_df,
            metrics=metrics,
            payback_status=payback_status,
            payback_note=payback_note,
        )

    def calculate_revenue(self, production_profile: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate revenue from production.

        Args:
            production_profile: Production by year. See
                :meth:`_production_volumes` for the accepted domain.

        Returns:
            DataFrame with revenue calculations, on the profile's index. A
            missing oil or gas column gives 0 revenue for that stream.

        Raises:
            ValueError: for a value outside the accepted domain (#2860).
        """
        volumes = self._production_volumes(production_profile)
        # Start on the profile's index so a scalar 0 for a missing stream
        # fills every row instead of becoming NaN (#2859).
        revenue = pd.DataFrame(index=production_profile.index)

        # Oil revenue
        if "oil_production_mmbbl" in volumes:
            revenue["oil_revenue"] = (
                volumes["oil_production_mmbbl"]
                * self.params.oil_price_usd
                * 1e6  # Million to actual barrels
            )
        else:
            revenue["oil_revenue"] = 0

        # Gas revenue
        if "gas_production_bcf" in volumes:
            # Convert BCF to billion Sm3 (1 BCF ≈ 0.0283 billion Sm3)
            gas_bsm3 = volumes["gas_production_bcf"] * 0.0283

            # Calculate revenue in NOK then convert to USD
            gas_revenue_nok = gas_bsm3 * self.params.gas_price_nok_per_sm3 * 1e9
            revenue["gas_revenue"] = gas_revenue_nok / self.params.nok_usd_rate
        else:
            revenue["gas_revenue"] = 0

        # Total revenue
        revenue["total_revenue"] = revenue["oil_revenue"] + revenue["gas_revenue"]

        # Apply net revenue interest
        revenue["total_revenue"] = (
            revenue["total_revenue"] * self.params.net_revenue_interest
        )

        return revenue

    def calculate_opex(self, production_profile: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate operating expenses.

        Args:
            production_profile: Production profile. See
                :meth:`_production_volumes` for the accepted domain.

        Returns:
            DataFrame with OPEX calculations

        Raises:
            ValueError: for a value outside the accepted domain (#2860).
        """
        volumes = self._production_volumes(production_profile)
        opex = pd.DataFrame()

        # Calculate BOE
        boe = 0
        if "oil_production_mmbbl" in volumes:
            boe += volumes["oil_production_mmbbl"]
        if "gas_production_bcf" in volumes:
            boe += (
                volumes["gas_production_bcf"] / MCF_PER_BOE_REPORTING
            )  # Gas to BOE conversion

        # Calculate OPEX
        opex["production_opex"] = boe * self.params.opex_per_boe * 1e6

        # Add fixed costs (simplified - could be more detailed)
        opex["fixed_costs"] = 50 * 1e6  # $50MM per year fixed costs

        # Total OPEX
        opex["total_opex"] = opex["production_opex"] + opex["fixed_costs"]

        # Apply inflation
        years = range(len(production_profile))
        inflation_factor = [(1 + self.params.inflation_rate) ** year for year in years]
        opex["total_opex"] = opex["total_opex"] * inflation_factor

        return opex

    @staticmethod
    def _production_volumes(production_profile: pd.DataFrame) -> Dict[str, pd.Series]:
        """Production columns present in the profile, as float Series.

        Accepted domain (#2860): a DataFrame with unique column names, empty or
        not; ``oil_production_mmbbl`` and ``gas_production_bcf`` are optional,
        and every value in them must be a finite, real, non-negative number
        (Python or NumPy integers and floats, zero included). NaN, infinity,
        negatives, None, pd.NA, masked entries, booleans (NumPy too), complex,
        datetime, timedelta and text raise ValueError. Other columns are not
        read here. The checks are the package's existing
        ``CrossRegionalAnalyzer`` helpers.
        """
        frame = CrossRegionalAnalyzer._compatibility_frame(
            production_profile, [], allow_empty=True
        )
        volumes = {}
        for column in ("oil_production_mmbbl", "gas_production_bcf"):
            if column in frame:
                values = CrossRegionalAnalyzer._finite_numeric_values(
                    frame, [column], nonnegative=True
                )[:, 0]
                volumes[column] = pd.Series(values, index=frame.index, name=column)
        return volumes

    def calculate_taxes(self, taxable_income: float) -> Dict[str, float]:
        """
        Calculate Norwegian petroleum taxes.

        Args:
            taxable_income: Taxable income in USD

        Returns:
            Dictionary with tax components
        """
        taxes = {}

        # Corporate tax (22%)
        taxes["corporate_tax"] = taxable_income * self.params.corporate_tax_rate

        # Special petroleum tax. PRO-106: the source recorded in this
        # repository (fdas/fiscal/decks/norway.yml, norskpetroleum.no
        # petroleum-tax page, deck effective 2026-07-03) gives a 78 % marginal
        # regime of 22 % CIT + 56 % special tax. Applying 56 % to income after
        # CIT gave 65.68 %, so the 56 % now applies to the same base. The tax
        # act itself was not consulted.
        special_tax_base = taxable_income
        taxes["petroleum_tax"] = special_tax_base * self.params.special_tax_rate

        # Total tax
        taxes["total_tax"] = taxes["corporate_tax"] + taxes["petroleum_tax"]

        # Effective tax rate (78 % at the default rates)
        taxes["effective_rate"] = (
            taxes["total_tax"] / taxable_income if taxable_income > 0 else 0
        )

        return taxes

    def calculate_uplift(self, capex: float) -> List[float]:
        """
        Calculate uplift (investment allowance) for Norwegian tax.

        Args:
            capex: Capital expenditure

        Returns:
            List of uplift values by year
        """
        annual_uplift = capex * self.params.uplift_rate
        return [annual_uplift] * self.params.uplift_years

    def calculate_uplift_schedule(self, capex_df: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate complete uplift schedule.

        Args:
            capex_df: Capital expenditure dataframe

        Returns:
            DataFrame with uplift schedule
        """
        uplift_schedule = pd.DataFrame(index=capex_df.index, columns=["uplift"])
        uplift_schedule["uplift"] = 0.0

        for idx, capex in enumerate(capex_df["capex"]):
            if capex > 0:
                uplift_values = self.calculate_uplift(capex)
                for j, uplift in enumerate(uplift_values):
                    if idx + j < len(uplift_schedule):
                        uplift_schedule.iloc[idx + j, 0] += uplift

        return uplift_schedule

    def calculate_depreciation(self, capex_df: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate depreciation schedule.

        Args:
            capex_df: Capital expenditure dataframe

        Returns:
            DataFrame with depreciation schedule
        """
        depreciation_schedule = pd.DataFrame(
            index=capex_df.index, columns=["depreciation"]
        )
        depreciation_schedule["depreciation"] = 0.0

        if self.params.depreciation_method == "linear":
            annual_depreciation_rate = 1.0 / self.params.depreciation_years

            for idx, capex in enumerate(capex_df["capex"]):
                if capex > 0:
                    annual_depreciation = capex * annual_depreciation_rate
                    for j in range(self.params.depreciation_years):
                        if idx + j < len(depreciation_schedule):
                            depreciation_schedule.iloc[
                                idx + j, 0
                            ] += annual_depreciation

        return depreciation_schedule

    def calculate_tax_schedule(self, taxable_income: pd.Series) -> pd.DataFrame:
        """
        Calculate tax schedule for all years.

        Args:
            taxable_income: Taxable income by year

        Returns:
            DataFrame with tax calculations
        """
        tax_df = pd.DataFrame()

        # Calculate taxes for each year
        corporate_tax = []
        petroleum_tax = []
        total_tax = []

        for income in taxable_income:
            if income > 0:
                taxes = self.calculate_taxes(income)
                corporate_tax.append(taxes["corporate_tax"])
                petroleum_tax.append(taxes["petroleum_tax"])
                total_tax.append(taxes["total_tax"])
            else:
                # Tax loss carry forward (simplified)
                corporate_tax.append(0)
                petroleum_tax.append(0)
                total_tax.append(0)

        tax_df["corporate_tax"] = corporate_tax
        tax_df["petroleum_tax"] = petroleum_tax
        tax_df["total_tax"] = total_tax

        return tax_df

    def sensitivity_analysis(
        self,
        production_profile: pd.DataFrame,
        parameters: List[str] = None,
        variations: List[float] = None,
    ) -> Dict[str, List[float]]:
        """
        Perform sensitivity analysis on NPV.

        Args:
            production_profile: Production profile
            parameters: Parameters to vary
            variations: Percentage variations (-20, -10, 0, 10, 20)

        Returns:
            Dictionary with NPV values for each parameter variation
        """
        if parameters is None:
            parameters = ["oil_price", "discount_rate", "opex", "capex"]

        if variations is None:
            variations = [-20, -10, 0, 10, 20]

        results = {}

        # Store original values
        original_params = {
            "oil_price": self.params.oil_price_usd,
            "discount_rate": self.params.discount_rate,
            "opex": self.params.opex_per_boe,
            "capex": (
                self.params.capex_schedule.copy() if self.params.capex_schedule else []
            ),
        }

        for param in parameters:
            npv_values = []

            for variation in variations:
                # Apply variation
                if param == "oil_price":
                    self.params.oil_price_usd = original_params["oil_price"] * (
                        1 + variation / 100
                    )
                elif param == "discount_rate":
                    self.params.discount_rate = original_params["discount_rate"] * (
                        1 + variation / 100
                    )
                elif param == "opex":
                    self.params.opex_per_boe = original_params["opex"] * (
                        1 + variation / 100
                    )
                elif param == "capex" and original_params["capex"]:
                    self.params.capex_schedule = [
                        c * (1 + variation / 100) for c in original_params["capex"]
                    ]

                # Calculate NPV
                result = self.calculate_npv(production_profile)
                npv_values.append(result.npv)

                # Reset parameter
                if param == "oil_price":
                    self.params.oil_price_usd = original_params["oil_price"]
                elif param == "discount_rate":
                    self.params.discount_rate = original_params["discount_rate"]
                elif param == "opex":
                    self.params.opex_per_boe = original_params["opex"]
                elif param == "capex":
                    self.params.capex_schedule = original_params["capex"].copy()

            results[param] = npv_values

        return results

    def _build_capex_dataframe(
        self, capex_schedule: List[float], num_years: int
    ) -> pd.DataFrame:
        """Build capex dataframe from schedule"""
        capex_df = pd.DataFrame({"capex": [0.0] * num_years})

        # The schedule is in million USD (CalculationParameters.capex_schedule);
        # revenue and opex are in USD, so convert here (PRO-97: CAPEX of 1,700
        # million USD changed NPV by only 874 USD before this conversion).
        for i, capex in enumerate(capex_schedule[:num_years]):
            capex_df.iloc[i, 0] = capex * 1e6

        return capex_df

    def _calculate_npv_from_cashflows(
        self, cash_flows: pd.Series, discount_rate: float
    ) -> float:
        """Calculate NPV from cash flow series"""
        npv = 0
        for i, cf in enumerate(cash_flows):
            npv += cf / ((1 + discount_rate) ** i)
        return npv

    def _calculate_payback(self, cash_flows: pd.Series) -> Optional[float]:
        """Payback year: the first year at which the cumulative cash flow, having
        been below zero, is back at zero or above (the rule of PRO-142, #2523).

        Returns ``None`` when the cumulative is never below zero: there is no
        investment to recover, so the payback is not applicable (main returned
        year 0). Returns ``math.inf`` when it is never reached (main returned
        None, which read as missing). :meth:`_payback_note` says which applies
        and whether the cumulative falls below zero again (PRO-160).
        """
        return self._payback(cash_flows)[0]

    @staticmethod
    def _payback(cash_flows: pd.Series) -> tuple[Optional[float], str, str]:
        """(payback year, status, note); status is reached, not_reached or not_applicable."""
        labels = list(cash_flows.index)
        status, position, again = payback_point(cash_flows.to_numpy(dtype=float))
        if status == PAYBACK_NOT_APPLICABLE:
            return (
                None,
                status,
                "not applicable: the cumulative cash flow is never below zero "
                "(no investment to recover)",
            )
        if position is None:
            return math.inf, status, f"not reached within {len(labels)} years"
        year = labels[position]
        if again is not None:
            return (
                year,
                status,
                f"first payback in year {year}; the cumulative cash flow falls "
                f"below zero again in year {labels[again]}",
            )
        return year, status, f"payback in year {year}"

    def _calculate_profitability_index(
        self, cash_flows: pd.Series, total_capex: float
    ) -> float | None:
        """Calculate profitability index (PI); None without capital expenditure.

        PI = PV(benefits) / CAPEX is undefined at zero CAPEX; main returned 0,
        which read as no value per dollar invested (PRO-142).
        """
        if total_capex == 0:
            return None

        # Keep each positive flow in its own year: selecting the positive flows
        # alone re-indexed them from year 0 (PRO-97: PI 21 % high for two
        # leading capital years at 10 %).
        pv_benefits = self._calculate_npv_from_cashflows(
            cash_flows.where(cash_flows > 0, 0.0), self.params.discount_rate
        )

        return pv_benefits / total_capex

    def _calculate_breakeven_price(
        self, production_profile: pd.DataFrame, cash_flows: pd.DataFrame
    ) -> float | None:
        """Calculate breakeven oil price (simplified); None without oil.

        Cost per barrel is undefined with no oil volume (or no oil column);
        main returned 0 USD/bbl, which read as profitable at any price (PRO-142).
        """
        # This is a simplified calculation
        # A more sophisticated approach would use iteration

        if "oil_production_mmbbl" not in production_profile:
            return None
        total_oil = production_profile["oil_production_mmbbl"].sum()

        if total_oil == 0:
            return None

        # Calculate total costs (OPEX + CAPEX + taxes at current price)
        total_costs = (
            cash_flows["opex"].sum()
            + cash_flows["capex"].sum()
            + cash_flows["taxes"].sum()
        )

        # Breakeven price
        breakeven = total_costs / (total_oil * 1e6)

        return breakeven
