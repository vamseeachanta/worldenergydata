# ABOUTME: Implements Lower Tertiary field-level financial calculations and NPV metrics
# ABOUTME: Loads modular field configurations and FieldEcon lease mappings for analysis workflows

"""Lower Tertiary NPV analysis utilities."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from math import isfinite
from pathlib import Path
from typing import Dict, Optional

import pandas as pd
import yaml

from worldenergydata.common.units import BOE_BASIS_REPORTING, MCF_PER_BOE_REPORTING
from worldenergydata.lower_tertiary.partner_reference import validate_partners_by_field


def _read_yaml(path: Path) -> Dict[str, object]:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return data


def _normalize_lease(value: str) -> str:
    return value.strip().upper()


def load_lease_mapping(path: Path | str) -> Dict[str, Dict[str, object]]:
    """Load FieldEcon lease mapping details with normalized lease numbers."""

    mapping_path = Path(path)
    data = _read_yaml(mapping_path)

    fields_section = data.get("fields", {})
    normalized_fields: Dict[str, Dict[str, object]] = {}
    for key, payload in fields_section.items():
        leases = [_normalize_lease(item) for item in payload.get("leases", [])]
        normalized_fields[key] = {
            **{k: v for k, v in payload.items() if k != "leases"},
            "leases": leases,
        }

    lease_lookup = {
        _normalize_lease(lease): name
        for lease, name in (data.get("lease_to_field", {}) or {}).items()
    }

    return {
        "fields": normalized_fields,
        "lease_to_field": lease_lookup,
        "raw": data,
    }


def _resolve_first_oil(value: object) -> pd.Timestamp:
    """Require an explicit calendar date; never infer an epoch from a number."""
    message = "first_oil must be an explicit, valid calendar date"
    if value is None:
        raise ValueError(message)
    if not isinstance(value, (str, date, pd.Timestamp)):
        raise TypeError(message)
    try:
        resolved = pd.Timestamp(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(message) from exc
    if pd.isna(resolved):
        raise ValueError(message)
    return resolved


def load_field_inputs(
    fields_dir: Path | str,
    lease_mapping: Dict[str, Dict[str, object]],
    status_filter: Optional[str] = None,
) -> Dict[str, Dict[str, object]]:
    """Load modular field configurations and attach verified lease numbers."""

    directory = Path(fields_dir)
    if not directory.exists():
        raise FileNotFoundError(f"Field configuration directory not found: {directory}")

    status_filter_normalized = status_filter.lower() if status_filter else None
    normalized_fields = lease_mapping.get("fields", {})

    profiles: Dict[str, Dict[str, object]] = {}
    for file_path in sorted(directory.glob("*.yml")):
        contents = _read_yaml(file_path)
        field_payload = contents.get("field", contents)

        field_id = field_payload.get("field_id") or file_path.stem
        field_id = str(field_id).strip()
        status = str(field_payload.get("status", "unknown")).lower()
        if status_filter_normalized and status != status_filter_normalized:
            continue

        display_name = (
            field_payload.get("display_name")
            or field_payload.get("name")
            or field_payload.get("field_name")
            or field_id
        )
        leases_key = field_payload.get("leases_key", field_id)
        leases = field_payload.get("leases")
        if leases is None:
            leases = normalized_fields.get(leases_key, {}).get("leases", [])
        leases = [_normalize_lease(item) for item in leases]

        capex = field_payload.get("capex") or {}
        first_oil_value = field_payload.get("first_oil") or field_payload.get(
            "key_dates", {}
        ).get("first_oil")
        # Inventory loading may retain unknown dates; financial evaluation may not.
        first_oil = (
            _resolve_first_oil(first_oil_value) if first_oil_value is not None else None
        )
        data_through_value = field_payload.get("data_through") or field_payload.get(
            "key_dates", {}
        ).get("data_through")
        data_through = (
            pd.to_datetime(data_through_value) if data_through_value else None
        )

        profiles[field_id] = {
            "field_id": field_id,
            "display_name": display_name,
            "status": status,
            "first_oil": first_oil,
            "data_through": data_through,
            "capex": capex,
            "leases": leases,
            "opex_per_boe": field_payload.get("opex_per_boe"),
            "raw": field_payload,
        }

        if "partners_by_field" in contents:
            reference = contents["partners_by_field"]
            validate_partners_by_field(field_id, reference)
            profiles[field_id]["partners_by_field"] = reference

    return profiles


def calculate_monthly_financials(
    monthly: pd.DataFrame,
    econ_config: Dict[str, object],
    opex_per_boe: float,
) -> pd.DataFrame:
    """Calculate monthly financial metrics for a field-level production frame."""

    df = monthly.copy()
    # Only zero rows means no months. DataFrame.empty is also true for rows
    # with no columns, which would skip the volume check below.
    if len(df) == 0:
        return df

    # A missing volume column is unknown production, not zero production:
    # reading it as 0 would drop that stream's revenue and BOE without a message.
    missing = [col for col in ("oil_bbl", "gas_mcf") if col not in df.columns]
    if missing:
        raise ValueError(
            f"monthly production has no {', '.join(missing)} column; "
            "supply the volume (use 0.0 only for a stream that truly did not flow)"
        )

    oil_price = float(
        econ_config["commodity_prices"]["oil"]["base_case"]["wti_usd_per_bbl"]
    )
    gas_price = float(
        econ_config["commodity_prices"]["gas"]["base_case"]["henry_hub_usd_per_mcf"]
    )
    royalty_rate = float(econ_config["fiscal_terms"]["royalty"]["rate"])
    tax_rate = float(econ_config["fiscal_terms"]["taxes"]["federal_income_tax"]["rate"])

    df["oil_revenue"] = df["oil_bbl"] * oil_price
    df["gas_revenue"] = df["gas_mcf"] * gas_price
    df["total_revenue"] = df["oil_revenue"] + df["gas_revenue"]
    df["boe"] = df["oil_bbl"] + df["gas_mcf"] / MCF_PER_BOE_REPORTING
    df["royalty"] = df["total_revenue"] * royalty_rate
    df["net_revenue"] = df["total_revenue"] - df["royalty"]
    df["opex"] = df["boe"] * opex_per_boe
    df["operating_income"] = df["net_revenue"] - df["opex"]
    df["tax"] = df["operating_income"].clip(lower=0) * tax_rate
    df["operating_cash_flow"] = df["operating_income"] - df["tax"]
    df.attrs["boe_basis"] = BOE_BASIS_REPORTING

    return df


def summarize_field_financials(
    monthly: pd.DataFrame,
    field_profile: Dict[str, object],
    econ_config: Dict[str, object],
) -> Dict[str, float | str | int]:
    """Summarize financial metrics with explicit first oil and positive CAPEX.

    Missing/invalid first oil or nonpositive/nonfinite total CAPEX raises ValueError.
    Unsupported first-oil types raise TypeError. PI retains the existing project-NPV/CAPEX convention.
    """

    if monthly.empty:
        raise ValueError("Monthly dataframe must contain at least one record")

    first_oil = _resolve_first_oil(field_profile.get("first_oil"))
    capex = field_profile.get("capex")
    capex_value = capex.get("total_mm_usd") if isinstance(capex, Mapping) else None
    message = "capex.total_mm_usd must be an explicit, finite, positive investment"
    if capex_value is None or isinstance(capex_value, bool):
        raise ValueError(message)
    try:
        capex_total = float(capex_value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(message) from exc
    # OpenStax, Principles of Finance (2022), section 16.2, equation 16.1:
    # CAPEX is the positive investment outflow; a zero denominator cannot define PI.
    # https://openstax.org/books/principles-finance/pages/16-2-net-present-value-npv-method
    if not isfinite(capex_total) or capex_total <= 0:
        raise ValueError(message)

    discount_rate = float(
        econ_config["financial_metrics"]["discount_rates"]["primary_discount_rate"]
    )
    monthly_discount = (1 + discount_rate) ** (1 / 12) - 1

    df = monthly.copy()
    df = df.sort_values("date")
    df["months_from_first_oil"] = (df["date"].dt.year - first_oil.year) * 12 + (
        df["date"].dt.month - first_oil.month
    )
    df["discount_factor"] = 1 / ((1 + monthly_discount) ** df["months_from_first_oil"])

    # A month without an operating cash flow is not a zero month: the source row
    # carries no volume or price for it. The NPV is not evaluated and the result
    # names the months (PRO-142; main filled them with 0.0).
    if "operating_cash_flow" not in df.columns:
        df["operating_cash_flow"] = float("nan")
    missing = df["operating_cash_flow"].isna()
    if missing.any():
        months = ", ".join(df.loc[missing, "date"].dt.strftime("%Y-%m"))
        npv_status = (
            "not evaluated: operating cash flow missing in "
            f"{int(missing.sum())} of {len(df)} months ({months})"
        )
    else:
        npv_status = "evaluated"
    df["pv_cash_flow"] = df["operating_cash_flow"] * df["discount_factor"]

    total_oil = df.get("oil_bbl", pd.Series(0.0)).sum()
    total_gas = df.get("gas_mcf", pd.Series(0.0)).sum()
    total_revenue = df.get("total_revenue", pd.Series(0.0)).sum()
    total_royalty = df.get("royalty", pd.Series(0.0)).sum()
    total_opex = df.get("opex", pd.Series(0.0)).sum()
    total_ocf = df["operating_cash_flow"].sum(skipna=False)
    npv_operations = df["pv_cash_flow"].sum(skipna=False)

    boe = total_oil + total_gas / MCF_PER_BOE_REPORTING

    npv_operations_mm = npv_operations / 1_000_000.0
    npv_project_mm = npv_operations_mm - capex_total
    profitability_index = npv_project_mm / capex_total

    return {
        "Field": field_profile.get(
            "display_name", field_profile.get("field_id", "Unknown")
        ),
        "First Oil": first_oil.strftime("%Y-%m"),
        "Months": int(len(df)),
        "Oil (MMBO)": total_oil / 1_000_000.0,
        "Gas (BCF)": total_gas / 1_000_000.0,  # 1 BCF = 1e6 Mcf
        "BOE (MMBOE)": boe / 1_000_000.0,
        "Revenue ($MM)": total_revenue / 1_000_000.0,
        "Royalty ($MM)": total_royalty / 1_000_000.0,
        "Opex ($MM)": total_opex / 1_000_000.0,
        "Op Cash Flow ($MM)": total_ocf / 1_000_000.0,
        "CAPEX ($MM)": capex_total,
        "NPV Operations ($MM)": npv_operations_mm,
        "NPV Project ($MM)": npv_project_mm,
        "PI": profitability_index,
        "NPV Status": npv_status,
    }
