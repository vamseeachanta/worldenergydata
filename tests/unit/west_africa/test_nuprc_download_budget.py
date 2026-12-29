"""NUPRC PDF downloads respect one caller byte budget per client (#1164).

Budget arithmetic, specified independently of the code: with a budget B and
earlier replies of total length S, the next PDF may read B - S bytes plus
one probe byte. When B - S is 0 no request starts. Synthetic replies make the edges
easy to check: B = 20 allows two replies exactly, B = 19 refuses the second.
"""

import datetime as dt
import math
from unittest.mock import patch

import numpy as np
import pytest
from requests import Response

from worldenergydata.west_africa.nigeria.nuprc_client import (
    NuprcAPIError,
    NuprcClient,
    NuprcDownloadBudgetExceeded,
)

REQUESTS = "worldenergydata.west_africa.nigeria.nuprc_client.requests"
PDF = b"%PDF-1.4 x"  # 10 bytes


class FakeResponse(Response):
    """Streamed reply that records how many bytes the client pulled."""

    def __init__(self, body=PDF, status_code=200):
        super().__init__()
        self.raw = self
        self.status_code = status_code
        self.body = body
        self.pulled = 0
        self.closed = False

    @property
    def content(self):
        raise AssertionError("a budgeted download must stream, not read .content")

    def read(self, size, decode_content=True):
        chunk = self.body[self.pulled : self.pulled + size]
        self.pulled += len(chunk)
        return chunk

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


@pytest.mark.parametrize("budget", [65536, 70000])
@patch(REQUESTS)
def test_multichunk_overflow_pulls_only_one_probe_byte(mock_requests, budget):
    reply = FakeResponse(body=b"x" * 131072)
    mock_requests.get.return_value = reply
    client = _client(budget)
    with pytest.raises(NuprcDownloadBudgetExceeded):
        client.download_pdf("https://example.com/a.pdf")
    assert reply.pulled == client.bytes_read == budget + 1
    assert reply.closed and not client._cache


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


@pytest.mark.parametrize("name", ["max_total_bytes", "max_retries"])
def test_masked_scalar_integer_is_missing(name):
    with pytest.raises(TypeError, match=name):
        NuprcClient(**{name: np.ma.array(70000, mask=True)})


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


# --- #2752 follow-up: a reply that breaks off partway is still charged ---
#
# Arithmetic, worked by hand: budget B, a broken reply that took k bytes off
# the wire before raising, then retries.  Each retry may read only B - k bytes
# (plus one probe byte to detect overflow).  B = 1000, k = 900: the retry gets
# 100 left, reads 101 and is refused, bytes_read = 900 + 101 = 1001.
# B = 1399, k = 400, then a full 1000-byte reply: 999 left, 1000 > 999, so it
# is refused with bytes_read = 400 + 1000 = 1400.


class BrokenResponse(FakeResponse):
    """Reply whose connection drops after ``received`` wire bytes.

    Like urllib3, the bytes of the unfinished chunk are lost: the error is
    raised before they are yielded.  ``raw.tell()`` reports ``told``.
    """

    def __init__(self, received, told="received", yielded=0):
        super().__init__(body=b"x" * yielded)
        self.received = received
        self.told = received if told == "received" else told

    def tell(self):
        return self.told

    def read(self, size, decode_content=True):
        from requests.exceptions import ChunkedEncodingError

        if chunk := super().read(size, decode_content):
            return chunk
        self.pulled = self.received
        raise ChunkedEncodingError("Connection broken: IncompleteRead")


@patch(REQUESTS)
def test_broken_reply_bytes_are_charged_before_the_retry(mock_requests):
    first = BrokenResponse(900)
    second = FakeResponse(body=b"x" * 1000)
    mock_requests.get.side_effect = [first, second]
    client = NuprcClient(max_total_bytes=1000, max_retries=2, cache_enabled=False)
    with pytest.raises(NuprcDownloadBudgetExceeded):
        client.download_pdf("https://example.com/a.pdf")
    assert first.closed and second.closed
    assert second.pulled == 101
    assert client.bytes_read == 1001
    assert mock_requests.get.call_count == 2


@patch(REQUESTS)
def test_broken_then_complete_reply_cannot_exceed_budget(mock_requests):
    mock_requests.get.side_effect = [
        BrokenResponse(400),
        FakeResponse(body=b"x" * 1000),
    ]
    client = NuprcClient(max_total_bytes=1399, max_retries=1, cache_enabled=False)
    with pytest.raises(NuprcDownloadBudgetExceeded):
        client.download_pdf("https://example.com/a.pdf")
    assert client.bytes_read == 1400


@patch(REQUESTS)
def test_broken_reply_counts_only_unyielded_bytes(mock_requests):
    # 300 bytes yielded, 700 more received and lost: 1000 in all.
    mock_requests.get.side_effect = [BrokenResponse(1000, yielded=300)]
    client = NuprcClient(max_total_bytes=5000, max_retries=0, cache_enabled=False)
    with pytest.raises(NuprcAPIError):
        client.download_pdf("https://example.com/a.pdf")
    assert client.bytes_read == 1000


