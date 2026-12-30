"""MCP adapter for ``fdas_cashflow_metrics`` (#2376).

JSON in, JSON out wrapper around
:func:`worldenergydata.fdas.core.financial.calculate_all_metrics`. Inputs are
checked against :data:`INPUT_SCHEMA`; out-of-range input is refused with the
field name and is never clipped. The tool needs no data.

Conventions of the wrapped function, stated here and in every result:

- NPV is referred to the date of the first cash flow: the value at t = 0 is not
  discounted and the value at index t is divided by ``(1 + r) ** t``, where r is
  the period rate (numpy-financial 1.0.0 ``npv`` convention, cited in
  ``worldenergydata.common.finance``). This convention is not changed here
  (that is #900).
- The annual discount rate is converted to the period rate by
  ``(1 + r_annual) ** (1 / 12) - 1`` for monthly cash flows.
- MIRR uses the discount rate as both finance and reinvestment rate. Annual
  streams retain all years. Monthly streams trim leading and trailing zeros.
- A stream that changes sign more than once can have several IRRs. The only one at
  or above zero is returned and ``warnings`` gives the others; without exactly one,
  IRR is ``null`` and ``undefined`` lists the rates per period (#2419).
- Payback is the first whole period at which the cumulative cash flow, after
  being below zero, is zero or more; it is not interpolated within a period. With
  no investment (cumulative never below zero) it is null and not applicable. When
  the cumulative falls below zero again later, ``warnings`` says so (PRO-142).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .financial import calculate_all_metrics

TOOL_NAME = "fdas_cashflow_metrics"
TOOL_VERSION = "1.1.0"
FUNCTION = "worldenergydata.fdas.core.financial.calculate_all_metrics"
FUNCTION_ADDRESS = (
    "https://github.com/vamseeachanta/worldenergydata/blob/main/packages/"
    "worldenergydata-fdas/src/worldenergydata/fdas/core/financial.py"
)

MIN_CASHFLOWS = 2
MAX_CASHFLOWS = 1200
# Input guard, not a data value: keeps every intermediate sum finite.
MAX_ABS_CASHFLOW_USD = 1.0e13

INPUT_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": TOOL_NAME,
    "type": "object",
    "additionalProperties": False,
    "required": ["cashflows", "discount_rate_annual", "period"],
    "properties": {
        "cashflows": {
            "type": "array",
            "minItems": MIN_CASHFLOWS,
            "maxItems": MAX_CASHFLOWS,
            "items": {
                "type": "number",
                "minimum": -MAX_ABS_CASHFLOW_USD,
                "maximum": MAX_ABS_CASHFLOW_USD,
            },
            "description": (
                "Net cash flow of each period [USD per period]; the first value is "
                "at the start (t = 0), each later value at the end of its period"
            ),
        },
        "discount_rate_annual": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
            "description": "Discount rate [fraction per year], e.g. 0.10 for 10 %",
        },
        "period": {
            "enum": ["monthly", "annual"],
            "description": "Interval between cash flows [-]: 'monthly' or 'annual'",
        },
    },
}

OUTPUT_FIELDS = (
    "npv_usd",
    "irr_per_period",
    "irr_per_year",
    "mirr_per_year",
    "payback_periods",
    "payback_years",
)


class ToolInputError(ValueError):
    """The payload is refused; ``field`` names the offending input."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate(payload: Any) -> tuple[list[float], float, str]:
    if not isinstance(payload, dict):
        raise ToolInputError("payload", "must be a JSON object")
    allowed = set(INPUT_SCHEMA["properties"])
    for key in payload:
        if key not in allowed:
            raise ToolInputError(str(key), "is not an input of this tool")
    for key in INPUT_SCHEMA["required"]:
        if key not in payload:
            raise ToolInputError(key, "is required")

    cashflows = payload["cashflows"]
    if not isinstance(cashflows, list):
        raise ToolInputError("cashflows", "must be a list of numbers")
    if not MIN_CASHFLOWS <= len(cashflows) <= MAX_CASHFLOWS:
        raise ToolInputError(
            "cashflows",
            f"must hold {MIN_CASHFLOWS} to {MAX_CASHFLOWS} values, got {len(cashflows)}",
        )
    for index, value in enumerate(cashflows):
        if not _is_number(value) or not math.isfinite(value):
            raise ToolInputError(f"cashflows[{index}]", "must be a finite number")
        if abs(value) > MAX_ABS_CASHFLOW_USD:
            raise ToolInputError(
                f"cashflows[{index}]",
                f"magnitude exceeds {MAX_ABS_CASHFLOW_USD:g} USD",
            )

    rate = payload["discount_rate_annual"]
    if not _is_number(rate) or not math.isfinite(rate):
        raise ToolInputError("discount_rate_annual", "must be a finite number")
    if not 0.0 <= rate <= 1.0:
        raise ToolInputError("discount_rate_annual", "must be from 0 to 1 per year")

    period = payload["period"]
    if period not in INPUT_SCHEMA["properties"]["period"]["enum"]:
        raise ToolInputError("period", "must be 'monthly' or 'annual'")

    return [float(v) for v in cashflows], float(rate), period


