"""Contracts for the MCP-ready ``cost_escalation_factor`` tool (issue 2378)."""

import datetime
import hashlib
import importlib.util
import json
import math
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.cost.escalation import CostEscalator
from worldenergydata.cost.escalation_mcp import (
    HELD_COVERAGE,
    LICENCE,
    MCP_INPUT_SCHEMA,
    TOOL_VERSION,
    McpInputError,
    coverage,
    mcp_tool,
    public_rows,
)
from worldenergydata.cost.timeseries.dataset import read_timeseries_csv

ROOT = Path(__file__).resolve().parents[3]
DATASET = ROOT / "data/modules/cost/curated/cost_component_timeseries.csv"
FIXTURE = ROOT / "tests/fixtures/mcp/cost_escalation_factor.json"
SCRIPT = ROOT / "scripts/mcp/build_cost_escalation_snapshot.py"
FIRST, LAST = HELD_COVERAGE


def call(base, target, amount=1.0):
    return mcp_tool({"amount_usd": amount, "base_year": base, "target_year": target})


def load_script():
    spec = importlib.util.spec_from_file_location("build_snapshot", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_held_coverage_matches_data():
    assert coverage(public_rows(DATASET)[1]) == HELD_COVERAGE
    for field in ("base_year", "target_year"):
        spec = MCP_INPUT_SCHEMA["properties"][field]
        assert (spec["minimum"], spec["maximum"]) == HELD_COVERAGE
        assert f"{FIRST}-{LAST}" in spec["description"]


def test_schema_has_units_and_validates_fixture_input():
    descriptions = [p["description"] for p in MCP_INPUT_SCHEMA["properties"].values()]
    assert "USD" in descriptions[0]
    assert all("(yr)" in text for text in descriptions[1:])
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator.check_schema(MCP_INPUT_SCHEMA)
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    jsonschema.validate(fixture["input"], MCP_INPUT_SCHEMA)


@pytest.mark.parametrize("year", [FIRST, 2010, LAST])
def test_same_year_factor_is_one(year):
    result = call(year, year, 123.0)
    assert result["factor"] == 1.0
    assert result["amount_usd"] == 123.0


@pytest.mark.parametrize(
    "a,b", [(FIRST, LAST), (2010, 2020), (2015, 2016), (2008, 2003)]
)
def test_factor_is_reciprocal(a, b):
    assert abs(call(a, b)["factor"] * call(b, a)["factor"] - 1) <= 1e-12


def test_target_reference_year_equals_public_module_factor():
    escalator = CostEscalator(read_timeseries_csv(DATASET))
    expected = escalator.factor(2010, LAST, public_only=True).factor
    assert call(2010, LAST)["factor"] == expected


@pytest.mark.parametrize("field", ["base_year", "target_year"])
@pytest.mark.parametrize("year", [FIRST - 1, LAST + 1])
def test_out_of_coverage_year_refused_with_range(field, year):
    payload = {"amount_usd": 1.0, "base_year": 2010, "target_year": 2010, field: year}
    with pytest.raises(McpInputError, match=f"{FIRST}-{LAST}") as error:
        mcp_tool(payload)
    assert error.value.field == field
    assert field in str(error.value)


@pytest.mark.parametrize(
    "amount", [-0.01, 1e12 + 1, math.nan, math.inf, "100", True, None]
)
def test_bad_amount_refused_with_field_name(amount):
    with pytest.raises(McpInputError, match="amount_usd"):
        mcp_tool({"amount_usd": amount, "base_year": 2010, "target_year": 2020})


@pytest.mark.parametrize(
    "payload,field",
    [
        ({"amount_usd": 1, "base_year": 2010}, "target_year"),
        ({"amount_usd": 1, "base_year": 2010.0, "target_year": 2020}, "base_year"),
        ({"amount_usd": 1, "base_year": "2010", "target_year": 2020}, "base_year"),
        ({"amount_usd": 1, "base_year": 2010, "target_year": True}, "target_year"),
        ({"amount_usd": 1, "base_year": 2010, "target_year": 2020, "x": 1}, "x"),
        ([1, 2], "payload"),
    ],
)
def test_malformed_payload_refused_with_field_name(payload, field):
    with pytest.raises(McpInputError) as error:
        mcp_tool(payload)
    assert error.value.field == field


@pytest.mark.parametrize("kind", [np.int64, np.int32, np.uint32])
def test_numpy_integer_inputs_match_plain_int(kind):
    # Issue 2654: NumPy integers were refused where the same int passed.
    plain = call(2010, 2020, 1_000_000)
    result = call(kind(2010), kind(2020), kind(1_000_000))
    assert result == plain
    assert type(result["input"]["base_year"]) is int
    json.dumps(result, allow_nan=False)


def test_numpy_float_amount_matches_plain_float():
    assert call(2010, 2020, np.float32(1.5e6)) == call(2010, 2020, 1.5e6)


@pytest.mark.parametrize(
    "amount",
    [
        np.bool_(True),
        np.float64("nan"),
        np.timedelta64(5, "D"),
        np.datetime64("2020-01-01"),
        np.complex128(1),
        1j,
        np.ma.masked,
        datetime.timedelta(days=1),
        np.timedelta64(5, "ns"),
        pytest.param(Fraction(10**400), id="fraction-1e400"),
        pytest.param(10**400, id="int-1e400"),
    ],
)
def test_unusual_amount_refused_with_field_name(amount):
    with pytest.raises(McpInputError) as error:
        mcp_tool({"amount_usd": amount, "base_year": 2010, "target_year": 2020})
    assert error.value.field == "amount_usd"


@pytest.mark.parametrize("field", ["base_year", "target_year"])
@pytest.mark.parametrize(
    "year",
    [
        np.bool_(True),
        np.timedelta64(2015, "ns"),
        np.timedelta64("NaT", "ns"),
        np.float64(2015.0),
        np.float64("nan"),
        np.datetime64("2015"),
        complex(2015),
        np.ma.masked,
        None,
        datetime.date(2015, 1, 1),
    ],
)
def test_unusual_year_refused_with_field_name(field, year):
    payload = {"amount_usd": 1.0, "base_year": 2010, "target_year": 2020, field: year}
    with pytest.raises(McpInputError) as error:
        mcp_tool(payload)
    assert error.value.field == field


def test_amount_bounds_are_inclusive():
    assert call(2010, 2020, 0)["amount_usd"] == 0
    assert call(2010, 2010, 1e12)["amount_usd"] == 1e12


def test_output_shape_source_and_no_ucci():
    result = call(2010, 2020, 1e6)
    assert result["amount_usd"] == pytest.approx(1e6 * result["factor"])
    assert result["public_only"] is True
    assert result["extrapolated"] is False
    assert result["tool_version"] == TOOL_VERSION
    assert result["years_used"] == [2010, 2020, LAST]
    assert {s["series_id"] for s in result["source"]["series"]} == {
        "PCU333132333132",
        "PCU213111213111",
    }
    assert result["source"]["licence"] == LICENCE
    for series in result["source"]["series"]:
        assert series["url"].startswith("https://fred.stlouisfed.org/series/")
        assert series["retrieval_dates"] and all(series["retrieval_dates"])
    assert "ucci" not in json.dumps(result).lower().replace("ucci_endpoint", "")


def test_deterministic():
    first = json.dumps(call(1999, 2024, 5e8), sort_keys=True)
    assert all(
        json.dumps(call(1999, 2024, 5e8), sort_keys=True) == first for _ in range(3)
    )


def test_fixture_still_matches_real_function():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(fixture) == {"tool", "input", "expected_output"}
    assert fixture["tool"] == "cost_escalation_factor"
    assert mcp_tool(fixture["input"]) == fixture["expected_output"]


def test_snapshot_is_public_only_and_gives_same_result(tmp_path):
    script = load_script()
    csv_path, sidecar_path = script.build_snapshot(DATASET, tmp_path)
    text = csv_path.read_text(encoding="utf-8")
    assert "ucci" not in text.lower()
    header, rows = public_rows(csv_path)
    assert {row["COMPONENT"] for row in rows} == {
        "index_ppi_machinery",
        "index_ppi_drilling",
    }
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))

    assert sidecar["csv_sha256"] == hashlib.sha256(csv_path.read_bytes()).hexdigest()
    assert sidecar["rows"] == len(rows)
    assert sidecar["licence"] == LICENCE
    assert sidecar["coverage"] == {"first_year": FIRST, "last_year": LAST}
    assert all(s["url"] and s["retrieval_dates"] for s in sidecar["series"])
    assert "ucci" not in sidecar_path.read_text(encoding="utf-8").lower()
    payload = {"amount_usd": 2.5e7, "base_year": 2005, "target_year": 2019}
    assert mcp_tool(payload, data_path=csv_path) == mcp_tool(payload)
    # Rebuilding is byte-identical (deterministic, no timestamp).
    again = script.build_snapshot(DATASET, tmp_path / "again")
    assert again[0].read_bytes() == csv_path.read_bytes()
    assert again[1].read_bytes() == sidecar_path.read_bytes()


def test_fixture_regeneration_is_identical(tmp_path):
    script = load_script()
    written = script.build_fixture(DATASET, tmp_path / "fixture.json")
    assert written.read_bytes() == FIXTURE.read_bytes()
