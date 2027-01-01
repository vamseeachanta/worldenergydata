"""Opt-in API12 monthly cash-flow export that reconciles to the scalar NPV.

Issue #46 (monthly cash-flow export from the NPV repository story). The rows
are the cash flows the FDAS NPV path discounts: CAPEX at period 0, then one
row per operating month, receipts at month ends. The discount factor uses the
monthly equivalent of the annual effective rate, (1 + r) ** (1 / 12) - 1, the
convention of ``fdas.core.financial.calculate_npv``. The cumulative present
value of the last row equals the NPV that path returns.
"""

import csv
import re
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from worldenergydata.bsee.analysis.npv_sensitivity_export import _finite_number
from worldenergydata.bsee.analysis.production_api12 import (
    ProductionAPI12Analysis,
    _revenue_inputs,
)

FIELDS = (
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
    "present_value_usd",
    "cumulative_present_value_usd",
)


def _validate_months(table):
    """Check calendar spacing before _revenue_inputs filters blank months."""
    months = table["Month"]
    # The API12 generator appends a subtotal with both of these cells blank.
    if (
        len(months)
        and not str(months.iloc[-1]).strip()
        and not str(table["Monthly Oil Production"].iloc[-1]).strip()
    ):
        months = months.iloc[:-1]

    previous = None
    for value in months:
        text = str(value).strip()
        if re.fullmatch(r"[0-9]{6}(?:\.0+)?", text):
            text = f"{text[:4]}-{text[4:6]}-01"
        elif re.fullmatch(r"[0-9]{4}-[0-9]{2}", text):
            text += "-01"
        try:
            date = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"invalid operating month: {value!r}") from exc
        current = date.year * 12 + date.month
        if previous is not None and current != previous + 1:
            raise ValueError("operating months must be consecutive and increasing")
        previous = current


def build_monthly_cashflow(cfg, revenue_df, *, field_id, api12):
    """Return (rows, summary) without writing anything or changing the inputs.

    CAPEX (USD), OPEX (USD/bbl) and discount_rate_annual (annual effective
    fraction, greater than -1) must be explicit in economics.cost. Revenue is
    gross oil revenue; royalty is NOT_EVALUATED and values are before royalty.
    """
    for label, value in (("field_id", field_id), ("api12", api12)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{label} must be a nonempty string")
    try:
        costs = cfg["economics"]["cost"]
        capex = _finite_number(costs["CAPEX"], "CAPEX")
        opex = _finite_number(costs["OPEX"], "OPEX")
        rate = _finite_number(costs["discount_rate_annual"], "discount_rate_annual")
    except (KeyError, TypeError) as exc:
        raise ValueError(
            "explicit economics.cost CAPEX, OPEX and discount_rate_annual are required"
        ) from exc
    if not rate > -1:
        raise ValueError("discount_rate_annual must be greater than -1")

    _validate_months(revenue_df)
    working = _revenue_inputs(revenue_df.copy(deep=True))
    monthly_rate = (1.0 + rate) ** (1 / 12) - 1.0

    rows = []
    cumulative = -capex
    rows.append(
        {
            "field_id": field_id,
            "api12": api12,
            "period": 0,
            "month": "",
            "oil_bbl": 0.0,
            "revenue_usd": 0.0,
            "opex_usd": 0.0,
            "capex_usd": capex,
            "net_cashflow_usd": -capex,
            "discount_factor": 1.0,
            "present_value_usd": -capex,
            "cumulative_present_value_usd": cumulative,
        }
    )
    for period, (_, row) in enumerate(working.iterrows(), start=1):
        oil = float(row["Monthly Oil Production"])
        revenue = float(row["Revenue (USD)"])
        opex_usd = oil * opex
        net = revenue - opex_usd
        factor = 1.0 / (1.0 + monthly_rate) ** period
        present = net * factor
        cumulative += present
        rows.append(
            {
                "field_id": field_id,
                "api12": api12,
                "period": period,
                "month": str(row["Month"]).strip(),
                "oil_bbl": oil,
                "revenue_usd": revenue,
                "opex_usd": opex_usd,
                "capex_usd": 0.0,
                "net_cashflow_usd": net,
                "discount_factor": factor,
                "present_value_usd": present,
                "cumulative_present_value_usd": cumulative,
            }
        )

    npv = ProductionAPI12Analysis().calculate_npv(deepcopy(cfg), working.copy())
    npv = _finite_number(npv, "calculated NPV")
    tolerance = 1e-9 * max(1.0, abs(npv), capex)
    if abs(cumulative - npv) > tolerance:
        raise ValueError(
            f"cash-flow rows ({cumulative}) do not reconcile to the NPV ({npv})"
        )
    summary = {
        "field_id": field_id,
        "api12": api12,
        "discount_rate_annual": rate,
        "rate_basis": "annual effective",
        "cashflow_period": "monthly",
        "timing_basis": "CAPEX at period 0; receipts at month ends",
        "currency": "USD",
        "npv_basis": "after OPEX and before royalty",
        "royalty_status": "NOT_EVALUATED",
        "operating_months": len(rows) - 1,
        "npv": npv,
    }
    return rows, summary


def export_monthly_cashflow(cfg, revenue_df, destination, *, field_id, api12):
    """Write the monthly cash-flow CSV; return (Path, summary).

    Everything is validated and reconciled before the destination is created.
    The destination must not exist and its parent folder must exist.
    """
    rows, summary = build_monthly_cashflow(
        cfg, revenue_df, field_id=field_id, api12=api12
    )
    path = Path(destination)
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path, summary
