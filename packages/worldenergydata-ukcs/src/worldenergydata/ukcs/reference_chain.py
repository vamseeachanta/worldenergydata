"""UKCS NSTA reference-chain runner (#717).

Minimal vertical slice:
``UkcsAdapter.fetch`` -> ``to_fdas_production`` -> ``CashflowEngine`` and
``build_uk_field_concept`` -> ``recommend``. The economics output is explicitly
pre-tax chain plumbing, not a UK investment NPV headline.
"""

from __future__ import annotations

import math
from datetime import datetime
from numbers import Real
from typing import Any, Dict, Optional

import pandas as pd

from worldenergydata.fdas.adapters.contract import to_fdas_production
from worldenergydata.fdas.adapters.field_concept_normalizer import (
    dev_system_from_water_depth_m,
)
from worldenergydata.fdas.analysis.cashflow import CashflowEngine
from worldenergydata.fdas.core.config import AssumptionsManager
from worldenergydata.fdas.fiscal import get_fiscal_terms
from worldenergydata.field_development.recommendation import recommend
from worldenergydata.production.unified.query import ProductionQuery
from worldenergydata.ukcs.field_concept import (
    build_uk_field_concept,
    field_water_depth,
    ukcs_field_to_concept_with_metadata,
)
from worldenergydata.ukcs.field_metadata import (
    FIELD_ATTRIBUTES,
    fdp_consent_published,
    normalize_field_name,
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
    wells_depth: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Run the UKCS chain with a flat assumed Brent price in USD/BBL.

    Supply active drilling days by YYYY-MM in ``drilling_timeline["drilling_monthly"]``,
    including months before first oil. The oil price is a scenario input.

    ``fields_metadata`` (optional, #795) is a fields-theme record from
    :func:`worldenergydata.ukcs.field_metadata.read_fields_theme_metadata`.
    Operator and field type inform the concept. The record is returned under
    ``field_metadata`` and labelled ``metadata_screening_only``. Economics and
    the production query do not change.

    ``wells_depth`` (optional, #795) is a wells-theme record from
    :func:`worldenergydata.ukcs.field_metadata.read_wells_theme_water_depth`.
    Its median depth fills ``water_depth_m`` only when ``field_meta`` has no
    finite depth, so it can set the development system that the economics use
    instead of the ``subsea15`` fallback. The record is returned under
    ``wells_depth``, labelled ``metadata_screening_only``.
    """
    _validate_drilling_timeline(drilling_timeline)
    name = field_meta.get("field_name", field_meta.get("field"))
    if (
        not isinstance(name, str)
        or not name.strip()
        or not isinstance(field_name, str)
        or normalize_field_name(name) != normalize_field_name(field_name)
    ):
        raise ValueError("field_meta must identify the production field")
    unified = adapter.fetch(
        ProductionQuery(
            regions=["ukcs"],
            fields=[field_name],
            start=start,
            end=end,
        )
    )
    fdas_production = to_fdas_production(unified)
    first_oil = _first_oil_date(fdas_production)
    if fields_metadata is None and wells_depth is None:
        field_concept = build_uk_field_concept(field_meta)
    else:
        field_concept = ukcs_field_to_concept_with_metadata(
            field_meta, fields_metadata, wells_depth=wells_depth
        )
    depth_from_wells = (
        wells_depth is not None
        and field_water_depth(field_meta.get("water_depth_m")) is None
        and field_concept.water_depth_m is not None
    )
    ranked_concepts = recommend(field_concept)

    price_deck = dict.fromkeys(fdas_production["YEAR_MONTH"], oil_price_usd_bbl)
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
        fdas_production,
        drilling_timeline,
        price_deck,
        first_oil,
        oil_prices_by_marker={"brent": price_deck},
    )

    return {
        "field_name": field_name,
        "unified_production": unified,
        "fdas_production": fdas_production,
        "field_concept": field_concept,
        "ranked_concepts": ranked_concepts,
        "recommendation_ready": False,
        "metadata_coverage": _metadata_coverage(
            field_concept, fields_metadata or {}, depth_from_wells
        ),
        "economics_label": "chain_plumbing_pre_tax",
        # PRO-106: cost lines the engine could not compute.
        "cost_notes": list(engine.cost_notes),
        "field_metadata": (
            None
            if fields_metadata is None
            else {
                **fields_metadata,
                "label": "metadata_screening_only",
                "recommendation_ready": False,
            }
        ),
        "wells_depth": (
            None
            if wells_depth is None
            else {
                **wells_depth,
                "label": "metadata_screening_only",
                "recommendation_ready": False,
            }
        ),
        "pre_tax_metrics": _pre_tax_metrics(cashflows),
        "cashflow_basis": {
            "development_system": dev_system,
            "development_system_basis": (
                "fallback: water depth unknown"
                if fallback
                else (
                    "classified from wells-theme median water depth"
                    if depth_from_wells
                    else "classified from water_depth_m"
                )
            ),
            "assumptions_source": "FDAS DEFAULT_ASSUMPTIONS",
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


def _has_source(record):
    source = record.get("source")
    return isinstance(source, dict) and all(
        source.get(key) for key in ("url", "retrieved_at", "sha256")
    )


def _metadata_coverage(concept, fields, depth_from_wells):
    """Distinguish source observations from supplied inputs and screening proxies."""
    origin = "published" if _has_source(fields) else "supplied"
    coverage = {
        key: origin if fields.get(key) is not None else "unknown"
        for key in (*FIELD_ATTRIBUTES.values(), "field_type")
    }
    if concept.operator and not fields.get("operator"):
        coverage["operator"] = "supplied"
    coverage["fluid_type"] = (
        "inferred from field type" if concept.fluid_type else "unknown"
    )
    coverage["water_depth_m"] = "unknown"
    if concept.water_depth_m is not None:
        coverage["water_depth_m"] = (
            "inferred from wells" if depth_from_wells else "supplied"
        )
    for key in ("licensee", "equity_raw"):
        coverage[key] = (
            origin if any(row[key] for row in fields.get("equity", [])) else "unknown"
        )
    consents = fields.get("fdp_consents")
    coverage["fdp_consent"] = "unknown"
    if consents is not None and fdp_consent_published(consents):
        coverage["fdp_consent"] = "published" if _has_source(consents) else "supplied"
    return coverage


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


def _first_oil_date(fdas_production: pd.DataFrame) -> datetime:
    if fdas_production.empty:
        raise ValueError("No production observations for the selected field and period")
    first_period = str(fdas_production["YEAR_MONTH"].min())
    return datetime.strptime(first_period, "%Y-%m")


def _pre_tax_metrics(cashflows) -> Dict[str, float]:
    return {
        "months": len(cashflows),
        "gross_revenue_usd": float(sum(cf.oil_revenue_usd for cf in cashflows)),
        "royalty_usd": float(sum(cf.royalty_usd for cf in cashflows)),
        "net_cashflow_usd": float(sum(cf.net_cashflow_usd for cf in cashflows)),
    }
