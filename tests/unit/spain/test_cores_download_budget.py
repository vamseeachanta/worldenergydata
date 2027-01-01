"""Aggregate download byte budget for the CORES workbooks (#1164).

Synthetic bodies only: the oil reply is 10 bytes and the gas reply 7 bytes,
so the whole refresh reads 17 bytes. Hand arithmetic for each case:

* budget 17: oil may read 17, gas may read 17 - 10 = 7 -> both succeed;
* budget 16: gas may read 16 - 10 = 6 < 7 -> gas raises, no gas file;
* budget 10: after oil, 10 - 10 = 0 bytes remain -> no gas request starts.

These counts are caller-chosen software limits, not CORES rate limits.
"""

from __future__ import annotations

import datetime as dt
import http.server
import io
import sys
import threading

import numpy as np
import pytest

from worldenergydata.spain.production import cores_source
from worldenergydata.spain.production.cores_source import (
    DEFAULT_WORKBOOKS,
    CoresDownloadBudgetExceeded,
    CoresHttpResponse,
    CoresSourceError,
    CoresWorkbookSource,
)

OIL = b"o" * 10
GAS = b"g" * 7
XLSX = {"Content-Type": "application/vnd.ms-excel"}


def _source(tmp_path, bodies=None):
    """A source whose getter records (url, kwargs) and serves fixed bodies."""
    bodies = bodies or {"oil": OIL, "gas": GAS}
    calls = []

    def http_get(url, **kwargs):
        calls.append((url, kwargs))
        product = "oil" if url == DEFAULT_WORKBOOKS["oil"].source_url else "gas"
        return CoresHttpResponse(content=bodies[product], headers=XLSX)

    source = CoresWorkbookSource(
        cache_root=tmp_path, http_get=http_get, clock=lambda: "2026-12-24T00:00:00Z"
    )
    return source, calls


def _raw(tmp_path, product):
    return tmp_path / "raw" / DEFAULT_WORKBOOKS[product].filename


def test_exact_budget_passes_remaining_bytes_to_each_request(tmp_path):
    """Budget 17 = 10 + 7: the gas request is offered 17 - 10 = 7 bytes."""
    source, calls = _source(tmp_path)
    paths = source.download_all(validate_links=False, max_bytes=17)
    assert [kw["max_bytes"] for _, kw in calls] == [17, 7]
    assert paths["gas"].read_bytes() == GAS
    assert source.metadata()["workbooks"]["gas"]["byte_count"] == 7


def test_one_byte_short_raises_and_writes_no_gas_file(tmp_path):
    """Budget 16 leaves 6 bytes for the 7-byte gas reply."""
    source, _ = _source(tmp_path)
    with pytest.raises(CoresDownloadBudgetExceeded, match="6 bytes"):
        source.download_all(validate_links=False, max_bytes=16)
    assert not _raw(tmp_path, "gas").exists()
    assert not source.metadata_path.exists()


def test_spent_budget_starts_no_request(tmp_path):
    """Budget 10 is spent by oil; the gas request must not start."""
    source, calls = _source(tmp_path)
    with pytest.raises(CoresDownloadBudgetExceeded, match="spent"):
        source.download_all(validate_links=False, max_bytes=10)
    assert len(calls) == 1


def test_getter_ignoring_the_cap_is_still_refused(tmp_path):
    """A getter that returns 7 bytes when offered 5 cannot write the file."""
    source, _ = _source(tmp_path)
    with pytest.raises(CoresDownloadBudgetExceeded):
        source.download("gas", validate_links=False, max_bytes=5)
    assert not _raw(tmp_path, "gas").exists()


def test_cached_workbooks_cost_no_budget(tmp_path):
    """Reusing both cached files reads no network bytes, so budget 0 is enough."""
    source, calls = _source(tmp_path)
    source.download_all(validate_links=False)
    calls.clear()
    source.download_all(validate_links=False, max_bytes=0)
    assert calls == []


def test_no_budget_keeps_the_old_getter_signature(tmp_path):
    """Without max_bytes the getter gets only method=, as before."""
    source, calls = _source(tmp_path)
    source.download_all(validate_links=False)
    assert [kw for _, kw in calls] == [{"method": "GET"}, {"method": "GET"}]