def _finite_or_none(value: Any) -> float | None:
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def mcp_tool(payload: dict) -> dict:
    """Return NPV, IRR, MIRR and payback of a cash-flow stream as JSON.

    Raises :class:`ToolInputError` naming the field when the payload is refused.
    A metric that is undefined for the stream (for example IRR of a stream
    without both signs, or a payback that is never reached) is ``null`` and its
    reason is listed under ``undefined``.
    """
    cashflows, rate, period = _validate(payload)
    metrics = calculate_all_metrics(np.asarray(cashflows), rate, period)

    periods_per_year = 12 if period == "monthly" else 1
    result: dict[str, Any] = {
        "npv_usd": _finite_or_none(metrics.get("npv")),
        "irr_per_period": _finite_or_none(metrics.get("irr_period")),
        "irr_per_year": _finite_or_none(metrics.get("irr_annual")),
        "mirr_per_year": _finite_or_none(metrics.get("mirr_annual")),
        "payback_periods": None,
        "payback_years": None,
    }
    undefined: dict[str, str] = {}

    payback_years = metrics.get("payback_years")
    if payback_years is not None and math.isfinite(payback_years):
        result["payback_periods"] = int(metrics["payback_periods"])
        result["payback_years"] = float(payback_years)
    else:
        undefined["payback_periods"] = (
            metrics.get("payback_note")
            if metrics.get("payback_status") == "not_applicable"
            else "cumulative cash flow never reaches zero"
        )
        undefined["payback_years"] = undefined["payback_periods"]

    if result["irr_per_period"] is None:
        undefined["irr_per_period"] = metrics.get(
            "irr_error", "IRR is not defined for this stream"
        )
        undefined["irr_per_year"] = undefined["irr_per_period"]
    if result["mirr_per_year"] is None:
        undefined["mirr_per_year"] = metrics.get(
            "mirr_error", "MIRR needs at least one positive and one negative cash flow"
        )
    if result["npv_usd"] is None:
        undefined["npv_usd"] = metrics.get("npv_error", "NPV is not finite")

    warnings = []
    others = metrics.get("irr_other_annual") or []
    if others:
        listed = ", ".join(f"{rate:.4%}" for rate in others)
        warnings.append(
            "The cash flow changes sign more than once, so another rate also gives a "
            f"zero NPV: {listed} per year. The IRR reported is the only one at or "
            "above zero. Judge the project on NPV or MIRR."
        )
    if metrics.get("payback_falls_below_zero_again_at") is not None:
        warnings.append(f"Payback: {metrics['payback_note']}.")

    return {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "function": FUNCTION,
        "inputs": {
            "cashflows": cashflows,
            "discount_rate_annual": rate,
            "period": period,
        },
        "result": result,
        "undefined": undefined,
        "warnings": warnings,
        "units": {
            "npv_usd": "USD at the date of the first cash flow",
            "irr_per_period": "fraction per period",
            "irr_per_year": "fraction per year",
            "mirr_per_year": "fraction per year",
            "payback_periods": "periods",
            "payback_years": "years",
        },
        "conventions": {
            "npv_reference_date": (
                "first cash flow (t = 0, undiscounted); value at index t "
                "divided by (1 + period rate) ** t"
            ),
            "period_rate": (
                "(1 + discount_rate_annual) ** (1 / 12) - 1"
                if periods_per_year == 12
                else "discount_rate_annual"
            ),
            "mirr": (
                "Finance and reinvestment rates equal the discount rate. "
                + (
                    "Leading and trailing zero months are trimmed."
                    if periods_per_year == 12
                    else "All years count, including zero cash flows."
                )
            ),
            "irr": (
                "the only rate at or above zero when several give a zero NPV; "
                "null when that is not unique"
            ),
            "payback": (
                "first whole period at which the cumulative cash flow, after "
                "being below zero, is >= 0; null (not applicable) with no investment"
            ),
        },
        "source": {
            "address": FUNCTION_ADDRESS,
            "retrieval_date": None,
            "data": "none; method only",
            "method_reference": (
                "numpy-financial 1.0.0 npv and irr roots; Excel MIRR definition"
            ),
            "licence": "MIT (code)",
        },
    }
