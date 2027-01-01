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
from dataclasses import asdict
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from worldenergydata.fdas.adapters.contract import (
    FDAS_PRODUCTION_COLUMNS,
    FdasContractError,
    to_fdas_production,
)
from worldenergydata.fdas.adapters.field_concept_normalizer import (
    FieldMapEntry,
    FieldMetaMapping,
    to_field_concept,
)
from worldenergydata.fdas.fiscal import FiscalTermsNotFoundError, get_fiscal_terms
from worldenergydata.production.unified.query import STANDARD_COLUMNS
from worldenergydata.scheduler.output import resolve_output_dir
from worldenergydata.west_africa.eiti import eiti_api
from worldenergydata.west_africa.eiti.country_production import ProductionRecord
from worldenergydata.west_africa.eiti.payment_data import PaymentRecord
from worldenergydata.west_africa.nigeria import nuprc_client
from worldenergydata.west_africa.nigeria.blend_production import BlendRecord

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
    storage = register["storage"]
    manifest = set(storage["manifest_fields"])
    assert set(storage["dates_kept_apart"]) <= manifest
    page = PAGE.read_text(encoding="utf-8")
    assert all(f"<code>{field}</code>" in page for field in manifest)
    assert {
        "source_id",
        "url",
        "period",
        "retrieved_at_utc",
        "bytes",
        "sha256",
        "source_version",
        "rights",
        "parser_version",
        "report_publication_date",
        "publisher_declared_cadence",
    } <= manifest


@pytest.mark.parametrize("override", ["WED_DATA_ROOT", "WORLDENERGYDATA_DATA_DIR"])
def test_storage_uses_the_scheduler_data_root(
    register, tmp_path, monkeypatch, override
):
    monkeypatch.delenv("WORLDENERGYDATA_DATA_DIR", raising=False)
    monkeypatch.setenv(override, str(tmp_path))
    storage = register["storage"]
    output = resolve_output_dir(
        "west_africa_refresh", {"output_dir": storage["output_dir"]}
    )
    assert output == tmp_path / "modules" / "west_africa" / "nigeria"
    assert (
        storage["root"] == "${WED_DATA_ROOT}/" + output.relative_to(tmp_path).as_posix()
    )
    assert storage["output_dir"] in PAGE.read_text(encoding="utf-8")
    assert {layer["name"] for layer in storage["layers"]} == {
        "raw",
        "extracted",
        "normalized",
        "manifests",
        "quality_notes",
    }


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
            for key in (
                "publisher",
                "locator",
                "format",
                "grain",
                "period",
                "cadence",
                "access",
                "establishes",
                "limit",
            ):
                assert example[key].strip()
        # A readable report does not confirm a different API or permit scheduling.
        if row["url_status"] == "confirmed":
            assert any(e["url"] == row["url"] for e in examples)
        assert not row["scheduler_eligible"]


def test_publisher_downloads_are_distinct_from_client_routes(sources):
    evidence = {
        row["source_id"]: {
            e["url"] for e in row["evidence"] if e["kind"] == "publisher_documentation"
        }
        for row in sources
    }
    for source in ("eiti-production", "eiti-payments"):
        assert "https://eiti.org/open-data" in evidence[source]
        assert (
            "https://eiti.org/how-we-collect-and-publish-eiti-summary-data"
            in evidence[source]
        )
    for source in ("nigeria-wells", "nigeria-licensing", "nigeria-fiscal-terms"):
        assert "https://br2026.nuprc.gov.ng/" in evidence[source]
    assert any("Concession-Situation" in url for url in evidence["nigeria-licensing"])


def test_field_chain_links_to_existing_fdas_contract(register):
    integration = register["integration"]
    page = PAGE.read_text(encoding="utf-8")
    assert "https://github.com/vamseeachanta/worldenergydata/issues/713" in page
    for key, function in (
        ("production_contract", to_fdas_production),
        ("field_concept_contract", to_field_concept),
        ("fiscal_contract", get_fiscal_terms),
    ):
        contract = REPO_ROOT / integration[key]
        assert contract.is_file()
        assert contract.as_posix().endswith(
            function.__module__.replace(".", "/") + ".py"
        )
        assert f'href="../../../{integration[key]}"' in page
        assert function.__name__ in page


