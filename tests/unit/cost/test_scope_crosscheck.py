"""Scope cross-check against held unit-rate, register and OPEX ranges (#1900).

The reference data is a frozen sample under ``fixtures/scope_crosscheck``: a copy
of ``unit_rates.csv`` and the ``subsea_tieback`` rows of the four register
tranches as they stood on main in December 2026, plus synthetic OPEX rows. The
cost index table is the curated one, so restated values are checked against the
escalator rather than pinned.
"""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.cost import scope_crosscheck as xc
from worldenergydata.cost.escalation import TARGET_YEAR

REPO = Path(__file__).resolve().parents[3]
FIXTURES = Path(__file__).parent / "fixtures" / "scope_crosscheck"
EXAMPLE = REPO / "examples" / "cost_crosscheck_invented_scope.json"


@pytest.fixture(scope="module")
def reference():
    return xc.load_reference(
        REPO,
        rates_path=FIXTURES / "unit_rates_sample.csv",
        register_root=FIXTURES,
        opex_path=FIXTURES / "field_opex_synthetic.csv",
    )


@pytest.fixture(scope="module")
def demo(reference):
    return xc.cross_check(json.loads(EXAMPLE.read_text()), reference)


def element(result, key):
    return next(e for e in result["elements"] if e["element"] == key)


def check(result, key):
    return next(c for c in result["quantity_checks"] if c["quantity"] == key)


def test_fixture_datasets_load(reference):
    assert {k: v["status"] for k, v in reference.datasets.items()} == {
        "unit_rates": "loaded",
        "sanctioned_register": "loaded",
        "field_opex": "loaded",
        "cost_indices": "loaded",
    }
    for status in reference.datasets.values():
        assert all(not key.startswith("/") for key in status["files"])


def test_demo_summary(demo):
    assert demo["summary"] == {
        # OPEX has a range here only because the fixture holds synthetic rows.
        "with_range": ["surf_km", "trees", "project_capex", "opex_per_boe"],
        "no_reference_range": ["manifolds", "umbilical_km", "risers"],
        "quantities_with_range": [
            "wells",
            "manifolds",
            "surf_km",
            "umbilical_km",
            "tieback_km",
        ],
        "quantities_without_range": ["trees", "risers"],
    }
    assert demo["scope"]["invented"] is True
    assert demo["money_basis"]["money_year"] == TARGET_YEAR


def test_every_range_carries_its_source_rows(demo):
    for item in demo["elements"] + demo["quantity_checks"]:
        if item["status"] == xc.RANGE:
            assert item["source_rows"], item
            assert item["range"]["n_rows"] == len(item["source_rows"])
            for row in item["source_rows"]:
                assert row["source_url"].startswith("https://")
                assert row["id"]
        else:
            assert item["status"] == xc.NO_RANGE
            assert item["range"] is None
            assert item["reason"]


def test_surf_rate_rows_are_the_epci_line_rows(demo, reference):
    surf = element(demo, "surf_km")
    ids = [r["id"] for r in surf["source_rows"]]
    assert ids == [
        "inst-sakarya-subsea7-2023",
        "inst-qatargas-mcdermott-2023",
        "inst-granmorgu-saipem-2024",
        "inst-kaombo-technip-heerema-2014",
        "inst-zinia2-subsea7-2018",
        "inst-barossa-subsea7-2020",
        "inst-mariner-subsea7-2013",
        "inst-culzean-subsea7-2015",
        "inst-bacalhau-subsea7-2021",
        "inst-payara-saipem-2019",
    ]
    # The integrated SPS+SURF award is a different scope and stays out.
    assert "inst-sangomar-sia-2020" not in ids
    assert surf["range"]["unit"] == f"USD_MM_{TARGET_YEAR}/km"
    assert surf["range"]["n_sources"] == 10


def test_rows_are_restated_with_the_escalator(demo, reference):
    surf = element(demo, "surf_km")
    granmorgu = next(
        r for r in surf["source_rows"] if r["id"] == "inst-granmorgu-saipem-2024"
    )
    factor = reference.escalator.factor(2024, TARGET_YEAR, public_only=True).factor
    assert granmorgu["published"]["value"] == "10.00"
    assert granmorgu["published"]["money_year"] == 2024
    assert granmorgu["escalation"]["factor"] == pytest.approx(factor, abs=1e-6)
    assert granmorgu["restated_usd_2026"]["value"] == pytest.approx(
        10.0 * factor, abs=1e-4
    )


