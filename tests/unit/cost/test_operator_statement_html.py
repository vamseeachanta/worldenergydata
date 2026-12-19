"""HTML filing evidence is admitted for SEC channels only (#343).

Every operator, URL, digest and quotation here is synthetic; nothing is fetched.
"""

import hashlib
import json
from copy import deepcopy

import pytest
from pydantic import ValidationError

from worldenergydata.cost.data_collection.operator_statement_registry import (
    DocumentEvidence,
    OperatorStatement,
    derive_coverage,
    emit_registry,
)

SEC_CHANNELS = ["sec_10k", "sec_20f"]
ALL_CHANNELS = ["annual_report", "sec_10k", "sec_20f", "sustainability_report"]
TERMS_URL = "https://example.org/terms"
LISTING_URL = "https://example.org/filings"
OBSERVED_AT = "2026-10-11T11:59:00Z"


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network forbidden in registry tests")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", forbidden)


def observation(url):
    body = b"Synthetic listing and terms"
    return {
        "url": url,
        "retrieved_at_utc": OBSERVED_AT,
        "http_status": 200,
        "content_type": "text/html",
        "sha256": hashlib.sha256(body).hexdigest(),
        "size_bytes": len(body),
        "terms_url": TERMS_URL,
        "terms_retrieved_at_utc": OBSERVED_AT,
        "terms_wording": "Synthetic permission for tests only",
    }


def operator(channels):
    return {
        "name": "Synthetic Filer",
        "primary_domains": ["example.org"],
        "market_context": "Synthetic test market; no real disclosure",
        "discovery_url": LISTING_URL,
        "filing_channels": list(channels),
        "discovery_notes": "Synthetic filing index, no inferred pattern",
        "observations": [observation(LISTING_URL), observation(TERMS_URL)],
        "coverage_by_year": {
            str(year): {"status": "missing", "note": "Not attempted", "documents": []}
            for year in range(2020, 2025)
        },
    }


def document(channel, year=2022, content_type="text/html", suffix="htm"):
    body = f"Synthetic {channel} {year}".encode()
    return {
        "url": f"https://example.org/filing-{channel}-{year}.{suffix}",
        "listing_url": LISTING_URL,
        "channel": channel,
        "operator_name": "Synthetic Filer",
        "fiscal_year": year,
        "identity_quote": f"Synthetic Filer form {channel} for fiscal year {year}",
        "identity_locator": "Synthetic HTML cover page, first heading",
        "retrieved_at_utc": "2026-10-11T12:00:00Z",
        "http_status": 200,
        "content_type": content_type,
        "sha256": hashlib.sha256(body).hexdigest(),
        "size_bytes": len(body),
        "terms_url": TERMS_URL,
        "terms_retrieved_at_utc": OBSERVED_AT,
        "terms_wording": "Synthetic permission for tests only",
    }


def verified(row, *documents):
    for doc in documents:
        row["coverage_by_year"][str(doc["fiscal_year"])] = {
            "status": "verified",
            "note": "Synthetic evidence",
            "documents": [
                *row["coverage_by_year"][str(doc["fiscal_year"])]["documents"],
                doc,
            ],
        }
    return row


@pytest.mark.parametrize("channel", SEC_CHANNELS)
def test_html_admitted_for_sec_channels(channel):
    row = OperatorStatement.model_validate(
        verified(operator([channel]), document(channel))
    )
    assert row.coverage_by_year[2022].documents[0].content_type == "text/html"
    assert derive_coverage(row)["coverage_by_channel"][channel] == [2022]


@pytest.mark.parametrize("channel", ALL_CHANNELS)
@pytest.mark.parametrize("content_type", ["application/pdf", "application/x-pdf"])
def test_pdf_still_admitted_for_every_channel(channel, content_type):
    doc = document(channel, content_type=content_type, suffix="pdf")
    row = OperatorStatement.model_validate(verified(operator([channel]), doc))
    assert derive_coverage(row)["latest_verified_year"] == 2022


@pytest.mark.parametrize("channel", ["annual_report", "sustainability_report"])
def test_html_rejected_outside_sec_channels(channel):
    with pytest.raises(ValidationError, match="only for SEC channels"):
        DocumentEvidence.model_validate(document(channel))
    with pytest.raises(ValidationError):
        OperatorStatement.model_validate(
            verified(operator([channel]), document(channel))
        )


