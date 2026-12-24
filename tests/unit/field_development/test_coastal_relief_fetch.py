"""Offline tests for fetching a planned CRM subset and recording its hash.

No network: a fake session stands in for the NOAA THREDDS server. The body
below is a synthetic stand-in shaped like a DAP2 ASCII response (OPeNDAP User
Guide, https://opendap.github.io/documentation/UserGuideComprehensive.html,
accessed 2026-10-19). Its values are not NOAA data and not measured elevations.
"""

import hashlib
import json
from datetime import datetime, timezone

import pytest

from worldenergydata.field_development.coastal_relief import (
    CrmSubsetReceipt,
    CrmVolume,
    IndexRange,
    fetch_crm_subset,
    plan_crm_subset,
)
from worldenergydata.field_development.terrain import TerrainFetchError

SYNTHETIC_BODY = b"Dataset {\n    Float32 z[y = 1][x = 1];\n} crm_vol3.nc;\n---\n0.0\n"
FIXED_NOW = datetime(2026, 12, 24, 22, 0, 0, tzinfo=timezone.utc)

VOLUME = CrmVolume(
    "crm_vol3",
    "https://www.ngdc.noaa.gov/thredds/fileServer/crm/crm_vol3.nc",
    "https://www.ngdc.noaa.gov/thredds/dodsC/crm/crm_vol3.nc",
)


def planned_url() -> str:
    one = IndexRange(start=0, stop=0, stride=1, length=1)
    return plan_crm_subset(VOLUME, one, one, grid_name="z", max_cells=1)


class FakeResponse:
    def __init__(self, body: bytes, status_code: int = 200):
        self.body = body
        self.status_code = status_code
        self.closed = False

    def iter_content(self, chunk_size: int):
        for start in range(0, len(self.body), chunk_size):
            yield self.body[start : start + chunk_size]

    def close(self) -> None:
        self.closed = True


class FakeSession:
    def __init__(self, response: FakeResponse):
        self.response = response
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def fetch(tmp_path, body=SYNTHETIC_BODY, status=200, url=None, max_bytes=1024):
    session = FakeSession(FakeResponse(body, status))
    receipt = fetch_crm_subset(
        url or planned_url(),
        tmp_path / "subset.ascii",
        max_bytes=max_bytes,
        timeout=30,
        session=session,
        now=lambda: FIXED_NOW,
    )
    return receipt, session


def test_fetch_writes_subset_and_records_hash(tmp_path):
    receipt, session = fetch(tmp_path)
    out = tmp_path / "subset.ascii"
    assert out.read_bytes() == SYNTHETIC_BODY
    assert isinstance(receipt, CrmSubsetReceipt)
    assert receipt.sha256 == hashlib.sha256(SYNTHETIC_BODY).hexdigest()
    assert receipt.size_bytes == len(SYNTHETIC_BODY)
    assert receipt.url == planned_url()
    assert receipt.retrieved_at == "2026-12-24T22:00:00Z"
    assert receipt.path == out
    url, kwargs = session.calls[0]
    assert url == planned_url()
    assert kwargs["stream"] is True
    assert kwargs["allow_redirects"] is False
    assert kwargs["timeout"] == 30


def test_receipt_round_trips_as_json(tmp_path):
    receipt, _ = fetch(tmp_path)
    record = json.loads(json.dumps(receipt.to_dict()))
    assert record == {
        "source_id": "noaa_ncei_coastal_relief",
        "url": planned_url(),
        "filename": "subset.ascii",
        "size_bytes": len(SYNTHETIC_BODY),
        "sha256": hashlib.sha256(SYNTHETIC_BODY).hexdigest(),
        "retrieved_at": "2026-12-24T22:00:00Z",
    }


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org/thredds/dodsC/crm/crm_vol3.nc.ascii?z%5B0:1:0%5D",
        "https://www.ngdc.noaa.gov/thredds/fileServer/crm/crm_vol3.nc",
        "https://www.ngdc.noaa.gov/thredds/dodsC/crm/crm_vol3.nc",
        "https://www.ngdc.noaa.gov/thredds/dodsC/crm/crm_vol3.nc.ascii",
        "https://www.ngdc.noaa.gov/thredds/dodsC/crm/../x.nc.ascii?z",
    ],
)
def test_only_planned_crm_ascii_requests_are_fetched(tmp_path, url):
    with pytest.raises(ValueError):
        fetch(tmp_path, url=url)
    assert not (tmp_path / "subset.ascii").exists()


def test_existing_output_is_never_replaced(tmp_path):
    out = tmp_path / "subset.ascii"
    out.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        fetch(tmp_path)
    assert out.read_bytes() == b"keep"


def test_byte_budget_aborts_and_leaves_no_file(tmp_path):
    with pytest.raises(TerrainFetchError, match="max_bytes"):
        fetch(tmp_path, max_bytes=len(SYNTHETIC_BODY) - 1)
    assert not (tmp_path / "subset.ascii").exists()


@pytest.mark.parametrize("status", [302, 404, 500])
def test_non_200_refused(tmp_path, status):
    with pytest.raises(TerrainFetchError, match="HTTP"):
        fetch(tmp_path, status=status)
    assert not (tmp_path / "subset.ascii").exists()


def test_html_error_page_refused(tmp_path):
    with pytest.raises(TerrainFetchError, match="DAP"):
        fetch(tmp_path, body=b"<html><body>Error</body></html>")
    assert not (tmp_path / "subset.ascii").exists()


@pytest.mark.parametrize("budget", [0, -1, True, 1.5])
def test_invalid_byte_budget(tmp_path, budget):
    with pytest.raises(ValueError):
        fetch(tmp_path, max_bytes=budget)
