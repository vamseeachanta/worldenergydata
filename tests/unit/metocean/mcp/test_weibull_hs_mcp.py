"""metocean_weibull_hs MCP tool (issue 2383)."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.metocean.ndbc_analysis import (
    WEIBULL_HS_INPUT_SCHEMA,
    fit_weibull_hs,
    mcp_tool,
    weibull_hs_at_exceedance,
)

ROOT = Path(__file__).resolve().parents[4]
CASES = ROOT / "tests/fixtures/mcp/metocean_weibull_hs.json"
SEED = 20261219


def _samples(n=5000, shape=1.5, scale=2.0):
    # numpy's weibull draws standard Weibull(shape); times scale gives scale in m.
    return (scale * np.random.default_rng(SEED).weibull(shape, n)).tolist()


def test_two_parameter_fit_recovers_shape_and_scale_within_3_percent():
    result = mcp_tool({"hs_m": _samples(), "n_params": 2})
    assert result["shape"] == pytest.approx(1.5, rel=0.03)
    assert result["scale_m"] == pytest.approx(2.0, rel=0.03)
    assert result["location_m"] == 0.0
    assert result["n_samples"] == 5000
    assert result["version"] == "1.0.0"
    assert "SciPy" in result["source"]["library"]


def test_three_parameter_fit_recovers_a_shifted_sample():
    hs = [h + 0.5 for h in _samples()]
    result = mcp_tool({"hs_m": hs, "n_params": 3})
    assert result["shape"] == pytest.approx(1.5, rel=0.05)
    assert result["scale_m"] == pytest.approx(2.0, rel=0.05)
    assert result["location_m"] == pytest.approx(0.5, abs=0.05)
    assert result["location_m"] < min(hs)


def test_hs_at_exceedance_is_the_weibull_inverse_survival():
    result = mcp_tool(
        {"hs_m": _samples(), "n_params": 2, "exceedance_probabilities": [0.5, 0.01]}
    )
    k, lam = result["shape"], result["scale_m"]
    # Hand formula: P(Hs > h) = exp(-(h / scale) ** shape)  =>  h = scale (-ln p)^(1/k)
    for row in result["hs_at_exceedance"]:
        p = row["probability"]
        assert row["hs_m"] == pytest.approx(lam * (-math.log(p)) ** (1 / k), rel=1e-12)
        assert math.exp(-((row["hs_m"] / lam) ** k)) == pytest.approx(p, rel=1e-9)
    median, rare = (r["hs_m"] for r in result["hs_at_exceedance"])
    assert rare > median


def test_tool_matches_the_function():
    hs = _samples(300)
    fit = fit_weibull_hs(hs, n_params=2)
    result = mcp_tool({"hs_m": hs, "n_params": 2, "exceedance_probabilities": [0.1]})
    assert (result["shape"], result["scale_m"]) == (fit["shape"], fit["scale"])
    assert result["hs_at_exceedance"][0]["hs_m"] == weibull_hs_at_exceedance(fit, 0.1)


@pytest.mark.parametrize(
    "change,field",
    [
        ({"hs_m": [1.0] * 29 + [0.0]}, "hs_m[29]"),
        ({"hs_m": [1.0] * 10 + [-0.5] + [1.0] * 19}, "hs_m[10]"),
        ({"hs_m": [1.0] * 29}, "hs_m"),
        ({"hs_m": [1.0] * 29 + ["2"]}, "hs_m[29]"),
        ({"hs_m": [1.0] * 29 + [True]}, "hs_m[29]"),
        ({"hs_m": [1.0] * 29 + [float("nan")]}, "hs_m[29]"),
        ({"hs_m": "1,2,3"}, "hs_m"),
        ({"n_params": 4}, "n_params"),
        ({"n_params": True}, "n_params"),
        ({"exceedance_probabilities": [0.1, 1.0]}, "exceedance_probabilities[1]"),
        ({"exceedance_probabilities": [0.0]}, "exceedance_probabilities[0]"),
        ({"exceedance_probabilities": 0.1}, "exceedance_probabilities"),
        ({"units": "ft"}, "units"),
    ],
)
def test_bad_input_is_refused_by_field_never_clipped(change, field):
    payload = {"hs_m": [1.0 + 0.01 * i for i in range(30)], "n_params": 2}
    payload.update(change)
    result = mcp_tool(payload)
    assert result["error"]["field"] == field, result
    assert "shape" not in result


def test_missing_fields_and_non_object_are_refused():
    assert mcp_tool({"n_params": 2})["error"]["field"] == "hs_m"
    assert mcp_tool({"hs_m": _samples(30)})["error"]["field"] == "n_params"
    assert mcp_tool([1, 2])["error"]["field"] == "payload"


def test_validator_agrees_with_json_schema():
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(WEIBULL_HS_INPUT_SCHEMA)
    good = [1.0 + 0.01 * i for i in range(30)]
    payloads = [
        {"hs_m": good, "n_params": 2},
        {"hs_m": good, "n_params": 3, "exceedance_probabilities": [0.5]},
        {"hs_m": good[:29], "n_params": 2},
        {"hs_m": good[:29] + [0], "n_params": 2},
        {"hs_m": good, "n_params": 1},
        {"hs_m": good, "n_params": 2, "exceedance_probabilities": [1]},
        {"hs_m": good, "n_params": 2, "x": 1},
        {"hs_m": good},
    ]
    for payload in payloads:
        refused = "error" in mcp_tool(payload)
        assert validator.is_valid(payload) != refused, payload


def test_parity_cases_match_the_tool():
    fixture = json.loads(CASES.read_text(encoding="utf-8"))
    for case in fixture["cases"]:
        result = mcp_tool(case["input"])
        expected = case["expected"]
        if "error" in expected:
            assert result["error"] == expected["error"], case["name"]
            continue
        for key in ("shape", "scale_m", "location_m"):
            assert result[key] == pytest.approx(expected[key], rel=1e-6), case["name"]
        for got, want in zip(result["hs_at_exceedance"], expected["hs_at_exceedance"]):
            assert got["hs_m"] == pytest.approx(want["hs_m"], rel=1e-6), case["name"]
