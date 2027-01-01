"""EIA bulk files: offline tests on small synthetic archives."""

import json
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import requests

from worldenergydata.eia import bulk
from worldenergydata.eia.client import EIAFeedError
from worldenergydata.eia.ingestion import EIAIngestionSync


def _series(series_id, data, frequency="W"):
    return {
        "series_id": series_id,
        "name": f"{series_id} name",
        "units": "Thousand Barrels",
        "f": frequency,
        "data": data,
    }


ENTRIES = [
    _series("PET.STOCKS.W", [["20261211", 422481], ["20261204", 424555]]),
    _series("PET.IMPORTS.W", [["20261211", None], ["20261204", "W"]]),
    _series("PET.RETAIL.W", [["20261214", 3.1]]),
    _series("PET.STOCKS.M", [["202611", 1]], "M"),
    {"category_id": 1, "parent_category_id": 0, "name": "Summary", "childseries": []},
    {
        "category_id": 2,
        "parent_category_id": 1,
        "name": "Weekly Supply Estimates",
        "childseries": [],
    },
    {
        "category_id": 3,
        "parent_category_id": 2,
        "name": "U.S.",
        "childseries": ["PET.STOCKS.W", "PET.STOCKS.M"],
    },
    # The same series appears under a second branch of the same feed.
    {
        "category_id": 4,
        "parent_category_id": 2,
        "name": "by Data Series",
        "childseries": ["PET.STOCKS.W", "PET.IMPORTS.W"],
    },
    {
        "category_id": 5,
        "parent_category_id": 1,
        "name": "Prices",
        "childseries": ["PET.RETAIL.W"],
    },
]


def _archive(path: Path, entries=ENTRIES) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("PET.txt", "\n".join(json.dumps(e) for e in entries))
    return path


def test_feed_holds_each_weekly_series_of_the_category_once(tmp_path):
    path = _archive(tmp_path / "PET.zip")
    records = bulk.weekly_feed_records(path, "Weekly Supply Estimates")
    assert [(r["period"], r["series"], r["value"]) for r in records] == [
        ("2026-12-04", "IMPORTS", None),
        ("2026-12-04", "STOCKS", 424555.0),
        ("2026-12-11", "IMPORTS", None),
        ("2026-12-11", "STOCKS", 422481.0),
    ]
    assert records[1]["units"] == "Thousand Barrels"


def test_start_date_limits_the_records(tmp_path):
    path = _archive(tmp_path / "PET.zip")
    category = "Weekly Supply Estimates"
    assert len(bulk.weekly_feed_records(path, category, "2026-12-11")) == 2
    assert bulk.weekly_feed_records(path, category, "2027-01-01") == []


def test_frozen_bytes_read_like_the_file(tmp_path):
    path = _archive(tmp_path / "PET.zip")
    category = "Weekly Supply Estimates"
    from_bytes = bulk.weekly_feed_records(path.read_bytes(), category)
    assert from_bytes == bulk.weekly_feed_records(path, category)
    assert list(bulk.read_bulk(path.read_bytes())) == list(bulk.read_bulk(path))


@pytest.mark.parametrize(
    "source",
    [
        None,
        True,
        np.bool_(True),
        7,
        np.int32(7),
        1.5,
        float("nan"),
        1j,
        datetime(2026, 12, 24),
        timedelta(days=1),
        [b"PK"],
    ],
)
def test_source_that_is_not_a_path_or_bytes_is_refused(source):
    with pytest.raises(TypeError, match="path or bytes"):
        list(bulk.read_bulk(source))


@pytest.mark.parametrize("source", [b"", b"not a zip file"])
def test_malformed_bytes_are_a_feed_error(source):
    with pytest.raises(EIAFeedError, match="not a zip file"):
        list(bulk.read_bulk(source))


def test_renamed_category_is_an_error_not_an_empty_feed(tmp_path):
    path = _archive(tmp_path / "PET.zip")
    with pytest.raises(EIAFeedError, match="found 0"):
        bulk.weekly_feed_records(path, "Weekly Estimates")


def test_category_without_weekly_data_is_an_error(tmp_path):
    entries = [e for e in ENTRIES if not str(e.get("series_id", "")).endswith(".W")]
    path = _archive(tmp_path / "PET.zip", entries)
    with pytest.raises(EIAFeedError, match="no weekly data"):
        bulk.weekly_feed_records(path, "Weekly Supply Estimates")


@pytest.mark.parametrize(
    "period,expected",
    [("2026", "2026"), ("202611", "2026-11"), ("20261211", "2026-12-11")],
)
def test_iso_period(period, expected):
    assert bulk.iso_period(period) == expected


@pytest.mark.parametrize("period", ["", "2026Q4", "202612110"])
def test_unknown_period_form_is_refused(period):
    with pytest.raises(EIAFeedError):
        bulk.iso_period(period)


class _Response:
    def __init__(self, content=b"", error=None):
        self.content, self.error = content, error

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        if self.error:
            raise self.error

    def iter_content(self, size):
        yield self.content


@pytest.mark.parametrize(
    "response",
    [_Response(b"<html>moved</html>"), _Response(error=requests.HTTPError("503"))],
)
def test_bad_download_is_refused(monkeypatch, tmp_path, response):
    monkeypatch.setattr(bulk.requests, "get", lambda *a, **k: response)
    with pytest.raises(EIAFeedError):
        bulk.download_bulk("PET", tmp_path)


def test_ingestion_is_incremental_with_the_bulk_client(monkeypatch, tmp_path):
    feeds = {feed: ("PET", "Weekly Supply Estimates") for feed in bulk.BULK_FEEDS}
    monkeypatch.setattr(bulk, "BULK_FEEDS", feeds)
    monkeypatch.setattr(
        bulk, "download_bulk", lambda name, folder, timeout: _archive(folder / "x.zip")
    )
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    sync = EIAIngestionSync(output_dir=tmp_path, client=bulk.EIABulkClient())
    assert [r["records_written"] for r in sync.run_all()] == [4, 4]
    assert [r["records_written"] for r in sync.run_all()] == [0, 0]
    lines = (tmp_path / "eia_petroleum_weekly.jsonl").read_text().splitlines()
    assert json.loads(lines[-1])["_feed"] == "petroleum_weekly"
