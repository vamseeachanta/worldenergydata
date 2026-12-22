"""Issue 2340 item 4: the Alberta and British Columbia clients refuse a web page.

A regulator that has moved a file often answers the old address with status 200
and an HTML page. The Texas client refuses such pages (#2339); these tests hold
the AER/Petrinex and BCER clients to the same rule. All HTTP is stubbed.
"""

import pytest

from worldenergydata.canada.aer.api_client import AERClient
from worldenergydata.canada.bcer.api_client import BCERClient
from worldenergydata.canada.cache import FileDownloadCache
from worldenergydata.canada.common.web_page import refuse_web_page
from worldenergydata.canada.errors import CanadaAERError, CanadaBCERError

HTML_PAGE = b"\xef\xbb\xbf\r\n<!DOCTYPE html>\n<html><body>Page not found</body></html>"
CSV_FILE = b"UWI,Licensee\n100/06-12-078-06W6/00,Example\n"


class FakeResponse:
    """Minimal stand-in for requests.Response."""

    def __init__(self, body: bytes, status_code: int = 200):
        self.status_code = status_code
        self.content = body
        self.text = body.decode("utf-8", errors="replace")
        self.headers = {"content-length": str(len(body))}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size=8192):
        for start in range(0, len(self.content), chunk_size):
            yield self.content[start : start + chunk_size]

    def json(self):
        import json

        return json.loads(self.content)


@pytest.fixture(autouse=True)
def isolated_download_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(FileDownloadCache, "DEFAULT_CACHE_DIR", tmp_path / "cache")


# ---------------------------------------------------------------------------
# Shared check
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "start",
    [
        b"<!DOCTYPE html><html>",
        b"  \n<html lang='en'>",
        b"\xef\xbb\xbf<!doctype HTML>",
        b"<?xml version='1.0'?><html xmlns='http://www.w3.org/1999/xhtml'>",
    ],
)
def test_refuse_web_page_names_address(start):
    with pytest.raises(ValueError, match=r"https://example\.org/file.*HTML page"):
        refuse_web_page(start, "https://example.org/file")


@pytest.mark.parametrize("start", [CSV_FILE, b'{"features": []}', b"PK\x03\x04"])
def test_refuse_web_page_accepts_data(start):
    refuse_web_page(start, "https://example.org/file")


# ---------------------------------------------------------------------------
# Alberta (AER / Petrinex)
# ---------------------------------------------------------------------------


@pytest.fixture
def aer_client(tmp_path):
    with AERClient(cache_dir=tmp_path / "aer_cache", rate_limit=1000) as client:
        yield client


def _stub_aer(monkeypatch, client, body):
    monkeypatch.setattr(
        client, "_make_request", lambda *args, **kwargs: FakeResponse(body)
    )


def test_aer_download_refuses_web_page(aer_client, monkeypatch, tmp_path):
    url = "https://www.petrinex.gov.ab.ca/publicdata/PublicData/WellInfrastructure"
    output = tmp_path / "wells.csv"
    _stub_aer(monkeypatch, aer_client, HTML_PAGE)

    with pytest.raises(CanadaAERError, match="HTML page") as excinfo:
        aer_client.download_file(url, output, use_cache=False)

    assert url in str(excinfo.value)
    assert not output.exists()
    assert list(tmp_path.glob("*.part")) == []


@pytest.mark.parametrize("chunk_size", [1, 3, 16])
def test_aer_download_refuses_web_page_split_across_chunks(
    aer_client, monkeypatch, tmp_path, chunk_size
):
    # A small chunk_size must not split the HTML signature past the check.
    output = tmp_path / "wells.csv"
    output.write_bytes(CSV_FILE)
    _stub_aer(monkeypatch, aer_client, HTML_PAGE)

    with pytest.raises(CanadaAERError, match="HTML page"):
        aer_client.download_file(
            "https://example.org/x", output, use_cache=False, chunk_size=chunk_size
        )

    assert output.read_bytes() == CSV_FILE
    assert list(tmp_path.glob("*.part")) == []


def test_aer_download_keeps_csv_in_small_chunks(aer_client, monkeypatch, tmp_path):
    output = tmp_path / "wells.csv"
    _stub_aer(monkeypatch, aer_client, CSV_FILE)

    aer_client.download_file(
        "https://example.org/x", output, use_cache=False, chunk_size=1
    )

    assert output.read_bytes() == CSV_FILE


def test_aer_download_keeps_earlier_file(aer_client, monkeypatch, tmp_path):
    output = tmp_path / "wells.csv"
    output.write_bytes(CSV_FILE)
    _stub_aer(monkeypatch, aer_client, HTML_PAGE)

    with pytest.raises(CanadaAERError):
        aer_client.download_file("https://example.org/x", output, use_cache=False)

    assert output.read_bytes() == CSV_FILE


def test_aer_download_refuses_empty_reply(aer_client, monkeypatch, tmp_path):
    output = tmp_path / "wells.csv"
    _stub_aer(monkeypatch, aer_client, b"")

    with pytest.raises(CanadaAERError, match="empty"):
        aer_client.download_file("https://example.org/x", output, use_cache=False)

    assert not output.exists()


def test_aer_download_does_not_cache_web_page(aer_client, monkeypatch, tmp_path):
    url = "https://example.org/x"
    _stub_aer(monkeypatch, aer_client, HTML_PAGE)

    with pytest.raises(CanadaAERError):
        aer_client.download_file(url, tmp_path / "a.csv", use_cache=True)

    assert aer_client.file_cache.get_cached_file(url) is None


def test_aer_download_accepts_csv(aer_client, monkeypatch, tmp_path):
    output = tmp_path / "wells.csv"
    _stub_aer(monkeypatch, aer_client, CSV_FILE)

    assert aer_client.download_file("https://example.org/x", output, use_cache=False)
    assert output.read_bytes() == CSV_FILE
    assert list(tmp_path.glob("*.part")) == []


def test_aer_well_infrastructure_reports_web_page(aer_client, monkeypatch, tmp_path):
    _stub_aer(monkeypatch, aer_client, HTML_PAGE)

    with pytest.raises(CanadaAERError, match="HTML page") as excinfo:
        aer_client.download_well_infrastructure(output_dir=tmp_path, use_cache=False)

    assert "/PublicData/WellInfrastructure" in str(excinfo.value)


# ---------------------------------------------------------------------------
# British Columbia (BCER)
# ---------------------------------------------------------------------------


@pytest.fixture
def bcer_client():
    with BCERClient(rate_limit=1000) as client:
        client.cache_enabled = False
        yield client


def test_bcer_query_refuses_web_page(bcer_client, monkeypatch):
    monkeypatch.setattr(
        bcer_client, "_make_request", lambda *a, **k: FakeResponse(HTML_PAGE)
    )

    with pytest.raises(CanadaBCERError, match="HTML page") as excinfo:
        bcer_client._query_feature_service(
            BCERClient.FEATURE_SERVICES["wells"], use_cache=False
        )

    assert (
        "https://maps.bcer.gov.bc.ca/arcgis/rest/services/BCER_WELLS/FeatureServer/0/query"
        in str(excinfo.value)
    )


def test_bcer_query_accepts_json(bcer_client, monkeypatch):
    body = b'{"features": [{"attributes": {"WA_NUM": 1}}]}'
    monkeypatch.setattr(
        bcer_client, "_make_request", lambda *a, **k: FakeResponse(body)
    )

    features = bcer_client._query_feature_service(
        BCERClient.FEATURE_SERVICES["wells"], use_cache=False
    )

    assert features == [{"attributes": {"WA_NUM": 1}}]