@patch(REQUESTS)
def test_broken_reply_with_numpy_tell_is_charged(mock_requests):
    mock_requests.get.side_effect = [BrokenResponse(0, told=np.int64(900))]
    client = NuprcClient(max_total_bytes=1000, max_retries=0, cache_enabled=False)
    with pytest.raises(NuprcAPIError):
        client.download_pdf("https://example.com/a.pdf")
    assert client.bytes_read == 900


@pytest.mark.parametrize(
    "told",
    [
        0,
        None,
        math.nan,
        900.0,
        True,
        np.bool_(True),
        np.timedelta64(900),
        np.datetime64("2026-01-01"),
        np.ma.masked,
        900j,
        "900",
        -1,
    ],
)
@patch(REQUESTS)
def test_broken_reply_without_usable_tell_spends_the_budget(mock_requests, told):
    # No trustworthy count: charge the rest of the budget plus the probe byte,
    # 0 + 1000 + 1 = 1001, so no retry may start.
    mock_requests.get.side_effect = [BrokenResponse(900, told=told)]
    client = NuprcClient(max_total_bytes=1000, max_retries=2, cache_enabled=False)
    with pytest.raises(NuprcDownloadBudgetExceeded):
        client.download_pdf("https://example.com/a.pdf")
    assert client.bytes_read == 1001
    assert mock_requests.get.call_count == 1


@pytest.mark.parametrize(
    "told,headers",
    [
        (299, {}),
        (300, {}),
        (301, {"Transfer-Encoding": "chunked"}),
        (301, {"Content-Encoding": "gzip"}),
    ],
)
@patch(REQUESTS)
def test_unreliable_count_after_a_partial_read_spends_budget(
    mock_requests, told, headers
):
    broken = BrokenResponse(900, told=told, yielded=300)
    broken.headers.update(headers)
    mock_requests.get.side_effect = [broken]
    client = NuprcClient(max_total_bytes=1000, max_retries=1)
    with pytest.raises(NuprcDownloadBudgetExceeded):
        client.download_pdf("https://example.com/a.pdf")
    assert client.bytes_read == 1001
    assert mock_requests.get.call_count == 1


@patch(REQUESTS)
def test_broken_reply_without_raw_spends_the_budget(mock_requests):
    broken = BrokenResponse(900)
    del broken.raw
    mock_requests.get.side_effect = [broken]
    client = NuprcClient(max_total_bytes=1000, max_retries=2, cache_enabled=False)
    with pytest.raises(NuprcDownloadBudgetExceeded):
        client.download_pdf("https://example.com/a.pdf")
    assert client.bytes_read == 1001


def test_real_socket_reply_that_breaks_off_is_charged():
    """A local server announces 5000 bytes, sends 900, then shuts the socket."""
    import socket
    import threading

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)
    srv.settimeout(5)

    def serve():
        for _ in range(3):
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            conn.recv(65536)
            conn.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Length: 5000\r\n\r\n" + b"x" * 900
            )
            conn.shutdown(socket.SHUT_RDWR)
            conn.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    url = "http://127.0.0.1:%d/a.pdf" % srv.getsockname()[1]
    client = NuprcClient(
        max_total_bytes=1000, max_retries=2, cache_enabled=False, timeout=5
    )
    try:
        with pytest.raises(NuprcDownloadBudgetExceeded):
            client.download_pdf(url)
    finally:
        srv.close()
    # 900 lost on the first attempt, then 100 left: 101 read and refused.
    assert client.bytes_read == 1001


@pytest.mark.parametrize(
    "budget,sent,retry,stall",
    [(1000, 900, 1000, False), (1000, 900, 1000, True), (70000, 69000, 4000, False)],
)
def test_interrupted_chunk_cannot_fund_a_retry(budget, sent, retry, stall):
    """The interrupted read can leave raw.tell() at zero or at 65,536."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    done = threading.Event()
    requests_seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests_seen.append(self.path)
            self.send_response(200)
            if len(requests_seen) == 1:
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                self.wfile.write(f"{budget:x}\r\n".encode() + b"x" * sent)
                if stall:
                    done.wait(5)
            else:
                self.send_header("Content-Length", str(retry))
                self.end_headers()
                self.wfile.write(b"y" * retry)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        client = NuprcClient(max_total_bytes=budget, max_retries=1, timeout=0.3)
        try:
            with pytest.raises(NuprcDownloadBudgetExceeded):
                client.download_pdf(f"http://127.0.0.1:{server.server_port}/a.pdf")
        finally:
            done.set()
            server.shutdown()
            thread.join()
    assert requests_seen == ["/a.pdf"]
    assert client.bytes_read == budget + 1
    assert not client._cache