def test_bounds_are_not_collapsed_to_midpoints(demo):
    surf = element(demo, "surf_km")
    rows = {r["id"]: r for r in surf["source_rows"]}
    sakarya = rows["inst-sakarya-subsea7-2023"]["restated_usd_2026"]
    assert sakarya["value"] is None and sakarya["high"] is None
    payara = rows["inst-payara-saipem-2019"]["restated_usd_2026"]
    assert payara["low"] is None
    span = surf["range"]
    assert span["point_rows"] == 3
    assert span["open_ended_rows"] == 4
    assert span["p10"] is span["p50"] is span["p90"] is None
    assert "not computed" in span["percentile_basis"]
    lows = [
        r["restated_usd_2026"]["low"] or r["restated_usd_2026"]["value"]
        for r in rows.values()
    ]
    assert span["low"] == min(v for v in lows if v is not None)


def test_scaled_range_and_quote_position(demo):
    surf = element(demo, "surf_km")
    span, scaled = surf["range"], surf["scaled_range"]
    assert scaled["quantity"] == 30
    assert scaled["low"] == pytest.approx(span["low"] * 30, abs=1e-3)
    assert scaled["high"] == pytest.approx(span["high"] * 30, abs=1e-3)
    position = surf["quote"]["position"]
    assert position["unit_value"] == pytest.approx(250 / 30, abs=1e-4)
    assert position["span_position"] == "within span"
    assert sum(position["row_positions"].values()) == 10


def test_quote_in_another_money_year_is_restated(demo, reference):
    trees = element(demo, "trees")
    factor = reference.escalator.factor(2025, TARGET_YEAR, public_only=True).factor
    assert trees["quote"]["value_usd_mm_2026"] == pytest.approx(80 * factor, abs=1e-4)
    assert trees["quote"]["position"]["unit_value"] == pytest.approx(
        80 * factor / 4, abs=1e-4
    )
    assert trees["pending_sources"] == ["sub-tree-operator-filings"]


def test_missing_rates_say_no_reference_range_and_name_candidates(demo):
    manifolds = element(demo, "manifolds")
    assert manifolds["status"] == xc.NO_RANGE
    assert manifolds["pending_sources"] == ["sub-manifold-awards"]
    assert element(demo, "umbilical_km")["pending_sources"] == ["sub-umbilical-awards"]
    risers = element(demo, "risers")
    assert risers["candidate_rows"] == ["sub-yellowtail-risers-technipfmc-2022"]
    assert "1 source(s)" in risers["reason"]
    assert risers["scaled_range"] is None


def test_opex_on_main_has_no_reference_range(reference):
    real = xc.load_reference(
        REPO, rates_path=FIXTURES / "unit_rates_sample.csv", register_root=FIXTURES
    )
    scope = {
        "quotes": {
            "opex_per_boe": {
                "value": 14,
                "currency": "USD",
                "money_year": 2026,
                "cost_scope": "production",
            }
        },
    }
    opex = element(xc.cross_check(scope, real), "opex_per_boe")
    assert opex["status"] == xc.NO_RANGE
    assert opex["quote"]["position"] is None
    assert opex["pending_sources"], "the todo candidate rows are named"


def test_opex_range_and_position(reference):
    scope = {
        "quotes": {
            "opex_per_boe": {
                "value": 15,
                "currency": "USD",
                "money_year": 2024,
                "cost_scope": "production",
            }
        },
    }
    opex = element(xc.cross_check(scope, reference), "opex_per_boe")
    assert opex["status"] == xc.RANGE
    assert [r["id"] for r in opex["source_rows"]] == ["syn-xc-point", "syn-xc-range"]
    assert (opex["range"]["low"], opex["range"]["high"]) == (8.0, 14.0)
    assert opex["range"]["money_years"] == [2023, 2024]
    assert opex["quote"]["position"]["span_position"] == "above span"
    assert opex["quote"]["caveat"].startswith(
        "quote and rows are in different money years"
    )
    assert opex["pending_sources"] == ["syn-xc-todo"]


