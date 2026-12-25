"""Evidence invariants of the country materialization matrix (#918).

The matrix cites repository records; these tests check that its claims agree
with those records and that no cell promotes code or configuration into
materialized data. No network, no client imports, no scheduler runs.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "audit"))

from build_country_materialization import (  # noqa: E402
    HTML_PATH,
    load,
    main,
    render_html,
)

REQUIRED_COUNTRIES = {
    "Norway",
    "UK",
    "Brazil",
    "Canada",
    "Mexico",
    "Australia",
    "Spain",
    "West Africa / Nigeria",
    "Netherlands",
    "Denmark",
    "India",
    "Argentina",
    "Colombia",
    "New Zealand",
}
DIMENSIONS = (
    "source_discovery",
    "raw_materialization",
    "normalized_production_wells",
    "scheduler_job",
    "fieldecon_fieldconcept_chain",
    "report",
    "blocker_rights",
)
STATUSES = {"established", "partial", "not_established", "NOT_EVALUATED"}
BASES = {
    "code_present",
    "configured",
    "contract_record",
    "historical_report",
    "source_observation",
    "repository_absence",
    "verified_snapshot",
    "none",
}


@pytest.fixture(scope="module")
def data() -> dict:
    return load()


@pytest.fixture(scope="module")
def rows(data) -> dict:
    return {row["country"]: row for row in data["countries"]}


@pytest.fixture(scope="module")
def contract() -> dict:
    raw = json.loads(
        (REPO_ROOT / "data/source-refresh-acceptance-contract.json").read_text()
    )
    return {s["module_id"]: s for s in raw["sources"]}


@pytest.fixture(scope="module")
def jobs() -> dict:
    cfg = yaml.safe_load(
        (REPO_ROOT / "config/scheduler/scheduler_config.yml").read_text()
    )
    return {job["name"]: job for job in cfg["jobs"]}


def _cells(rows):
    for country, row in rows.items():
        for dim in DIMENSIONS:
            yield country, dim, row[dim]


def test_every_required_country_and_dimension_is_present(data, rows):
    assert set(rows) == REQUIRED_COUNTRIES
    assert tuple(data["dimensions"]) == DIMENSIONS
    for country, dim, cell in _cells(rows):
        assert cell["status"] in STATUSES, (country, dim)
        assert cell["basis"] in BASES, (country, dim)
        assert cell["note"].strip(), (country, dim)


def test_not_evaluated_has_no_basis_and_every_claim_has_evidence(rows):
    for country, dim, cell in _cells(rows):
        if cell["status"] == "NOT_EVALUATED":
            assert cell["basis"] == "none", (country, dim)
        else:
            assert cell["basis"] != "none", (country, dim)
            assert cell["evidence"], (country, dim)


def test_evidence_paths_exist(rows):
    for country, dim, cell in _cells(rows):
        for path in cell["evidence"]:
            assert (REPO_ROOT / path).exists(), (country, dim, path)


def test_no_verified_snapshot_without_a_supplied_inventory(rows):
    # No dated inventory with scope and digest exists for this revision (#910).
    for country, dim, cell in _cells(rows):
        assert cell["basis"] != "verified_snapshot", (country, dim)
    assert all(
        row["current_external_storage"] == "NOT_EVALUATED" for row in rows.values()
    )


def test_raw_materialization_comes_only_from_recorded_runs(rows, contract):
    """Code or configuration never promotes raw materialization."""
    for country, row in rows.items():
        cell = row["raw_materialization"]
        if cell["status"] in {"established", "partial"}:
            assert cell["basis"] == "contract_record", country
            source = contract[row["module_id"]]
            assert (
                source["last_successful_refresh_basis"] == "scheduler_success"
            ), country
            assert source["record_count"] > 0, country
            assert f'{source["record_count"]:,}' in cell["note"], country
            assert source["last_successful_refresh"][:10] in cell["note"], country


def test_configured_job_without_a_success_is_not_materialized(rows, contract):
    brazil = rows["Brazil"]
    assert contract["brazil_anp"]["last_successful_refresh"] is None
    assert brazil["scheduler_job"]["status"] == "established"
    assert brazil["raw_materialization"]["status"] == "not_established"


def test_scheduler_cells_agree_with_the_configuration(rows, contract, jobs):
    for country, row in rows.items():
        cell = row["scheduler_job"]
        source = contract.get(row["module_id"] or "")
        job_name = source["scheduler_job"] if source else None
        if cell["status"] == "established":
            assert job_name in jobs and jobs[job_name]["enabled"], country
            assert jobs[job_name]["output_dir"] in cell["note"], country
        else:
            assert cell["status"] == "not_established", country
            slug = (row["module_id"] or country).split()[0].lower()
            assert not any(name.startswith(slug) for name in jobs), country


def test_spain_keeps_its_own_layout(rows, contract):
    spain = rows["Spain"]
    assert contract["spain_cores"]["data_location"] == "data/spain/cores"
    assert spain["raw_materialization"]["status"] == "established"
    assert "data/spain/cores" in spain["raw_materialization"]["note"]
    assert "Albatros" in spain["normalized_production_wells"]["note"]


def test_fixture_and_screening_chains_are_not_full_chains(rows):
    assert rows["Canada"]["fieldecon_fieldconcept_chain"]["status"] == "partial"
    assert rows["Australia"]["fieldecon_fieldconcept_chain"]["status"] == "partial"
    assert (
        rows["Australia"]["normalized_production_wells"]["status"] == "not_established"
    )


def test_existing_issues_are_linked(rows):
    register = json.loads(
        (REPO_ROOT / "data/international-source-reconciliation.json").read_text()
    )
    by_module = {row["module_id"]: row for row in rows.values() if row["module_id"]}
    for source in register["sources"]:
        linked = by_module[source["module_id"]]["issues"]
        assert set(source["implementation_issues"]) <= set(linked), source["module_id"]
    for country in (
        "Netherlands",
        "Denmark",
        "India",
        "Argentina",
        "Colombia",
        "New Zealand",
    ):
        assert "#722" in rows[country]["issues"], country
    assert "#919" in rows["West Africa / Nigeria"]["issues"]


def test_no_overall_score_or_badge(data):
    text = json.dumps(data).lower()
    assert '"overall' not in text
    assert '"score' not in text
    assert data["status"] == "provisional"


def test_html_is_generated_from_the_json(data):
    committed = (REPO_ROOT / HTML_PATH).read_text(encoding="utf-8")
    assert committed == render_html(data)
    assert main(["--check"]) == 0
    assert len(re.findall(r"<tr data-country=", committed)) == len(REQUIRED_COUNTRIES)


def test_render_escapes_values(data):
    hostile = json.loads(json.dumps(data))
    hostile["countries"][0]["source_discovery"]["note"] = "<script>x</script>"
    html = render_html(hostile)
    assert "<script>x</script>" not in html
    assert "&lt;script&gt;x&lt;/script&gt;" in html