@pytest.mark.parametrize(
    "record",
    [
        BlendRecord("Synthetic stream", 1, 2, 2024),
        ProductionRecord("Nigeria", 2024, "Synthetic entity", 1, "oil"),
        PaymentRecord("Nigeria", 2024, "Synthetic entity", "royalty", 1),
    ],
)
def test_native_records_cannot_enter_the_monthly_field_adapter(record):
    with pytest.raises(FdasContractError, match="field_name"):
        to_fdas_production(pd.DataFrame([asdict(record)]))


def test_synthetic_field_month_keeps_identity_and_missing_volumes(register):
    """Exercise #713 without allocating a single reported blend or company total."""
    integration = register["integration"]
    row = dict(
        region="nigeria",
        field_name="Synthetic field",
        year=2024,
        month=2,
        oil_bbl=0,
        gas_mcf=None,
        water_bbl=None,
        condensate_bbl=None,
        source="synthetic",
    )
    frame = to_fdas_production(pd.DataFrame([row], columns=STANDARD_COLUMNS))
    mapping = FieldMetaMapping({"name": FieldMapEntry(integration["field_identity"])})
    concept = to_field_concept({"field_name": row["field_name"]}, mapping)
    assert tuple(frame.columns) == FDAS_PRODUCTION_COLUMNS
    assert frame.at[0, "DEV_NAME"] == concept.name == row["field_name"]
    assert frame.at[0, "YEAR_MONTH"] == "2024-02"
    assert frame.at[0, "MONTHLY_OIL_BBL"] == 0
    assert pd.isna(frame.at[0, "MONTHLY_GAS_MCF"])
    assert pd.isna(frame.at[0, "MONTHLY_WATER_BBL"])


def test_nigeria_has_no_qualified_fiscal_deck(register):
    country = register["integration"]["fiscal_country"]
    assert country == "nigeria"
    with pytest.raises(FiscalTermsNotFoundError) as error:
        get_fiscal_terms(country)
    assert error.value.country == country


def _route_checks(row: dict) -> list[dict]:
    return [e for e in row["evidence"] if e["kind"] == "route_check"]


def test_every_candidate_route_carries_a_dated_route_check(sources):
    """A route taken from client code must say what the publisher host returned."""
    for row in sources:
        if row["url_status"] != "candidate":
            continue
        checks = _route_checks(row)
        assert checks, f"{row['source_id']}: no route_check"
        for check in checks:
            assert check["url"].startswith("https://"), row["source_id"]
            # bool is an int subclass; a status code must be a plain int.
            status = check["http_status"]
            assert type(status) is int and 100 <= status <= 599, row["source_id"]
            date.fromisoformat(check["checked_on"])
            assert check["finding"].strip(), row["source_id"]


def _blocking_reasons(row: dict, indexes: dict) -> list[str]:
    reasons = []
    for check in _route_checks(row):
        applies = row["url"].startswith(check["url"].rstrip("/"))
        if applies and not 200 <= check["http_status"] <= 299:
            reasons.append(f"HTTP {check['http_status']}")
    path = re.sub(r"^https://[^/]+", "", row["url"])
    for e in row["evidence"]:
        if "api_index" in e and path not in indexes[e["api_index"]]["documented_paths"]:
            reasons.append("route absent from the publisher's API index")
    return reasons


def test_a_failed_or_undocumented_route_blocks_the_row(register, sources):
    blocked = {}
    for row in sources:
        reasons = _blocking_reasons(row, register["publisher_api_index"])
        if not reasons:
            continue
        blocked[row["source_id"]] = reasons
        assert row["url_status"] != "confirmed", row["source_id"]
        assert row["readiness"] == "blocked", row["source_id"]
        assert row["scheduler_eligible"] is False, row["source_id"]
        assert row["blocked_by"] and all(
            isinstance(b, str) and b.strip() for b in row["blocked_by"]
        ), row["source_id"]
    # Checked on 24 Dec 2026: the NUPRC client route returned 404 and the
    # publisher's API index (eiti.org/api, v2.0) lists neither EITI client path.
    assert set(blocked) == {
        "nuprc-production-status-report",
        "eiti-production",
        "eiti-payments",
    }
    assert "HTTP 404" in blocked["nuprc-production-status-report"]
    for sid in ("eiti-production", "eiti-payments"):
        assert "route absent from the publisher's API index" in blocked[sid]


def test_a_blocked_row_names_what_blocks_it(sources):
    for row in sources:
        if row["readiness"] == "blocked":
            assert isinstance(row.get("blocked_by"), list) and row["blocked_by"]
