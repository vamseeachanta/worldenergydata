"""Tests for the fdas_cashflow_metrics MCP adapter (#2376).

Expected values come from ``tests/fixtures/mcp/fdas_cashflow_metrics.json``,
whose cases are closed-form hand formulas (comparator class: closed-form).
"""

import json
import math
from pathlib import Path

import jsonschema
import pytest

from worldenergydata.fdas.core.cashflow_mcp import (
    INPUT_SCHEMA,
    OUTPUT_FIELDS,
    TOOL_NAME,
    ToolInputError,
    mcp_tool,
)

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "mcp" / f"{TOOL_NAME}.json"
DOC = json.loads(FIXTURE.read_text(encoding="utf-8"))
TOL = DOC["tolerance"]


def _close(actual, expected):
    if expected is None:
        return actual is None
    if actual is None:
        return False
    return abs(actual - expected) <= max(
        TOL["abs"], TOL["rel"] * max(abs(actual), abs(expected))
    )


def test_fixture_names_tool_and_comparator():
    assert DOC["tool"] == TOOL_NAME
    assert DOC["comparator"] == "closed-form"
    assert len(DOC["cases"]) >= 3


@pytest.mark.parametrize("case", DOC["cases"], ids=lambda c: c["name"])
def test_case_matches_closed_form(case):
    jsonschema.validate(case["input"], INPUT_SCHEMA)
    out = mcp_tool(case["input"])
    assert set(out["result"]) == set(OUTPUT_FIELDS)
    for field, expected in case["expected"].items():
        assert _close(out["result"][field], expected), (
            field,
            out["result"][field],
            expected,
        )


def test_annual_mirr_counts_leading_and_trailing_zero_years():
    out = mcp_tool(
        {
            "cashflows": [0, -100, 120, 0],
            "discount_rate_annual": 0.10,
            "period": "annual",
        }
    )
    expected = (120 * 1.1 / (100 / 1.1)) ** (1 / 3) - 1
    assert out["result"]["mirr_per_year"] == pytest.approx(expected)
    assert "trimmed" not in out["conventions"]["mirr"]


def test_issue_case_npv_zero_and_mirr_not_compounded_twice():
    out = mcp_tool(
        {"cashflows": [-1000, 1100], "discount_rate_annual": 0.10, "period": "annual"}
    )["result"]
    assert abs(out["npv_usd"]) <= 1e-9
    # Before #2373 the annual MIRR came back as 1.1**12 - 1 = 2.138.
    assert out["mirr_per_year"] == pytest.approx(0.10, abs=1e-12)
    assert out["payback_years"] == 1.0


@pytest.mark.parametrize("refusal", DOC["refused"], ids=lambda r: r["field"])
def test_refused_input_names_field(refusal):
    with pytest.raises(ToolInputError) as excinfo:
        mcp_tool(refusal["input"])
    assert excinfo.value.field == refusal["field"]
    assert refusal["field"] in str(excinfo.value)


@pytest.mark.parametrize("refusal", DOC["refused"], ids=lambda r: r["field"])
def test_schema_also_refuses(refusal):
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(refusal["input"], INPUT_SCHEMA)


def test_schema_is_valid_and_every_field_states_units():
    jsonschema.Draft202012Validator.check_schema(INPUT_SCHEMA)
    for name, spec in INPUT_SCHEMA["properties"].items():
        assert "[" in spec["description"] and "]" in spec["description"], name


def test_length_limit_refused_not_clipped():
    payload = {
        "cashflows": [-1.0] + [0.01] * 1200,
        "discount_rate_annual": 0.1,
        "period": "monthly",
    }
    with pytest.raises(ToolInputError) as excinfo:
        mcp_tool(payload)
    assert excinfo.value.field == "cashflows"


def test_non_finite_refused():
    with pytest.raises(ToolInputError) as excinfo:
        mcp_tool(
            {
                "cashflows": [-1000, math.inf],
                "discount_rate_annual": 0.1,
                "period": "annual",
            }
        )
    assert excinfo.value.field == "cashflows[1]"


def test_result_carries_source_version_and_is_json():
    out = mcp_tool(
        {"cashflows": [-1000, 1100], "discount_rate_annual": 0.10, "period": "annual"}
    )
    assert out["tool"] == TOOL_NAME
    assert out["version"]
    source = out["source"]
    assert source["address"].startswith("https://github.com/")
    assert "retrieval_date" in source
    assert source["licence"]
    assert "t = 0" in out["conventions"]["npv_reference_date"]
    # Strict JSON: no NaN or Infinity anywhere.
    json.dumps(out, allow_nan=False)


def test_single_sign_stream_reports_undefined_not_nan():
    out = mcp_tool(
        {"cashflows": [-1000, -100], "discount_rate_annual": 0.10, "period": "annual"}
    )
    json.dumps(out, allow_nan=False)
    assert out["result"]["irr_per_period"] is None
    assert out["result"]["mirr_per_year"] is None
    assert out["result"]["payback_years"] is None
    assert {"irr_per_period", "mirr_per_year", "payback_years"} <= set(out["undefined"])


@pytest.mark.slow
def test_long_annual_stream_at_full_rate_does_not_overflow():
    """Codex review on #2387: 2.0 ** 1198 overflows a float.

    -1000 at t = 0, +1000 at t = 1 and +1000 at t = 1199, at 100 %/yr.
    FV+ = 1000 * 2 ** 1198 + 1000; PV- = 1000; n = 1199, so
    MIRR = exp((1198 ln 2 + ln(1 + 2 ** -1198)) / 1199) - 1, about 0.998844.
    """
    cashflows = [-1000, 1000] + [0] * 1197 + [1000]
    out = mcp_tool(
        {"cashflows": cashflows, "discount_rate_annual": 1.0, "period": "annual"}
    )
    expected = math.expm1(1198 * math.log(2.0) / 1199)
    assert out["result"]["mirr_per_year"] == pytest.approx(expected, rel=1e-12)
    assert "mirr_per_year" not in out["undefined"]
    json.dumps(out, allow_nan=False)


def test_other_rate_is_reported_as_a_warning():
    """-100, +230, -120 has rates of 50 % and -20 % per year (#2419)."""
    payload = {"cashflows": [-100, 230, -120], "discount_rate_annual": 0.1}
    (warning,) = mcp_tool({**payload, "period": "annual"})["warnings"]
    assert "-20.0000%" in warning
    payload["cashflows"] = [-100, 110]
    assert mcp_tool({**payload, "period": "annual"})["warnings"] == []


def test_several_rates_above_zero_leave_irr_undefined():
    out = mcp_tool(
        {
            "cashflows": [-100, 230, -132],
            "discount_rate_annual": 0.1,
            "period": "annual",
        }
    )
    assert out["result"]["irr_per_year"] is None
    assert "not unique; rates per period: 0.1, 0.2" in out["undefined"]["irr_per_year"]
    assert out["result"]["npv_usd"] is not None
