"""NUPRC PDF downloads respect one caller byte budget per client (#1164).

Budget arithmetic, specified independently of the code: with a budget B and
earlier replies of total length S, the next PDF may read at most B - S bytes;
when B - S is 0 no request starts. Synthetic 10-byte replies make the edges
easy to check: B = 20 allows two replies exactly, B = 19 refuses the second.
"""

import datetime as dt
import math
from unittest.mock import patch

import numpy as np
import pytest

from worldenergydata.west_africa.nigeria.nuprc_client import (
    NuprcAPIError,
    NuprcClient,
    NuprcDownloadBudgetExceeded,
)

REQUESTS = "worldenergydata.west_africa.nigeria.nuprc_client.requests"
PDF = b"%PDF-1.4 x"  # 10 bytes


class FakeResponse:
    """Streamed reply that records how many bytes the client pulled."""

    def __init__(self, body=PDF, status_code=200):
        self.status_code = status_code
        self.body = body
        self.pulled = 0
        self.closed = False

    @property
    def content(self):
        raise AssertionError("a budgeted download must stream, not read .content")

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self.body), chunk_size):
            chunk = self.body[i : i + chunk_size]
            self.pulled += len(chunk)
            yield chunk

    def close(self):
        self.closed = True


def _client(budget, **kwargs):
    return NuprcClient(max_total_bytes=budget, max_retries=0, **kwargs)


@patch(REQUESTS)
def test_budget_exactly_spent_allows_both_then_starts_no_request(mock_requests):
    mock_requests.get.side_effect = [FakeResponse(), FakeResponse()]
    client = _client(20, cache_enabled=False)
    assert client.download_pdf("https://example.com/a.pdf") == PDF
    assert client.download_pdf("https://example.com/b.pdf") == PDF
    assert client.bytes_read == 20
    with pytest.raises(NuprcDownloadBudgetExceeded):
        client.download_pdf("https://example.com/c.pdf")
    assert mock_requests.get.call_count == 2
    assert mock_requests.get.call_args.kwargs["stream"] is True


@patch(REQUESTS)
def test_one_byte_short_refuses_second_reply_and_caches_nothing(mock_requests):
    second = FakeResponse(body=PDF * 100)
    mock_requests.get.side_effect = [FakeResponse(), second]
    client = _client(19, cache_enabled=True)
    client.download_pdf("https://example.com/a.pdf")
    with pytest.raises(NuprcDownloadBudgetExceeded) as exc:
        client.download_pdf("https://example.com/b.pdf")
    assert isinstance(exc.value, NuprcAPIError)
    # Only the 9 remaining bytes plus one probe byte may be pulled.
    assert second.pulled <= 10
    assert second.closed
    assert list(client._cache.values()) == [PDF]


@patch(REQUESTS)
def test_zero_budget_starts_no_request(mock_requests):
    client = _client(0)
    with pytest.raises(NuprcDownloadBudgetExceeded):
        client.download_pdf("https://example.com/a.pdf")
    mock_requests.get.assert_not_called()


@patch(REQUESTS)
def test_cache_hit_costs_nothing_on_a_spent_budget(mock_requests):
    mock_requests.get.side_effect = [FakeResponse()]
    client = _client(np.int32(10), cache_enabled=True)
    url = "https://example.com/a.pdf"
    assert client.download_pdf(url) == PDF
    assert client.download_pdf(url) == PDF
    assert client.bytes_read == 10
    assert mock_requests.get.call_count == 1


@patch(REQUESTS)
def test_retried_error_reply_body_is_not_counted(mock_requests):
    bad = FakeResponse(body=b"x" * 50, status_code=503)
    mock_requests.get.side_effect = [bad, FakeResponse()]
    client = NuprcClient(max_total_bytes=10, max_retries=1, cache_enabled=False)
    assert client.download_pdf("https://example.com/a.pdf") == PDF
    assert bad.pulled == 0 and bad.closed


@patch(REQUESTS)
def test_unbudgeted_download_is_unchanged(mock_requests):
    mock_requests.get.return_value.status_code = 200
    mock_requests.get.return_value.content = PDF
    client = NuprcClient(cache_enabled=False)
    assert client.download_pdf("https://example.com/a.pdf") == PDF
    assert "stream" not in mock_requests.get.call_args.kwargs


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        1.0,
        math.nan,
        "10",
        b"10",
        10j,
        dt.timedelta(1),
        dt.datetime(2026, 1, 1),
        np.ma.masked,
    ],
)
def test_budget_refuses_non_integers(bad):
    with pytest.raises(TypeError):
        NuprcClient(max_total_bytes=bad)


def test_budget_refuses_negative():
    with pytest.raises(ValueError):
        NuprcClient(max_total_bytes=-1)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"cache_enabled": 1},
        {"cache_enabled": None},
        {"max_retries": True},
        {"max_retries": -1},
        {"max_retries": 1.5},
        {"timeout": True},
        {"timeout": 0},
        {"timeout": math.nan},
        {"timeout": "30"},
        {"base_url": None},
        {"base_url": " "},
    ],
)
def test_other_constructor_inputs_refused(kwargs):
    with pytest.raises((TypeError, ValueError)):
        NuprcClient(**kwargs)


def test_other_constructor_inputs_accept_numpy_types():
    client = NuprcClient(
        cache_enabled=np.bool_(False), max_retries=np.int32(1), timeout=np.float64(2.5)
    )
    assert client.cache_enabled is False and client.max_retries == 1


@pytest.mark.parametrize("url", [None, b"https://x/a.pdf", "", "   ", 5, math.nan])
@patch(REQUESTS)
def test_download_refuses_malformed_url(mock_requests, url):
    client = _client(10)
    with pytest.raises((TypeError, ValueError)):
        client.download_pdf(url)
    mock_requests.get.assert_not_called()
