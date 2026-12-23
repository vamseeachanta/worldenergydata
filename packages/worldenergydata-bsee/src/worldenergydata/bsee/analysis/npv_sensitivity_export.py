"""Opt-in API12 sensitivity export with explicit economics and monthly timing."""

import csv
from copy import deepcopy
from math import isfinite
from pathlib import Path

from pandas import to_numeric

from worldenergydata.bsee.analysis.production_api12 import (
    ProductionAPI12Analysis,
    _currency_to_float,
)


def _finite_number(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be finite numeric input") from exc
    if not isfinite(number):
        raise ValueError(f"{label} must be finite numeric input")
    return number


def _validated_operating_rows(cfg, revenue_df, field_id, api12):
    """Check identifiers, explicit costs and the revenue table; return operating rows."""
    for label, value in (("field_id", field_id), ("api12", api12)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{label} must be a nonempty string")
    try:
        costs = cfg["economics"]["cost"]
        for key in ("CAPEX", "OPEX"):
            _finite_number(costs[key], key)
    except (KeyError, TypeError) as exc:
        raise ValueError("explicit economics.cost CAPEX and OPEX are required") from exc
    if "discount_rate_annual" in costs:
        _finite_number(costs["discount_rate_annual"], "discount_rate_annual")

    required = {"Month", "Revenue (USD)", "Monthly Oil Production"}
    if not required.issubset(revenue_df.columns):
        raise ValueError("Month, Revenue (USD) and Monthly Oil Production are required")
    if revenue_df["Month"].isna().any():
        raise ValueError("Month must not be missing")
    working = revenue_df[revenue_df["Month"].astype(str).str.strip() != ""].copy(
        deep=True
    )
    if working.empty:
        raise ValueError("at least one operating month is required")
    for column in ("Revenue (USD)", "Monthly Oil Production"):
        values = working[column]
        if values.isna().any() or values.astype(str).str.strip().eq("").any():
            raise ValueError(f"missing {column}")
        for value in values:
            if column == "Revenue (USD)":
                token = str(value).replace("$", "").replace(",", "").strip()
                _finite_number(token, column)
                _finite_number(_currency_to_float(value), column)
            else:
                _finite_number(to_numeric(value, errors="raise"), column)

    return working


def export_npv_sensitivity(cfg, revenue_df, destination, *, field_id, api12, rates):
    """Write one CSV row per rate, preserving caller order and input objects.

    CAPEX (USD) and OPEX (USD/bbl) must be explicit in economics.cost.
    Rates are annual effective fractions in (-1, 1]. Operating rows represent
    consecutive month ends in caller order; blank Month rows are summary rows.
    Revenue uses the API12 dollar/comma formatting convention, production bbl.
    Royalty is NOT_EVALUATED; values are after OPEX and before royalty.
    All validation and calculations finish before exclusive destination creation.
    The parent folder must exist. Returns the destination Path.
    """
    annual_rates = [_finite_number(rate, "rate") for rate in rates]
    if not annual_rates or any(not -1 < rate <= 1 for rate in annual_rates):
        raise ValueError("rates must be nonempty and greater than -1, at most 1")
    if len(set(annual_rates)) != len(annual_rates):
        raise ValueError("duplicate rates are not allowed")
    working = _validated_operating_rows(cfg, revenue_df, field_id, api12)

    analyzer = ProductionAPI12Analysis()
    rows = []
    for rate in annual_rates:
        rate_cfg = deepcopy(cfg)
        rate_cfg["economics"]["cost"]["discount_rate_annual"] = rate
        result = analyzer.calculate_npv_with_citations(
            rate_cfg, working.copy(deep=True), period="monthly"
        )
        rows.append(
            {
                "field_id": field_id,
                "api12": api12,
                "discount_rate_annual": rate,
                "rate_basis": "annual effective",
                "cashflow_period": "monthly",
                "timing_basis": "CAPEX at period 0; receipts at month ends",
                "currency": "USD",
                "npv_basis": "after OPEX and before royalty",
                "royalty_status": result["royalty_status"],
                "npv": _finite_number(result["npv"], "calculated NPV"),
            }
        )

    path = Path(destination)
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path


_CASHFLOW_FIELDS = (
    "field_id",
    "api12",
    "period",
    "month",
    "oil_bbl",
    "revenue_usd",
    "opex_usd",
    "capex_usd",
    "net_cashflow_usd",
    "discount_factor",
    "discounted_cashflow_usd",
    "cumulative_discounted_usd",
)


def export_monthly_cashflow(cfg, revenue_df, destination, *, field_id, api12, rate):
    """Write the monthly cash flow behind one API12 NPV, one CSV row per period.

    Same inputs and conventions as ``export_npv_sensitivity``: CAPEX (USD) at
    period 0, receipts at consecutive month ends in caller order, OPEX in
    USD/bbl, ``rate`` an annual effective fraction in (-1, 1] converted to a
    monthly rate by (1 + r) ** (1 / 12) - 1. Values are after OPEX and before
    royalty (NOT_EVALUATED). The last cumulative_discounted_usd equals the NPV
    the sensitivity export reports at the same rate. Revenue is read with the
    API12 dollar/comma convention. The destination must not exist and its
    parent folder must; nothing is written if validation fails.
    """
    annual_rate = _finite_number(rate, "rate")
    if not -1 < annual_rate <= 1:
        raise ValueError("rate must be greater than -1, at most 1")
    working = _validated_operating_rows(cfg, revenue_df, field_id, api12)
    costs = cfg["economics"]["cost"]
    capex = _finite_number(costs["CAPEX"], "CAPEX")
    opex_per_bbl = _finite_number(costs["OPEX"], "OPEX")
    monthly_rate = (1.0 + annual_rate) ** (1 / 12) - 1.0

    rows = []
    cumulative = -capex
    rows.append(
        {
            "period": 0,
            "month": "",
            "oil_bbl": 0.0,
            "revenue_usd": 0.0,
            "opex_usd": 0.0,
            "capex_usd": capex,
            "net_cashflow_usd": -capex,
            "discount_factor": 1.0,
            "discounted_cashflow_usd": -capex,
            "cumulative_discounted_usd": cumulative,
        }
    )
    for period, (_, record) in enumerate(working.iterrows(), start=1):
        oil = _finite_number(to_numeric(record["Monthly Oil Production"]), "oil")
        revenue = _finite_number(_currency_to_float(record["Revenue (USD)"]), "revenue")
        opex = oil * opex_per_bbl
        net = revenue - opex
        factor = 1.0 / (1.0 + monthly_rate) ** period
        cumulative += net * factor
        rows.append(
            {
                "period": period,
                "month": str(record["Month"]).strip(),
                "oil_bbl": oil,
                "revenue_usd": revenue,
                "opex_usd": opex,
                "capex_usd": 0.0,
                "net_cashflow_usd": net,
                "discount_factor": factor,
                "discounted_cashflow_usd": net * factor,
                "cumulative_discounted_usd": cumulative,
            }
        )
    _finite_number(cumulative, "calculated NPV")

    path = Path(destination)
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=_CASHFLOW_FIELDS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({"field_id": field_id, "api12": api12, **row})
    return path
