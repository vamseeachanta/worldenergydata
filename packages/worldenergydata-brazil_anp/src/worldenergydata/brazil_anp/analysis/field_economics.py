"""Brazilian fiscal regime models: concession and production sharing (PSA).

The concession royalty production-rate bands are illustrative, not
source-qualified fiscal terms. They are retained for compatibility and shall
not be copied into a fiscal deck without a governing contract and case.
See the package README for the source comparison and qualification limits.

Concession (post-salt, e.g. Marlim, Roncador):
- Royalties: illustrative 5-15% on gross revenue (production-rate bands)
- Special Participation (SP): 0-40% progressive tax on net revenue for large fields
- IRPJ + CSLL: ~34% corporate tax on net income

PSA / Production Sharing (pre-salt, e.g. Buzios, Lula, Mero, Sepia):
- Royalties: fixed 15%
- Profit oil: government takes % of remaining oil after cost recovery
- Petrobras minimum 30% participation in all pre-salt blocks
- No Special Participation
"""

import logging
import math
from dataclasses import dataclass

logger = logging.getLogger(__name__)

CORPORATE_TAX_RATE = 0.34  # IRPJ (25%) + CSLL (9%)

# Illustrative bands: externally supplied barrels/day; rates on gross revenue.
# First mismatch: Decreto 2.705/1998, art. 12, paragraphs 1-2 specifies a
# contractual concession percentage, not these daily production-rate bands.
# Presidency: Lei 9.478/1997, art. 47, caput/paragraph 1; Decreto 2.705/1998,
# arts. 11-12. Opened 2026-10-12:
# https://www.planalto.gov.br/ccivil_03/leis/l9478.htm
# https://www.planalto.gov.br/ccivil_03/decreto/d2705.htm
# ANP, Royalties, calculation factors (opened 2026-10-12):
# https://www.gov.br/anp/pt-br/assuntos/royalties-e-outras-participacoes/royalties
# Art. 22's special-participation tables concern quarterly field net revenue,
# production year and location, not this royalty scale. Full comparison: README.
ROYALTY_SCALE_IS_ILLUSTRATIVE = True
ROYALTY_SCALE = [
    (5_000, 0.05),
    (15_000, 0.075),
    (30_000, 0.10),
    (50_000, 0.125),
    (float("inf"), 0.15),
]


@dataclass(frozen=True)
class ParticipationSchedule:
    """Caller-supplied marginal bands in an explicit currency and period.

    ANP, Participação especial, calculation paragraphs (accessed 2026-10-21):
    quarterly net revenue depends on location, production year and volume.
    https://www.gov.br/anp/pt-br/assuntos/royalties-e-outras-participacoes/participacao-especial
    No statutory band qualification or currency conversion is performed here.
    """

    currency: str
    period: str
    bands: tuple[tuple[float, float], ...]
    source: str


PSA_ROYALTY_RATE = 0.15
PETROBRAS_MIN_SHARE = 0.30


@dataclass
class FiscalResult:
    gross_revenue: float
    royalties: float
    special_participation: float
    corporate_tax: float
    corporate_tax_rate: float
    net_income: float
    total_government_take: float
    government_profit_oil: float = 0.0


def calculate_royalties_concession(
    gross_revenue: float, production_rate_bpd: float
) -> float:
    """Apply the illustrative royalty bands to externally supplied gross revenue.

    The rate input uses barrels/day in the concession model's field context.
    Field aggregation, averaging basis, production year and location class are
    not established by this interface. The bands are not qualified fiscal terms;
    see ROYALTY_SCALE_IS_ILLUSTRATIVE and the package README source comparison.

    The bands are applied marginally (PRO-106): each slice of the rate carries
    its own band rate and the royalty uses the blended rate. Applying one band
    rate to all revenue dropped net income by 2.7 % between 5,000 and 5,001
    barrels/day.
    """
    try:
        valid_rate = math.isfinite(production_rate_bpd) and production_rate_bpd >= 0
    except TypeError:
        valid_rate = False
    if not valid_rate:
        raise ValueError("production_rate_bpd must be finite and nonnegative")
    if not math.isfinite(gross_revenue):
        raise ValueError("gross_revenue must be finite")
    if gross_revenue <= 0:
        return 0.0

    if production_rate_bpd == 0:
        return gross_revenue * ROYALTY_SCALE[0][1]
    weighted = 0.0
    lower = 0.0
    for threshold, r in ROYALTY_SCALE:
        weighted += max(0.0, min(production_rate_bpd, threshold) - lower) * r
        if production_rate_bpd <= threshold:
            break
        lower = threshold

    return gross_revenue * weighted / production_rate_bpd