def test_numpy_integer_budget_is_accepted(tmp_path):
    source, calls = _source(tmp_path)
    source.download("oil", validate_links=False, max_bytes=np.int32(10))
    assert calls[0][1]["max_bytes"] == 10
    assert type(calls[0][1]["max_bytes"]) is int


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        10.0,
        float("nan"),
        np.float64(10),
        "10",
        b"10",
        3 + 0j,
        dt.datetime(2026, 1, 1),
        dt.timedelta(seconds=10),
        np.ma.masked,
    ],
)
@pytest.mark.parametrize("method", ["download", "download_all"])
def test_non_integer_budget_is_refused_before_any_request(tmp_path, method, bad):
    source, calls = _source(tmp_path)
    args = ("oil",) if method == "download" else ()
    with pytest.raises(TypeError, match="max_bytes must be an integer"):
        getattr(source, method)(*args, validate_links=False, max_bytes=bad)
    assert calls == []


@pytest.mark.parametrize("method", ["download", "download_all"])
def test_negative_budget_is_refused(tmp_path, method):
    source, calls = _source(tmp_path)
    args = ("oil",) if method == "download" else ()
    with pytest.raises(ValueError, match="max_bytes must not be negative"):
        getattr(source, method)(*args, validate_links=False, max_bytes=-1)
    assert calls == []


@pytest.mark.parametrize("flag", ["force_refresh", "validate_links"])
@pytest.mark.parametrize("bad", [1, None, "yes", float("nan")])
def test_non_boolean_flags_are_refused(tmp_path, flag, bad):
    source, calls = _source(tmp_path)
    with pytest.raises(TypeError, match=f"{flag} must be a boolean"):
        source.download_all(**{flag: bad})
    with pytest.raises(TypeError, match=f"{flag} must be a boolean"):
        source.download("oil", **{flag: bad})
    assert calls == []


def test_numpy_boolean_flags_are_accepted(tmp_path):
    source, calls = _source(tmp_path)
    source.download_all(force_refresh=np.bool_(True), validate_links=np.bool_(False))
    assert len(calls) == 2


@pytest.mark.parametrize("bad", ["water", None, 0, b"oil"])
def test_unknown_product_is_refused(tmp_path, bad):
    source, calls = _source(tmp_path)
    with pytest.raises(CoresSourceError, match="product"):
        source.download(bad, validate_links=False)
    assert calls == []


class _Reply(io.BytesIO):
    status = 200
    headers = XLSX

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def test_urlopen_getter_reads_at_most_one_byte_past_the_cap(monkeypatch):
    """A 7-byte body offered 5 bytes: read(6) proves it is too large."""
    reads = []

    class Reply(_Reply):
        def read(self, size=-1):
            reads.append(size)
            return super().read(size)

    monkeypatch.setattr(cores_source, "urlopen", lambda *a, **k: Reply(GAS))
    with pytest.raises(CoresDownloadBudgetExceeded):
        cores_source._urlopen_get("https://example.invalid/x", max_bytes=5)
    assert reads == [6]
    monkeypatch.setattr(cores_source, "urlopen", lambda *a, **k: Reply(GAS))
    assert cores_source._urlopen_get("https://x.invalid", max_bytes=7).content == GAS


# --- Bounded reads (after-merge read of #2728, point 1) --------------------
#
# A reply with no Content-Length ends when the server closes the connection.
# For such a reply ``http.client`` hands ``read(n)`` to a buffered reader that
# allocates ``n`` bytes first, so ``read(max_bytes + 1)`` with a large cap the
# contract allows failed before any byte arrived. The getter now reads chunks
# of at most ``_READ_CHUNK`` (65 536) bytes.

_HUGE_CAPS = [sys.maxsize, 10**30, np.uint64(2**64 - 1), np.int64(2**63 - 1)]


@pytest.fixture
def local_server(monkeypatch):
    """A local HTTP/1.0 server: /nolen sends 7 bytes with no length header."""
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("no_proxy", "*")

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.ms-excel")
            if self.path == "/len":
                self.send_header("Content-Length", str(len(GAS)))
            self.end_headers()
            self.wfile.write(GAS)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.mark.parametrize("cap", _HUGE_CAPS, ids=repr)
@pytest.mark.parametrize("path", ["/nolen", "/len"])
def test_huge_cap_reads_a_reply_with_or_without_length(local_server, path, cap):
    reply = cores_source._urlopen_get(local_server + path, max_bytes=cap)
    assert reply.content == GAS


@pytest.mark.parametrize("cap", [6, 0])
def test_cap_still_refuses_a_reply_without_length(local_server, cap):
    with pytest.raises(CoresDownloadBudgetExceeded, match=f"of {cap} bytes"):
        cores_source._urlopen_get(local_server + "/nolen", max_bytes=cap)


def test_huge_cap_reads_in_bounded_chunks(monkeypatch):
    """7 bytes, cap sys.maxsize: read(65536) gets 7, read(65536) gets b''."""
    reads = []

    class Reply(_Reply):
        def read(self, size=-1):
            reads.append(size)
            return super().read(size)

    monkeypatch.setattr(cores_source, "urlopen", lambda *a, **k: Reply(GAS))
    reply = cores_source._urlopen_get("https://x.invalid", max_bytes=sys.maxsize)
    assert reply.content == GAS
    assert reads == [65536, 65536]