def test_project_capex_uses_gross_usd_rows_only(demo, reference):
    capex = element(demo, "project_capex")
    assert capex["status"] == xc.RANGE
    rows = {r["id"]: r for r in capex["source_rows"]}
    assert len(rows) == 13
    for name in (
        "Kobra East & Gekko (KEG)",
        "Leviathan Expansion (Phase 1B Stage 1)",
        "Patola",
        "Greater Western Flank Phase 4 (GWF-4), North Rankin and Persephone",
    ):
        assert not any(key.startswith(name[:20]) for key in rows), name
    frosk = rows["Frosk"]
    factor = reference.escalator.factor(2021, TARGET_YEAR, public_only=True).factor
    assert frosk["published"] == {
        "capex_usd_mm": 230.0,
        "money_year": 2021,
        "well_count": 2.0,
        "capex_scope": "gross, full field PDO",
    }
    assert frosk["value"] == pytest.approx(230 * factor / 2, abs=1e-4)
    span = capex["range"]
    assert span["p10"] <= span["p50"] <= span["p90"]
    assert capex["quote"]["position"]["unit_value"] == pytest.approx(900 / 4)
    assert capex["quote"]["position"]["percentile_position"] == "p10-p50"


def test_quantity_checks_against_register(demo):
    wells = check(demo, "wells")
    assert wells["status"] == xc.RANGE
    assert wells["range"]["n_rows"] == len(wells["source_rows"])
    assert all(r["development_type"] == "subsea_tieback" for r in wells["source_rows"])
    assert wells["position"]["span_position"] == "within span"
    assert check(demo, "trees")["status"] == xc.NO_RANGE
    assert check(demo, "risers")["reason"].startswith("0 register project(s)")


def test_scope_with_no_close_comparables(reference):
    scope = {
        "development_type": "floating_lng",
        "quantities": {"wells": 12, "host_tonnes": 200000},
        "quotes": {
            "project_capex": {"value": 12000, "currency": "USD", "money_year": 2026}
        },
    }
    result = xc.cross_check(scope, reference)
    capex = element(result, "project_capex")
    assert capex["status"] == xc.NO_RANGE
    assert capex["reason"] == "no register rows with development_type 'floating_lng'"
    assert capex["quote"]["position"] is None
    assert check(result, "wells")["status"] == xc.NO_RANGE
    # Floater rates exist (three EPC awards from two source pages) but carry
    # their own caveats; the per-tonne rate scales to USD MM.
    host = element(result, "host_tonnes")
    assert host["status"] == xc.RANGE
    assert host["range"]["unit"] == f"USD_{TARGET_YEAR}/tonne"
    assert host["scaled_range"]["low"] == pytest.approx(
        host["range"]["low"] * 200000 / 1e6, abs=1e-3
    )


def test_unavailable_dataset_gives_no_reference_range(reference, tmp_path):
    missing = xc.load_reference(
        REPO, rates_path=tmp_path / "absent.csv", register_root=tmp_path
    )
    assert missing.datasets["unit_rates"]["status"] == "unavailable"
    assert missing.datasets["sanctioned_register"]["status"] == "unavailable"
    assert str(tmp_path) not in json.dumps(missing.datasets)
    result = xc.cross_check(json.loads(EXAMPLE.read_text()), missing)
    assert result["summary"]["with_range"] == []
    assert element(result, "surf_km")["reason"].startswith(
        "unit-rate dataset unavailable"
    )


def test_non_usd_quote_is_not_compared(reference):
    scope = {
        "quantities": {"surf_km": 20},
        "quotes": {"surf_km": {"value": 150, "currency": "NOK", "money_year": 2024}},
    }
    surf = element(xc.cross_check(scope, reference), "surf_km")
    assert surf["status"] == xc.RANGE
    assert surf["quote"]["position"] is None
    assert (
        surf["quote"]["not_compared"]
        == "quote is not in USD; no exchange rate is applied"
    )


