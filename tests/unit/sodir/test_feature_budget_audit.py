"""Remaining-byte regressions for issue 1164; synthetic payloads only.

Independent arithmetic: if a first page uses L bytes and the aggregate budget
is L + R, the next transport cap is R. For R = 0 no request is permitted.
No engineering constant or source access permission is inferred by these tests.
"""

import json
from hashlib import sha256

import pytest
import requests

from worldenergydata.sodir import feature_service as fs
from worldenergydata.sodir.api_client import SodirAPIClient


@pytest.fixture
def client(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("network forbidden in offline tests")

    monkeypatch.setattr(requests.sessions.Session, "request", deny)
    monkeypatch.setattr(fs.time, "sleep", lambda _: None)
    return SodirAPIClient("https://factmaps.sodir.no/api/rest", max_retries=0)


@pytest.mark.parametrize("remaining", [0, 1])
def test_continuation_cap_and_exhaustion(client, monkeypatch, remaining):
    """The first payload is L bytes; second budget is exactly R, when positive."""
    page = {
        "features": [
            {
                "attributes": {
                    "OBJECTID": 1,
                    "fldName": "synthetic",
                    "fldNpdidField": 1,
                }
            }
        ],
        "exceededTransferLimit": True,
    }
    raw = json.dumps(page).encode()
    budgets = []
    original = fs._read_response

    def read(client, url, params, budget):
        budgets.append(budget)
        if len(budgets) == 1:
            return page, raw, url
        # Real transport must refuse a zero budget before session.get starts.
        return original(client, url, params, budget)

    calls = []

    def get(*args, **kwargs):
        calls.append(kwargs)
        raise ValueError("response byte cap exceeded")

    monkeypatch.setattr(fs, "_read_response", read)
    monkeypatch.setattr(client.session, "get", get)
    with pytest.raises(ValueError, match="byte cap"):
        client.query_entity("fields", max_pages=2, max_bytes=len(raw) + remaining)
    assert len(calls) == remaining
    assert budgets == [len(raw) + remaining, remaining]


def test_exact_budget_completes_without_continuation(client, monkeypatch):
    """Exactly L bytes is sufficient when the terminal page is L bytes long."""
    raw = b'{"features": []}'

    class Response:
        status_code = requests.codes.ok
        url = "https://factmaps.sodir.no/api/rest"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def iter_content(self, chunk_size):
            yield raw

    monkeypatch.setattr(client.session, "get", lambda *a, **k: Response())
    assert client.query_entity("fields", max_bytes=len(raw)) == []
    assert client.feature_observations[0]["size_bytes"] == len(raw)


@pytest.mark.parametrize("method", ["get_entity_metadata", "query_entity"])
@pytest.mark.parametrize("current", [b"Open data. No automated collection.", b"", None])
def test_changed_or_absent_terms_stop_before_data_request(monkeypatch, method, current):
    policy = fs.FeatureTerms(sha256(b"Open data.").hexdigest(), lambda: current)
    reader = SodirAPIClient(
        "https://factmaps.sodir.no/api/rest", max_retries=0, feature_terms=policy
    )
    monkeypatch.setattr(
        reader.session, "get", lambda *a, **k: pytest.fail("unexpected data request")
    )
    with pytest.raises(ValueError, match="terms"):
        getattr(reader, method)("fields", max_bytes=1024)
    assert reader.feature_observations == []


def test_recheck_terms_before_continuation_preserves_first_page_evidence(monkeypatch):
    reviewed = b"Open data."
    digest = sha256(reviewed).hexdigest()
    copies = iter([reviewed, reviewed + b" No automated collection."])
    reader = SodirAPIClient(
        "https://factmaps.sodir.no/api/rest",
        max_retries=0,
        feature_terms=fs.FeatureTerms(digest, lambda: next(copies)),
    )
    monkeypatch.setattr(fs.time, "sleep", lambda _: None)
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        result = requests.Response()
        result.status_code = 200
        result.url = url
        result._content = (
            b'{"features":[{"attributes":{"OBJECTID":1}}],'
            b'"exceededTransferLimit":true}'
        )
        result._content_consumed = True
        return result

    monkeypatch.setattr(reader.session, "get", get)
    with pytest.raises(ValueError, match="terms"):
        reader.query_entity("fields", select=["OBJECTID"], max_pages=2)
    assert len(calls) == 1
    assert reader.feature_observations[0]["terms_sha256"] == digest


def test_empty_terms_cannot_be_approved_by_hashing_empty_input():
    with pytest.raises(ValueError, match="terms"):
        fs.FeatureTerms(sha256(b"").hexdigest(), lambda: b"").verify()
