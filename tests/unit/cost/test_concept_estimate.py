"""Concept estimate entry point (#1925) against invented benchmarks.

Benchmark prices and project ids here are invented; the index table is the
committed public series, used only to check that escalation is applied.
"""

import csv
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from worldenergydata.cost.concept_estimate import (
    DEFAULT_INDICES,
    NO_COMPARABLES,
    NOT_EVALUATED,
    ConceptScope,
    estimate_concept,
    scope_from_json,
)
from worldenergydata.cost.escalation import CostEscalator
from worldenergydata.cost.timeseries.dataset import read_timeseries_csv

ROOT = Path(__file__).resolve().parents[3]
INDICES = ROOT / DEFAULT_INDICES
COLUMNS = (
    "metric unit water_depth_band region development_type host_type n "
    "p10 p50 p90 indicative_only comparables cost_basis"
).split()
FIVE = "invented-a;invented-b;invented-c;invented-d;invented-e"


def row(**changes):
    base = dict(
        metric="capex_per_well",
        unit="USD_MM_2026/well",
        water_depth_band="deep",
        region="invented_region",
        development_type="subsea",
        host_type="floating",
        n=5,
        p10=10,
        p50=20,
        p90=30,
        indicative_only="false",
        comparables=FIVE,
        cost_basis="USD_2026",
    )
    return base | changes


@pytest.fixture
def table(tmp_path):
    def write(*rows):
        path = tmp_path / "invented-benchmarks.csv"
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows or [row()])
        return path

    return write


@pytest.fixture
def scope():
    return ConceptScope(
        region="invented_region",
        water_depth_m=1500,
        development_type="subsea",
        host_type="floating",
        wells=2,
        field_life_years=20,
        invented=True,
    )


def estimate(scope, table_path, year=2026, **kwargs):
    return estimate_concept(
        scope, year, benchmark_path=table_path, indices_path=INDICES, **kwargs
    ).as_dict()


def test_capex_in_2026_money_lists_range_comparables_and_basis(scope, table):
    capex = estimate(scope, table())["capex"]
    assert capex["status"] == "EVALUATED"
    assert capex["unit"] == "USD_MM_2026"
    well = capex["range"]["capex_per_well"]
    assert (well["p10"], well["p50"], well["p90"]) == (20, 40, 60)
    assert capex["comparables"] == sorted(FIVE.split(";"))
    assert capex["comparable_count"] == 5 and capex["indicative"] is False
    assert capex["escalation"]["factor"] == 1.0
    assert capex["escalation"]["public_only"] is True
    assert "index_ppi" in capex["escalation"]["index_path"]
    assert len(capex["sources"]["benchmark_sha256"]) == 64


def test_capex_restated_to_another_money_year(scope, table):
    capex = estimate(scope, table(), 2020)["capex"]
    expected = CostEscalator(read_timeseries_csv(INDICES)).factor(
        2026, 2020, public_only=True
    )
    assert capex["unit"] == "USD_MM_2020"
    assert capex["escalation"]["factor"] == pytest.approx(expected.factor)
    assert capex["range"]["capex_per_well"]["p50"] == pytest.approx(
        40 * expected.factor
    )


def test_opex_and_abex_not_evaluated_without_fallback(scope, table):
    result = estimate(scope, table())
    for element in ("opex", "abex"):
        assert result[element]["status"] == NOT_EVALUATED
        assert "No fallback fraction of CAPEX" in result[element]["reason"]
        assert "range" not in result[element]


def test_scope_without_close_comparables_says_so(table):
    far = ConceptScope(water_depth_m=100, host_type="floating", wells=2)
    capex = estimate(far, table())["capex"]
    assert capex["status"] == NO_COMPARABLES
    assert capex["range"] is None and capex["comparables"] == []
    assert capex["reason"] == "no close comparables"


def test_fewer_than_five_comparables_is_indicative(scope, table):
    path = table(row(n=2, comparables="invented-a;invented-b"))
    assert estimate(scope, path)["capex"]["indicative"] is True


