"""Offline tests for fetching a planned CRM subset and recording its hash.

No network: a fake session stands in for the NOAA THREDDS server.
SYNTHETIC_BODY is synthetic, loosely modelled on NOAA's THREDDS ASCII reply;
its values are not NOAA data and not measured elevations. The recorded reply in
tests/fixtures/coastal_relief is NOAA's own answer to the planned volume 3
z[0:1:1][0:1:1] request, fetched 2026-12-25 with ``fetch_crm_subset``:
https://www.ngdc.noaa.gov/thredds/dodsC/crm/crm_vol3.nc.ascii?z%5B0:1:1%5D%5B0:1:1%5D
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from worldenergydata.field_development import coastal_relief
from worldenergydata.field_development.coastal_relief import (
    CrmSubsetReceipt,
    CrmVolume,
    IndexRange,
    fetch_crm_subset,
    plan_crm_subset,
)
from worldenergydata.field_development.terrain import TerrainFetchError

SYNTHETIC_BODY = b"""Dataset {
    Grid {
     ARRAY:
        Float32 z[y = 1][x = 1];
     MAPS:
        Float64 y[y = 1];
        Float64 x[x = 1];
    } z;
} crm_vol3.nc;
---------------------------------------------
z.z[1][1]
[0], 0.0
z.y[1]
0.0
z.x[1]
0.0
"""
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


@pytest.mark.parametrize(
    "budget",
    [
        float("nan"),
        None,
        np.int64(1024),
        np.bool_(True),
        np.timedelta64(1024, "s"),
        np.ma.masked,
        complex(1024, 0),
        datetime(2026, 12, 25, tzinfo=timezone.utc),
        "1024",
    ],
)
def test_unusual_byte_budgets_refused_before_any_request(tmp_path, budget):
    session = FakeSession(FakeResponse(SYNTHETIC_BODY))
    with pytest.raises(ValueError):
        fetch_crm_subset(
            planned_url(),
            tmp_path / "subset.ascii",
            max_bytes=budget,
            timeout=30,
            session=session,
            now=lambda: FIXED_NOW,
        )
    assert session.calls == []
    assert not (tmp_path / "subset.ascii").exists()


# Recorded NOAA reply (issue #935) and the receipt fetch_crm_subset gave for it.
RECORDED = Path(__file__).parents[2] / "fixtures" / "coastal_relief"
RECORDED_BODY = RECORDED / "crm_vol3_z_0-1_0-1.ascii"
RECORDED_RECEIPT = RECORDED / "crm_vol3_z_0-1_0-1.receipt.json"


def recorded_receipt() -> dict:
    return json.loads(RECORDED_RECEIPT.read_text(encoding="utf-8"))


def volume3_planned_url() -> str:
    # Axis lengths from NOAA's crm_vol3.nc.dds: z[y = 13201][x = 10801].
    rows = IndexRange(start=0, stop=1, stride=1, length=13201)
    columns = IndexRange(start=0, stop=1, stride=1, length=10801)
    # Two rows times two columns = four cells.
    return plan_crm_subset(VOLUME, rows, columns, grid_name="z", max_cells=4)


def test_recorded_reply_matches_its_receipt():
    body = RECORDED_BODY.read_bytes()
    receipt = recorded_receipt()
    assert receipt["url"] == volume3_planned_url()
    assert receipt["filename"] == RECORDED_BODY.name
    assert len(body) == receipt["size_bytes"] == 322
    assert hashlib.sha256(body).hexdigest() == receipt["sha256"]
    assert receipt["sha256"] == (
        "64ae01de27cdaf58a70f47ba28802216d469a6cc66d2eeda55e49b069fa59a5b"
    )


def test_recorded_reply_is_the_thredds_dds_first_form():
    lines = RECORDED_BODY.read_bytes().decode("iso-8859-1").splitlines()
    assert lines[:4] == [
        "Dataset {",
        "    Grid {",
        "     ARRAY:",
        "        Float32 z[y = 2][x = 2];",
    ]
    assert "} crm/crm_vol3.nc;" in lines
    assert "-" * 45 in lines
    for section in ("z.z[2][2]", "z.y[2]", "z.x[2]"):
        assert section in lines


@pytest.mark.parametrize("chunk", [1, 9, 64 * 1024])
def test_fetching_recorded_reply_reproduces_receipt(tmp_path, chunk):
    body = RECORDED_BODY.read_bytes()

    class ChunkedResponse(FakeResponse):
        def iter_content(self, chunk_size):
            return super().iter_content(chunk)

    session = FakeSession(ChunkedResponse(body))
    receipt = fetch_crm_subset(
        volume3_planned_url(),
        tmp_path / RECORDED_BODY.name,
        max_bytes=len(body),
        timeout=60,
        session=session,
        now=lambda: datetime(2026, 12, 25, 9, 46, 41, tzinfo=timezone.utc),
    )
    assert receipt.to_dict() == {
        key: value
        for key, value in recorded_receipt().items()
        if key not in {"content_type", "intended_use"}
    }


def test_guide_ascii_form_without_dds_is_refused(tmp_path):
    # OPeNDAP User Guide 4.3.1: the ASCII response carries no DDS. Built from
    # the recorded reply with its DDS block and separator removed.
    text = RECORDED_BODY.read_bytes()
    no_dds = text.split(b"-" * 45 + b"\n", 1)[1]
    assert no_dds.startswith(b"z.z[2][2]")
    with pytest.raises(TerrainFetchError, match="DAP"):
        fetch(tmp_path, body=no_dds)
    assert not (tmp_path / "subset.ascii").exists()


def test_header_check_cites_the_thredds_reply_not_the_guide():
    source = Path(coastal_relief.__file__).read_text(encoding="utf-8")
    assert "A DAP2 ASCII response opens with the request's DDS" not in source
    assert volume3_planned_url() in coastal_relief.__doc__


@pytest.mark.parametrize(
    "damage",
    [
        lambda b: b[:157],
        lambda b: b.replace(b"-" * 45, b""),
        lambda b: b.replace(b"[x = 2]", b"[x = 1]"),
        lambda b: b.replace(b"z.z[2][2]", b"z.z[1][2]"),
        lambda b: b.replace(b"[1], -989.6, -993.4", b""),
        lambda b: b.replace(b", -993.4", b""),
        lambda b: b.replace(b"-993.4", b"error"),
        lambda b: b.split(b"z.x[2]")[0],
    ],
)
def test_incomplete_crm_reply_leaves_no_file(tmp_path, damage):
    with pytest.raises(TerrainFetchError):
        fetch(
            tmp_path, body=damage(RECORDED_BODY.read_bytes()), url=volume3_planned_url()
        )
    assert not (tmp_path / "subset.ascii").exists()


def test_crm_reply_must_match_requested_shape(tmp_path):
    with pytest.raises(TerrainFetchError):
        fetch(tmp_path, body=RECORDED_BODY.read_bytes(), url=planned_url())
    assert not (tmp_path / "subset.ascii").exists()
