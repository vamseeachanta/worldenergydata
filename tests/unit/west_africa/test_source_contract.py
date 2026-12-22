"""Offline checks of the Nigeria source register and storage contract (#919).

The register is ``docs/data-sources/west-africa/source-contract.json``; its
reader-facing page is ``source-contract.html`` beside it. These tests check
the register's own rules: every source family carries the mandatory metadata,
unknown rights never read as automation-ready, aggregate data never reads as
field production, route strings match the clients, and no machine path is
committed. They do not establish that any live endpoint exists.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest

from worldenergydata.west_africa.eiti import eiti_api
from worldenergydata.west_africa.nigeria import nuprc_client

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACT_DIR = REPO_ROOT / "docs" / "data-sources" / "west-africa"
REGISTER = CONTRACT_DIR / "source-contract.json"
PAGE = CONTRACT_DIR / "source-contract.html"

MANDATORY_SOURCE_FIELDS = (
    "source_id",
    "family",
    "publisher",
    "url",
    "url_status",
    "data_type",
    "format",
    "native_grain",
    "units",
    "cadence",
    "access",
    "rights",
    "checked_on",
    "evidence",
    "supported_uses",
    "unavailable_uses",
    "scheduler_eligible",
    "readiness",
)
REQUIRED_FAMILIES = {
    "production",
    "payments",
    "wells",
    "reserves",
    "licensing",
    "fiscal_terms",
}
FIELD_LEVEL_USES = {"field_production", "field_economics"}
AGGREGATE_GRAINS = {"blend", "terminal", "country", "company"}
UNKNOWN = "not_established"
URL_STATUSES = {"candidate", "confirmed", "none"}
READINESS = {"automation_ready", "candidate", "blocked", "gap"}


@pytest.fixture(scope="module")
def register() -> dict:
    return json.loads(REGISTER.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def sources(register: dict) -> list[dict]:
    return register["sources"]


def test_every_source_carries_the_mandatory_metadata(sources):
    assert sources, "register lists no sources"
    for row in sources:
        missing = [k for k in MANDATORY_SOURCE_FIELDS if k not in row]
        assert not missing, f"{row.get('source_id')}: missing {missing}"
        for key in MANDATORY_SOURCE_FIELDS:
            value = row[key]
            if isinstance(value, str):
                assert value.strip(), f"{row['source_id']}: blank {key}"
            # An unknown is written as "not_established", never left null.
            assert value is not None, f"{row['source_id']}: null {key}"


def test_source_ids_are_unique(sources):
    ids = [row["source_id"] for row in sources]
    assert len(ids) == len(set(ids))


def test_register_covers_every_family_the_issue_names(sources):
    assert REQUIRED_FAMILIES <= {row["family"] for row in sources}


def test_vocabularies_are_closed(sources):
    for row in sources:
        assert row["url_status"] in URL_STATUSES, row["source_id"]
        assert row["readiness"] in READINESS, row["source_id"]
        assert isinstance(row["scheduler_eligible"], bool), row["source_id"]
        assert isinstance(row["supported_uses"], list), row["source_id"]
        assert isinstance(row["unavailable_uses"], list), row["source_id"]
        assert isinstance(row["evidence"], list) and row["evidence"], row["source_id"]


def test_checked_dates_are_iso_dates(sources):
    for row in sources:
        date.fromisoformat(row["checked_on"])


def test_unknown_rights_are_never_automation_ready(sources):
    for row in sources:
        rights = row["rights"]
        if rights["status"] != "established":
            assert row["scheduler_eligible"] is False, row["source_id"]
            assert row["readiness"] != "automation_ready", row["source_id"]


def test_rights_established_only_with_a_publisher_citation(sources):
    for row in sources:
        rights = row["rights"]
        if rights["status"] == "established":
            assert rights.get("licence") and rights["licence"] != UNKNOWN
            assert any(
                e["kind"] == "publisher_documentation" for e in row["evidence"]
            ), row["source_id"]


def test_a_route_is_confirmed_only_by_publisher_documentation(sources):
    for row in sources:
        if row["url_status"] == "confirmed":
            assert any(
                e["kind"] == "publisher_documentation" for e in row["evidence"]
            ), row["source_id"]


def test_aggregate_data_is_never_labelled_field_production(sources):
    for row in sources:
        grain = row["native_grain"]
        if grain["level"] in AGGREGATE_GRAINS:
            assert not FIELD_LEVEL_USES & set(row["supported_uses"]), row["source_id"]
            assert FIELD_LEVEL_USES <= set(row["unavailable_uses"]), row["source_id"]


def test_a_gap_row_has_no_route_and_supports_nothing(sources):
    for row in sources:
        if row["readiness"] == "gap":
            assert row["url_status"] == "none", row["source_id"]
            assert row["url"] == UNKNOWN, row["source_id"]
            assert row["supported_uses"] == [], row["source_id"]
            assert row["scheduler_eligible"] is False, row["source_id"]


def test_routes_match_the_existing_clients(sources):
    by_id = {row["source_id"]: row for row in sources}
    nuprc = by_id["nuprc-production-status-report"]
    assert nuprc["url"] == nuprc_client.NUPRC_BASE_URL + nuprc_client.NUPRC_PORTAL_PATH
    assert (
        by_id["eiti-production"]["url"] == eiti_api.EITI_BASE_URL + "/api/v1/production"
    )
    assert by_id["eiti-payments"]["url"] == eiti_api.EITI_BASE_URL + "/api/v1/payments"


def test_route_strings_appear_in_the_client_source(sources):
    """A route in the register must be one the clients already request."""
    client_text = "".join(
        Path(mod.__file__).read_text(encoding="utf-8")
        for mod in (nuprc_client, eiti_api)
    )
    for row in sources:
        if row["url_status"] == "none":
            continue
        path = re.sub(r"^https://[^/]+", "", row["url"]) or "/"
        assert path in client_text, f"{row['source_id']}: {path} not in clients"


def test_fiscal_applicability_stays_not_evaluated(register, sources):
    assert register["integration"]["psc_applicability"] == "NOT_EVALUATED"
    assert register["integration"]["economics_emitted"] is False
    fiscal = [row for row in sources if row["family"] == "fiscal_terms"]
    assert fiscal and all(row["readiness"] == "gap" for row in fiscal)


def test_field_economics_requires_verified_monthly_field_production(register):
    gate = register["integration"]["fdas_entry_requires"]
    assert "verified_monthly_field_production" in gate
    assert "field_metadata" in gate
    forbidden = register["integration"]["forbidden_transforms"]
    assert "spread_annual_to_months" in forbidden
    assert "assign_blend_total_to_field" in forbidden


def test_storage_manifest_names_the_provenance_fields(register):
    manifest = set(register["storage"]["manifest_fields"])
    assert {
        "source_id",
        "url",
        "period",
        "retrieved_at_utc",
        "bytes",
        "sha256",
        "source_version",
        "rights",
    } <= manifest


MACHINE_PATH = re.compile(r"(/mnt/|/home/|/Users/|(?<![A-Za-z])[A-Za-z]:[\\/])")


@pytest.mark.parametrize("path", [REGISTER, PAGE], ids=lambda p: p.name)
def test_no_machine_path_is_committed(path):
    assert not MACHINE_PATH.search(path.read_text(encoding="utf-8")), path.name


def test_the_page_names_every_source(sources):
    page = PAGE.read_text(encoding="utf-8")
    for row in sources:
        assert row["source_id"] in page, row["source_id"]


def test_publisher_examples_cover_each_family_without_approving_client_routes(sources):
    page = PAGE.read_text(encoding="utf-8")
    for row in sources:
        examples = [
            e for e in row["evidence"] if e["kind"] == "publisher_documentation"
        ]
        assert examples, row["source_id"]
        for example in examples:
            assert example["url"].startswith("https://")
            assert example["url"] in page
            assert date.fromisoformat(example["retrieved_on"]) <= date.fromisoformat(
                row["checked_on"]
            )
            for key in ("locator", "format", "grain", "period", "establishes", "limit"):
                assert example[key].strip()
        # A readable report does not confirm a different API or permit scheduling.
        if row["url_status"] == "confirmed":
            assert any(e["url"] == row["url"] for e in examples)
        assert not row["scheduler_eligible"]


def test_field_chain_links_to_existing_fdas_contract(register):
    integration = register["integration"]
    contract = REPO_ROOT / integration["production_contract"]
    assert contract.is_file()
    code = contract.read_text(encoding="utf-8")
    assert "def to_fdas_production(" in code
    assert "FDAS_PRODUCTION_COLUMNS" in code
    page = PAGE.read_text(encoding="utf-8")
    assert integration["production_contract"] in page
    assert "to_fdas_production" in page