def test_multi_chunk_body_hits_the_cap_exactly(monkeypatch):
    """A 200 000-byte body over several chunks; hand arithmetic below.

    cap 200 000: 3 x 65 536 = 196 608, then min(65 536, 200 001 - 196 608)
    = 3 393 returns the last 3 392 bytes (200 000 in all), then read(1)
    returns b'' -> success.
    cap 150 000: 2 x 65 536 = 131 072, then 150 001 - 131 072 = 18 929
    -> 150 001 bytes > 150 000 -> refused, and no further read.
    """
    body = b"x" * 200_000
    reads = []

    class Reply(_Reply):
        def read(self, size=-1):
            reads.append(size)
            return super().read(size)

    monkeypatch.setattr(cores_source, "urlopen", lambda *a, **k: Reply(body))
    assert (
        cores_source._urlopen_get("https://x.invalid", max_bytes=200_000).content
        == body
    )
    assert reads == [65536, 65536, 65536, 3393, 1]
    reads.clear()
    monkeypatch.setattr(cores_source, "urlopen", lambda *a, **k: Reply(body))
    with pytest.raises(CoresDownloadBudgetExceeded, match="of 150000 bytes"):
        cores_source._urlopen_get("https://x.invalid", max_bytes=150_000)
    assert reads == [65536, 65536, 18929]


_BAD_CAPS = [
    (True, TypeError),
    (np.bool_(False), TypeError),
    (float("nan"), TypeError),
    (np.float64(7), TypeError),
    (np.timedelta64(7), TypeError),
    (dt.timedelta(days=1), TypeError),
    (dt.datetime(2026, 1, 1), TypeError),
    (np.datetime64(7, "s"), TypeError),
    (7j, TypeError),
    (np.complex128(7), TypeError),
    ("7", TypeError),
    (b"7", TypeError),
    (np.ma.masked, TypeError),
    (np.ma.array(7, mask=True), TypeError),
    (np.ma.array(7), TypeError),
    (np.array(7), TypeError),
    (-1, ValueError),
    (np.int64(-1), ValueError),
]


@pytest.mark.parametrize("bad, error", _BAD_CAPS, ids=lambda v: repr(v))
def test_urlopen_getter_refuses_a_bad_cap_before_any_request(monkeypatch, bad, error):
    opened = []
    monkeypatch.setattr(cores_source, "urlopen", lambda *a, **k: opened.append(a))
    with pytest.raises(error, match="max_bytes"):
        cores_source._urlopen_get("https://x.invalid", max_bytes=bad)
    assert opened == []


@pytest.mark.parametrize("bad", [np.ma.array(17, mask=True), np.array(17)], ids=repr)
def test_download_refuses_a_zero_dimensional_array_cap(tmp_path, bad):
    """A masked 0-d array used to pass as its hidden data value, 17."""
    source, calls = _source(tmp_path)
    with pytest.raises(TypeError, match="max_bytes must be an integer"):
        source.download_all(max_bytes=bad, validate_links=False)
    with pytest.raises(TypeError, match="max_bytes must be an integer"):
        source.download("gas", max_bytes=bad, validate_links=False)
    assert calls == []


@pytest.mark.parametrize(
    "bad", [None, b"https://x.invalid", True, float("nan")], ids=repr
)
@pytest.mark.parametrize("field", ["url", "method"])
def test_urlopen_getter_refuses_non_text_url_or_method(monkeypatch, field, bad):
    opened = []
    monkeypatch.setattr(cores_source, "urlopen", lambda *a, **k: opened.append(a))
    kwargs = {"url": "https://x.invalid", "method": "GET", field: bad}
    with pytest.raises(TypeError, match=f"{field} must be text"):
        cores_source._urlopen_get(kwargs.pop("url"), **kwargs)
    assert opened == []


def test_truncated_workbook_cannot_replace_a_cached_download(tmp_path, monkeypatch):
    source, _ = _source(tmp_path)
    path = source.download("oil", validate_links=False)
    metadata = source.metadata()

    class Truncated(_Reply):
        headers = {**XLSX, "Content-Length": "10"}

    monkeypatch.setattr(cores_source, "urlopen", lambda *a, **kw: Truncated(GAS))
    source = CoresWorkbookSource(cache_root=tmp_path)
    with pytest.raises(CoresSourceError, match="Content-Length"):
        source.download("oil", force_refresh=True, validate_links=False, max_bytes=10)
    assert path.read_bytes() == OIL
    assert source.metadata() == metadata