@pytest.mark.parametrize(
    "content_type",
    [
        "text/html; charset=utf-8",
        "application/xhtml+xml",
        "text/plain",
        "application/xml",
        "application/octet-stream",
        "TEXT/HTML",
        "",
    ],
)
def test_unsupported_media_types_rejected(content_type):
    with pytest.raises(ValidationError):
        DocumentEvidence.model_validate(document("sec_10k", content_type=content_type))


@pytest.mark.parametrize(
    "field",
    [
        "url",
        "listing_url",
        "sha256",
        "retrieved_at_utc",
        "identity_quote",
        "identity_locator",
        "terms_url",
        "terms_retrieved_at_utc",
        "terms_wording",
    ],
)
def test_html_requires_full_provenance(field):
    doc = document("sec_10k")
    doc.pop(field)
    with pytest.raises(ValidationError):
        OperatorStatement.model_validate(verified(operator(["sec_10k"]), doc))


@pytest.mark.parametrize("field", ["identity_quote", "identity_locator"])
def test_html_identity_cannot_be_blank(field):
    with pytest.raises(ValidationError):
        DocumentEvidence.model_validate({**document("sec_20f"), field: "  "})


def test_html_on_undeclared_sec_channel_rejected():
    with pytest.raises(ValidationError, match="channel must be declared"):
        OperatorStatement.model_validate(
            verified(operator(["annual_report"]), document("sec_10k"))
        )


def test_html_year_must_match_coverage_year():
    row = operator(["sec_20f"])
    row["coverage_by_year"]["2021"] = {
        "status": "verified",
        "note": "Synthetic evidence",
        "documents": [document("sec_20f", year=2022)],
    }
    with pytest.raises(ValidationError, match="identity must match"):
        OperatorStatement.model_validate(row)


@pytest.mark.parametrize("missing", ["listing", "terms"])
def test_html_requires_listing_and_terms_observations(missing):
    row = verified(operator(["sec_10k"]), document("sec_10k"))
    drop = LISTING_URL if missing == "listing" else TERMS_URL
    row["observations"] = [o for o in row["observations"] if o["url"] != drop]
    with pytest.raises(ValidationError, match=missing):
        OperatorStatement.model_validate(row)


def test_mixed_pdf_and_html_coverage():
    """Hand table, synthetic filer declaring three channels:

    year | evidence
    2020 | annual_report PDF
    2021 | sec_20f HTML
    2022 | annual_report PDF + sec_20f HTML (one covered year, both channels)
    2023 | missing
    2024 | sec_20f HTML
    """
    channels = ["annual_report", "sec_20f", "sec_10k"]
    row = verified(
        operator(channels),
        document("annual_report", 2020, "application/pdf", "pdf"),
        document("sec_20f", 2021),
        document("annual_report", 2022, "application/pdf", "pdf"),
        document("sec_20f", 2022),
        document("sec_20f", 2024),
    )
    expected = {
        "earliest_covered_year": 2020,
        "latest_verified_year": 2024,
        "coverage_by_year": {
            2020: "verified",
            2021: "verified",
            2022: "verified",
            2023: "missing",
            2024: "verified",
        },
        "coverage_by_channel": {
            "annual_report": [2020, 2022],
            "sec_20f": [2021, 2022, 2024],
            "sec_10k": [],
        },
    }
    assert derive_coverage(OperatorStatement.model_validate(row)) == expected

    # A second HTML exhibit for the same year adds no year to the channel.
    duplicate = deepcopy(row)
    extra = document("sec_20f", 2024)
    extra["url"] = "https://example.org/filing-sec_20f-2024-exhibit.htm"
    duplicate["coverage_by_year"]["2024"]["documents"].append(extra)
    assert derive_coverage(OperatorStatement.model_validate(duplicate)) == expected


def test_html_evidence_round_trips_deterministically(tmp_path):
    row = verified(
        operator(["sec_10k", "annual_report"]),
        document("sec_10k", 2023),
        document("annual_report", 2020, "application/pdf", "pdf"),
    )
    path = tmp_path / "synthetic_html_input.json"
    path.write_text(json.dumps({"schema_version": 1, "operators": [row]}))
    first = emit_registry(path, require_seed=False)
    reload = tmp_path / "synthetic_html_manifest.json"
    reload.write_bytes(first)
    assert emit_registry(reload, require_seed=False) == first
    emitted = json.loads(first)["operators"][0]["coverage_by_year"]["2023"]
    assert emitted["documents"][0]["content_type"] == "text/html"