def calculate_special_participation(
    net_revenue: float,
    *,
    schedule: ParticipationSchedule | None = None,
    currency: str | None = None,
    period: str | None = None,
) -> float:
    """Integrate caller-supplied marginal bands; require matching monetary basis.

    Sum(max(0, min(revenue, upper) - lower) * rate) is generic band arithmetic,
    not a determination of the statutory special-participation liability.
    """
    if schedule is None:
        raise ValueError("An explicit participation schedule is required")
    if not all(
        isinstance(value, str) and value.strip()
        for value in (
            schedule.currency,
            schedule.period,
            schedule.source,
        )
    ):
        raise ValueError("Participation schedule requires currency, period and source")
    if currency != schedule.currency or period != schedule.period:
        raise ValueError("Revenue currency and period must match the schedule")
    if not math.isfinite(net_revenue):
        raise ValueError("net_revenue must be finite")
    if not schedule.bands or schedule.bands[-1][0] != math.inf:
        raise ValueError("Participation schedule must cover all revenue")
    previous = 0.0
    total = 0.0
    for upper, rate in schedule.bands:
        # Zero and one bound a nonnegative fractional rate by definition.
        if (
            math.isnan(upper)
            or upper <= previous
            or not math.isfinite(rate)
            or not 0 <= rate <= 1
        ):
            raise ValueError(
                "Participation schedule bands must increase with fractional rates"
            )
        total += max(0.0, min(net_revenue, upper) - previous) * rate
        previous = upper
    return total


def _check_psa_inputs(profit_oil_gov_share: float, **amounts: float) -> None:
    """Refuse a missing (NaN), infinite or negative PSA amount.

    max(0.0, NaN) is 0.0, so a missing revenue or cost would report no profit
    oil at all instead of an unknown one.
    """
    for name, value in amounts.items():
        if not (math.isfinite(value) and value >= 0):
            raise ValueError(f"{name} must be finite and nonnegative, got {value}")
    if not (math.isfinite(profit_oil_gov_share) and 0 <= profit_oil_gov_share <= 1):
        raise ValueError(
            f"profit_oil_gov_share must be between 0 and 1, got {profit_oil_gov_share}"
        )


def calculate_psa_government_take(
    gross_revenue: float,
    cost_oil: float,
    profit_oil_gov_share: float,
) -> dict[str, float]:
    _check_psa_inputs(
        profit_oil_gov_share, gross_revenue=gross_revenue, cost_oil=cost_oil
    )
    royalties = gross_revenue * PSA_ROYALTY_RATE
    net_after_royalties = gross_revenue - royalties
    profit_oil = max(0.0, net_after_royalties - cost_oil)
    government_profit_oil = profit_oil * profit_oil_gov_share

    return {
        "royalties": royalties,
        "profit_oil": profit_oil,
        "government_profit_oil": government_profit_oil,
        "petrobras_share": PETROBRAS_MIN_SHARE,
    }


class ConcessionRegime:
    """Concession model for post-salt fields with illustrative royalty bands."""

    def calculate(
        self,
        gross_revenue: float,
        opex: float,
        capex: float,
        production_rate_bpd: float,
        *,
        participation_schedule: ParticipationSchedule | None = None,
        currency: str | None = None,
        period: str | None = None,
    ) -> FiscalResult:
        royalties = calculate_royalties_concession(gross_revenue, production_rate_bpd)
        net_revenue = gross_revenue - opex - capex
        sp = calculate_special_participation(
            net_revenue,
            schedule=participation_schedule,
            currency=currency,
            period=period,
        )
        taxable_income = net_revenue - royalties - sp
        corporate_tax = max(0.0, taxable_income * CORPORATE_TAX_RATE)
        net_income = taxable_income - corporate_tax
        total_gov = royalties + sp + corporate_tax

        return FiscalResult(
            gross_revenue=gross_revenue,
            royalties=royalties,
            special_participation=sp,
            corporate_tax=corporate_tax,
            corporate_tax_rate=CORPORATE_TAX_RATE,
            net_income=net_income,
            total_government_take=total_gov,
        )


class PSARegime:
    """Production Sharing Agreement regime for pre-salt fields."""

    def calculate(
        self,
        gross_revenue: float,
        opex: float,
        capex: float,
        profit_oil_gov_share: float = 0.50,
    ) -> FiscalResult:
        _check_psa_inputs(
            profit_oil_gov_share, gross_revenue=gross_revenue, opex=opex, capex=capex
        )
        royalties = gross_revenue * PSA_ROYALTY_RATE
        cost_oil = opex + capex
        profit_oil = max(0.0, gross_revenue - royalties - cost_oil)
        gov_profit_oil = profit_oil * profit_oil_gov_share
        contractor_share = profit_oil - gov_profit_oil
        corporate_tax = max(0.0, contractor_share * CORPORATE_TAX_RATE)
        net_income = contractor_share - corporate_tax
        total_gov = royalties + gov_profit_oil + corporate_tax

        return FiscalResult(
            gross_revenue=gross_revenue,
            royalties=royalties,
            special_participation=0.0,
            corporate_tax=corporate_tax,
            corporate_tax_rate=CORPORATE_TAX_RATE,
            net_income=net_income,
            total_government_take=total_gov,
            government_profit_oil=gov_profit_oil,
        )
