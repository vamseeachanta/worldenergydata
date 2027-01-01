"""Byte budget over one NSTA download (#1164); offline, synthetic replies.

Rule: before each request ``remaining = max_total_bytes - bytes already read``;
no request starts when ``remaining <= 0``; a reply longer than ``remaining``
raises and writes no cache file. With page lengths L1 and L2 a budget of
L1 + L2 succeeds and L1 + L2 - 1 fails.
"""

import datetime as dt
import json

import numpy as np
import pytest

from worldenergydata.ukcs.production import nsta_client
from worldenergydata.ukcs.production.nsta_client import (
    NSTAClient,
    NSTADownloadBudgetExceeded,
)

PAGE_1 = json.dumps(
    {"features": [{"attributes": {"FIELDNAME": "A"}}], "exceededTransferLimit": True}
).encode()
PAGE_2 = json.dumps({"features": [{"attributes": {"FIELDNAME": "B"}}]}).encode()
L1, L2 = len(PAGE_1), len(PAGE_2)
CSV = b"FieldName,Year\nA,2022\n"


class _Reply:
    def __init__(self, body):
        self.body = body
        self.closed = False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        for i in range(0, len(self.body), chunk_size):
            yield self.body[i : i + chunk_size]

    def close(self):
        self.closed = True


class _Requests:
    def __init__(self, *bodies):
        self.bodies = list(bodies)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(kwargs)
        return _Reply(self.bodies.pop(0))


@pytest.fixture
def fake(monkeypatch):
    def install(*bodies):
        stub = _Requests(*bodies)
        monkeypatch.setattr(nsta_client, "requests", stub)
        return stub

    return install


def _cache(tmp_path):
    return tmp_path / "nsta_production_2022_monthly.csv"


@pytest.mark.parametrize("budget", [L1 + L2, np.int32(L1 + L2), np.int64(10**6)])
def test_budget_on_or_above_both_pages_reads_both(fake, tmp_path, budget):
    stub = fake(PAGE_1, PAGE_2)
    df = NSTAClient(cache_dir=str(tmp_path)).download(2022, max_total_bytes=budget)
    assert df["FIELDNAME"].tolist() == ["A", "B"]
    assert all(call["stream"] is True for call in stub.calls)
    assert _cache(tmp_path).is_file()


def test_second_page_reads_only_what_the_first_left(fake, tmp_path):
    stub = fake(PAGE_1, PAGE_2)
    with pytest.raises(NSTADownloadBudgetExceeded):
        NSTAClient(cache_dir=str(tmp_path)).download(2022, max_total_bytes=L1 + 1)
    assert len(stub.calls) == 2
    assert not _cache(tmp_path).exists()


def test_one_byte_short_writes_no_cache(fake, tmp_path):
    fake(PAGE_1, PAGE_2)
    with pytest.raises(NSTADownloadBudgetExceeded):
        NSTAClient(cache_dir=str(tmp_path)).download(2022, max_total_bytes=L1 + L2 - 1)
    assert not _cache(tmp_path).exists()


def test_spent_budget_starts_no_further_request(fake, tmp_path):
    stub = fake(PAGE_1, PAGE_2)
    with pytest.raises(NSTADownloadBudgetExceeded, match="spent"):
        NSTAClient(cache_dir=str(tmp_path)).download(2022, max_total_bytes=L1)
    assert len(stub.calls) == 1


def test_zero_budget_starts_no_request(fake, tmp_path):
    stub = fake(PAGE_1)
    with pytest.raises(NSTADownloadBudgetExceeded):
        NSTAClient(cache_dir=str(tmp_path)).download(2022, max_total_bytes=0)
    assert stub.calls == []


def test_cache_hit_costs_nothing(fake, tmp_path):
    stub = fake()
    _cache(tmp_path).write_text("FIELDNAME\nA\n")
    df = NSTAClient(cache_dir=str(tmp_path)).download(2022, max_total_bytes=0)
    assert df["FIELDNAME"].tolist() == ["A"] and stub.calls == []


@pytest.mark.parametrize("extra, ok", [(0, True), (-1, False)])
def test_csv_url_is_capped_too(fake, tmp_path, extra, ok):
    fake(CSV)
    client = NSTAClient(cache_dir=str(tmp_path), base_url="https://x.test/{year}.csv")
    if ok:
        assert client.download(2022, max_total_bytes=len(CSV) + extra).shape == (1, 2)
    else:
        with pytest.raises(NSTADownloadBudgetExceeded):
            client.download(2022, max_total_bytes=len(CSV) + extra)
        assert not _cache(tmp_path).exists()


BAD = [
    True,
    np.bool_(False),
    1.0,
    float("nan"),
    "10",
    "no-such-codec",
    b"10",
    1j,
    None,
    dt.timedelta(1),
    dt.datetime(2022, 1, 1),
    np.ma.masked,
    -1,
]


@pytest.mark.parametrize(
    "name",
    ["year", "max_records", "max_total_bytes", "force_refresh", "dataset", "encoding"],
)
@pytest.mark.parametrize("value", BAD + ["", " "])
def test_malformed_inputs_refused_before_any_request(fake, tmp_path, name, value):
    if value is None and name in ("max_records", "max_total_bytes"):
        pytest.skip("None means no cap")
    if name == "force_refresh" and isinstance(value, (bool, np.bool_)):
        pytest.skip("a boolean is valid here")
    if name == "dataset" and value in ("10", "no-such-codec"):
        pytest.skip("any non-blank text names a dataset")
    stub = fake()
    kwargs = {"year": 2022, name: value}
    with pytest.raises((TypeError, ValueError), match=f"^{name} "):
        NSTAClient(cache_dir=str(tmp_path)).download(**kwargs)
    assert stub.calls == []


def test_numpy_year_and_record_cap_are_accepted(fake, tmp_path):
    stub = fake(PAGE_1)
    client = NSTAClient(cache_dir=str(tmp_path))
    df = client.download(np.int32(2022), max_records=np.int64(1), max_total_bytes=L1)
    assert df["FIELDNAME"].tolist() == ["A"]
    assert stub.calls[0]["params"]["where"] == "PERIODYR = '2022'"
