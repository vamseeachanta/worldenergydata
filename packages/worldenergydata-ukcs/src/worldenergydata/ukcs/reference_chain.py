"""UKCS NSTA reference-chain runner (#717).

Minimal vertical slice:
``UkcsAdapter.fetch`` -> ``to_fieldecon_production`` -> ``CashflowEngine`` and
``build_uk_field_concept`` -> ``recommend``. The economics output is explicitly
pre-tax chain plumbing, not a UK investment NPV headline.
"""

from __future__ import annotations

import math
from datetime import datetime
from numbers import Real
from typing import Any, Dict, Optional

import pandas as pd

from worldenergydata.fieldecon.adapters.contract import to_fieldecon_production
from worldenergydata.fieldecon.adapters.field_concept_normalizer import (
    dev_system_from_water_depth_m,
)
from worldenergydata.fieldecon.analysis.cashflow import CashflowEngine
from worldenergydata.fieldecon.core.config import AssumptionsManager
from worldenergydata.fieldecon.fiscal import get_fiscal_terms
from worldenergydata.field_development.recommendation import recommend
from worldenergydata.production.unified.query import ProductionQuery
from worldenergydata.ukcs.field_concept import (
    build_uk_field_concept,
    ukcs_field_to_concept_with_metadata,
)


def run_ukcs_reference_chain(
    *,
    adapter,
    field_meta: Dict[str, Any],
    field_name: str,
    drilling_timeline: dict[str, dict[str, float]],
    start: Optional[str] = None,
    end: Optional[str] = None,
    oil_price_usd_bbl: float = 75.0,
    fields_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Run the UKCS chain with a flat assumed Brent price in USD/BBL.

    Supply active drilling days by YYYY-MM in ``drilling_timeline["drilling_monthly"]``,
    including months before first oil. The oil price is a scenario input.

    ``fields_metadata`` (optional, #795) is a fields-theme record from
    :func:`worldenergydata.ukcs.field_metadata.read_fields_theme_metadata`.
    Its operator enters the concept; the whole record is returned under
    ``field_metadata`` and labelled ``metadata_screening_only``. Economics and
    the production query do not change.
    """
    _validate_drilling_timeline(drilling_timeline)
    unified = adapter.fetch(
        ProductionQuery(
            regions=["ukcs"],
            fields=[field_name],
            start=start,
            end=end,
        )
    )
    fieldecon_production = to_fieldecon_production(unified)
    first_oil = _first_oil_date(fieldecon_production)
    if fields_metadata is None:
        field_concept = build_uk_field_concept(field_meta)
    else:
        field_concept = ukcs_field_to_concept_with_metadata(field_meta, fields_metadata)
    ranked_concepts = recommend(field_concept)

    price_deck = dict.fromkeys(fieldecon_production["YEAR_MONTH"], oil_price_usd_bbl)
    dev_system = dev_system_from_water_depth_m(field_concept.water_depth_m)
    fallback = dev_system == "unknown"
    if fallback:
        dev_system = "subsea15"

    assumptions = AssumptionsManager()
    engine = CashflowEngine(
        assumptions,
        dev_system=dev_system,
        fiscal_terms=get_fiscal_terms("uk"),
    )
    cashflows = engine.generate_monthly_cashflow(
        fieldecon_production,
        drilling_timeline,
        price_deck,
        first_oil,
        oil_prices_by_marker={"brent": price_deck},
    )

    return {
        "field_name": field_name,
        "unified_production": unified,
        "fieldecon_production": fieldecon_production,
        "field_concept": field_concept,
        "ranked_concepts": ranked_concepts,
        "economics_label": "chain_plumbing_pre_tax",
        # PRO-106: cost lines the engine could not compute.
        "cost_notes": list(engine.cost_notes),
        "field_metadata": (
            None
            if fields_metadata is None
            else {**fields_metadata, "label": "metadata_screening_only"}
        ),
        "pre_tax_metrics": _pre_tax_metrics(cashflows),
        "cashflow_basis": {
            "development_system": dev_system,
            "development_system_basis": (
                "fallback: water depth unknown"
                if fallback
                else "classified from water_depth_m"
            ),
            "assumptions_source": "FieldEcon DEFAULT_ASSUMPTIONS",
            "oil_price_usd_bbl": oil_price_usd_bbl,
            "variable_opex_usd_per_bbl": assumptions.get(
                dev_system, "VARIABLE_OPEX_$/BBL", 12.0
            ),
            "assumed_first_oil": first_oil.strftime("%Y-%m"),
            "first_oil_basis": "first selected production observation",
            "cashflow_window": {
                "first_period": cashflows[0].year_month if cashflows else None,
                "last_period": cashflows[-1].year_month if cashflows else None,
                "row_count": len(cashflows),
            },
            "host_capex_assumption_mm_usd": assumptions.get(
                dev_system, "HOST_CAPEX_MM"
            ),
            "applied_costs_usd": {
                name: float(sum(getattr(cf, name + "_usd") for cf in cashflows))
                for name in (
                    "variable_opex",
                    "fixed_opex",
                    "drilling_capex",
                    "facilities_capex",
                    "host_capex",
                )
            },
        },
    }


def build_uk_field_concept_from_meta(field_meta: Dict[str, Any]):
    """Compatibility alias for callers that prefer explicit meta wording."""
    return build_uk_field_concept(field_meta)


def _validate_drilling_timeline(timeline: dict[str, dict[str, float]]) -> None:
    monthly = timeline.get("drilling_monthly") if isinstance(timeline, dict) else None
    if not isinstance(monthly, dict) or not monthly:
        raise ValueError("drilling_timeline requires a nonempty drilling_monthly map")
    for month, days in monthly.items():
        try:
            if not isinstance(month, str) or len(month) != 7:
                raise ValueError
            datetime.strptime(month, "%Y-%m")
        except ValueError as exc:
            raise ValueError(f"Expected YYYY-MM for drilling month {month!r}") from exc
        if (
            isinstance(days, bool)
            or not isinstance(days, Real)
            or not math.isfinite(days)
            or days < 0
        ):
            raise ValueError(f"Expected finite nonnegative drilling days for {month}")
    if not any(monthly.values()):
        raise ValueError("drilling_timeline requires an active drilling month")


def _first_oil_date(fieldecon_production: pd.DataFrame) -> datetime:
    if fieldecon_production.empty:
        raise ValueError("No production observations for the selected field and period")
    first_period = str(fieldecon_production["YEAR_MONTH"].min())
    return datetime.strptime(first_period, "%Y-%m")


def _pre_tax_metrics(cashflows) -> Dict[str, float]:
    return {
        "months": len(cashflows),
        "gross_revenue_usd": float(sum(cf.oil_revenue_usd for cf in cashflows)),
        "royalty_usd": float(sum(cf.royalty_usd for cf in cashflows)),
        "net_cashflow_usd": float(sum(cf.net_cashflow_usd for cf in cashflows)),
    }