@pytest.mark.parametrize(
    "scope, message",
    [
        ([], "JSON object"),
        ({}, "at least one quantity or quote"),
        ({"quantities": {"wells": -1}}, "nonnegative"),
        ({"quantities": {"wells": 2.5}}, "whole number"),
        ({"quantities": {"pipelines": 3}}, "unsupported quantities"),
        ({"quantities": {"wells": True}}, "finite number"),
        ({"colour": "red", "quantities": {"wells": 1}}, "unsupported keys"),
        (
            {
                "quotes": {
                    "surf_km": {"value": 1, "currency": "USD", "money_year": 2026}
                }
            },
            "needs a positive quantities.surf_km",
        ),
        (
            {
                "quantities": {"wells": 1},
                "quotes": {
                    "project_capex": {"value": 1, "currency": "usd", "money_year": 2026}
                },
            },
            "ISO 4217",
        ),
        (
            {
                "quotes": {
                    "opex_per_boe": {"value": 1, "currency": "USD", "money_year": 2026}
                }
            },
            "needs exactly",
        ),
    ],
)
def test_invalid_scopes_are_rejected(scope, message, reference):
    with pytest.raises(ValueError, match=message):
        xc.cross_check(scope, reference)


def test_numpy_numbers_match_plain_numbers(demo, reference):
    # Issue 2654: scope_crosscheck._number refused numpy.int64 counts.
    scope = json.loads(EXAMPLE.read_text())
    scope["water_depth_m"] = np.uint16(1200)
    scope["fid_year"] = np.int64(2026)
    scope["quantities"] = {k: np.int64(v) for k, v in scope["quantities"].items()}
    for quote in scope["quotes"].values():
        quote["value"], quote["money_year"] = (
            np.int32(quote["value"]),
            np.int16(quote["money_year"]),
        )
    result = xc.cross_check(scope, reference)
    assert json.dumps(result, sort_keys=True) == json.dumps(demo, sort_keys=True)
    assert type(scope["quantities"]["wells"]) is np.int64  # input not rewritten


@pytest.mark.parametrize(
    "value",
    [
        np.bool_(True),
        np.timedelta64(1, "ns"),
        np.timedelta64("NaT", "ns"),
        np.complex128(1),
        np.ma.masked,
        pytest.param(Fraction(10**400), id="fraction-1e400"),
        pytest.param(10**400, id="int-1e400"),
    ],
)
def test_unusual_numbers_are_rejected(value, reference):
    with pytest.raises(ValueError, match="finite number"):
        xc.cross_check({"quantities": {"wells": value}}, reference)


def test_example_matches_the_input_schema():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(
        (REPO / "docs/modules/cost/scope_crosscheck_input.schema.json").read_text()
    )
    jsonschema.validate(json.loads(EXAMPLE.read_text()), schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"quantities": {"pipelines": 1}}, schema)


def test_json_loader_rejects_duplicates_and_nan():
    with pytest.raises(ValueError, match="duplicate"):
        xc.load_scope_json('{"quantities": {}, "quantities": {}}')
    with pytest.raises(ValueError, match="finite"):
        xc.load_scope_json('{"water_depth_m": NaN}')


def test_result_is_json_serialisable(demo):
    json.dumps(demo, allow_nan=False)


def test_cli_runs_on_the_example_against_main():
    typer = pytest.importorskip("typer")
    from typer.testing import CliRunner

    from worldenergydata.cli.commands.cost_crosscheck import cost_crosscheck

    app = typer.Typer()
    app.command()(cost_crosscheck)
    result = CliRunner().invoke(app, [str(EXAMPLE), "--root", str(REPO)])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["schema_version"] == xc.SCHEMA_VERSION
    assert "surf_km" in payload["summary"]["with_range"]
    # On main the OPEX table holds only candidate rows.
    assert "opex_per_boe" in payload["summary"]["no_reference_range"]

    bad = CliRunner().invoke(app, [str(REPO / "README.md")])
    assert bad.exit_code == 1
    assert json.loads(bad.output) == {"error": "scope must contain valid JSON"}


def test_http_endpoint(tmp_path):
    pytest.importorskip("flask")
    from worldenergydata.cost.scope_check_http import create_app

    client = create_app(tmp_path / "unused.csv", REPO).test_client()
    response = client.post("/api/cost-crosscheck", json=json.loads(EXAMPLE.read_text()))
    assert response.status_code == 200
    assert response.get_json()["schema_version"] == xc.SCHEMA_VERSION
    assert client.post("/api/cost-crosscheck", json={"x": 1}).status_code == 400
    assert client.post("/api/cost-crosscheck", data="{}").status_code == 415