def test_held_out_project_removes_its_whole_group(scope, table):
    other = row(
        host_type="fixed",
        comparables="invented-f;invented-g;invented-h;invented-i;invented-j",
    )
    path = table(row(), other)
    result = estimate(scope, path, held_out_projects=["invented-c"])
    assert result["held_out_projects"] == ["invented-c"]
    capex = result["capex"]
    assert capex["status"] == NO_COMPARABLES
    assert "1 benchmark group(s)" in capex["limitations"][0]


def test_holding_out_the_only_row_is_no_comparables_not_an_error(scope, table):
    capex = estimate(scope, table(), held_out_projects=FIVE.split(";"))["capex"]
    assert capex["status"] == NO_COMPARABLES


def test_unknown_host_label_is_still_an_input_error(table):
    bad = ConceptScope(water_depth_m=1500, host_type="not-a-label", wells=1)
    with pytest.raises(ValueError, match="host_type"):
        estimate(bad, table(), held_out_projects=["invented-a"])


def test_nominal_table_is_not_restated(scope, table):
    path = table(row(unit="USD_MM/well", cost_basis="nominal"))
    capex = estimate(scope, path)["capex"]
    assert capex["status"] == NOT_EVALUATED
    assert "nominal" in capex["reason"]


@pytest.mark.parametrize("year", [True, 1900, "soon"])
def test_invalid_money_year_rejected(scope, table, year):
    with pytest.raises(ValueError, match="year"):
        estimate(scope, table(), year)


def test_scope_from_json_rejects_unknown_keys():
    with pytest.raises(ValueError, match="unsupported keys: quote"):
        scope_from_json({"water_depth_m": 1, "host_type": "x", "quote": 1})
    with pytest.raises(ValueError, match="required"):
        scope_from_json({"wells": 1})


def test_example_matches_input_schema():
    from jsonschema import Draft202012Validator

    schema = json.loads(
        (ROOT / "docs/modules/cost/concept_estimate_input.schema.json").read_text()
    )
    Draft202012Validator.check_schema(schema)
    example = json.loads(
        (ROOT / "examples/cost_estimate_invented_concept.json").read_text()
    )
    Draft202012Validator(schema).validate(example)
    scope_from_json(example)


def test_cli_prints_json_and_fails_cleanly(table, tmp_path):
    from worldenergydata.cli.main import app

    payload = {
        "water_depth_m": 1500,
        "host_type": "floating",
        "region": "invented_region",
        "development_type": "subsea",
        "wells": 2,
        "money_year": 2026,
        "invented": True,
    }
    scope_file = tmp_path / "invented-concept.json"
    scope_file.write_text(json.dumps(payload), encoding="utf-8")
    args = [
        "cost-estimate",
        scope_file.as_posix(),
        "--benchmarks",
        table().as_posix(),
        "--indices",
        INDICES.as_posix(),
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    output = json.loads(result.stdout)
    assert output["capex"]["range"]["capex_per_well"]["p50"] == 40
    assert output["opex"]["status"] == NOT_EVALUATED

    scope_file.write_text(json.dumps(payload | {"money_year": 1800}))
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 1
    assert "error" in json.loads(result.stdout)


def test_held_out_sources_keep_the_supplied_table_digest(scope, table):
    import hashlib

    other = row(
        host_type="fixed",
        comparables="invented-f;invented-g;invented-h;invented-i;invented-j",
    )
    path = table(row(), other)
    capex = estimate(scope, path, held_out_projects=["invented-f"])["capex"]
    assert capex["status"] == "EVALUATED"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert capex["sources"]["benchmark_sha256"] == digest
    assert capex["sources"]["held_out_table_sha256"] != digest


def test_documented_example_command_runs():
    from worldenergydata.cli.main import app

    args = [
        "cost-estimate",
        (ROOT / "examples/cost_estimate_invented_concept.json").as_posix(),
        "--benchmarks",
        (ROOT / "examples/cost_estimate_invented_benchmarks.csv").as_posix(),
        "--indices",
        INDICES.as_posix(),
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["capex"]["status"] == "EVALUATED"
