"""Tests for SODIR refresh adapter — wired to SodirAPIClient with Parquet output."""

from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from worldenergydata.scheduler.jobs.sodir_refresh import (
    SODIR_DATASETS,
    SodirRefreshJob,
)
from worldenergydata.sodir.errors import SodirAPIError

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

FAKE_BLOCKS = [
    {"npdidBlock": "1", "blockName": "Block A", "blockArea": "North Sea"},
    {"npdidBlock": "2", "blockName": "Block B", "blockArea": "Norwegian Sea"},
]

FAKE_WELLBORES = [
    {"npdidWellbore": "100", "wellboreName": "Well-1", "wellboreType": "EXPLORATION"},
    {"npdidWellbore": "101", "wellboreName": "Well-2", "wellboreType": "DEVELOPMENT"},
    {"npdidWellbore": "102", "wellboreName": "Well-3", "wellboreType": "EXPLORATION"},
]

FAKE_FIELDS = [
    {"npdidField": "500", "fieldName": "Troll", "fieldOperator": "Equinor"},
]


def _mock_client_get(endpoint, params=None):
    """Return fake data based on FeatureServer layer or legacy table_id parameter."""
    table = params.get("table") if params else None
    if table is None:
        table = endpoint.rstrip("/").split("/")[-2]
    data_map = {
        "1001": FAKE_BLOCKS,
        "5000": FAKE_WELLBORES,
        "7100": FAKE_FIELDS,
    }
    return {"data": data_map.get(table, [])}


@pytest.fixture
def job():
    return SodirRefreshJob()


@pytest.fixture
def config(tmp_path):
    return {
        "base_url": "https://factmaps.sodir.no",
        "output_dir": str(tmp_path),
    }


# ---------------------------------------------------------------------------
# Test 1: Creates SodirAPIClient with factmaps URL and fetches key endpoints
# ---------------------------------------------------------------------------


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_creates_client_and_fetches_endpoints(mock_cls, job, config):
    """SodirRefreshJob.run() creates SodirAPIClient with factmaps base URL
    and fetches data from blocks, wellbores, and fields endpoints."""
    mock_instance = MagicMock()
    mock_instance.get.side_effect = _mock_client_get
    mock_cls.return_value = mock_instance

    result = job.run(config)

    mock_cls.assert_called_once_with(base_url="https://factmaps.sodir.no")
    assert result.status == "success"
    # Should have called get() once per dataset
    assert mock_instance.get.call_count == len(SODIR_DATASETS)


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_fetches_current_sodir_featureserver_contract(mock_cls, job, config):
    """SodirRefreshJob.run() uses current FeatureServer query endpoints."""
    mock_instance = MagicMock()
    mock_instance.get.side_effect = _mock_client_get
    mock_cls.return_value = mock_instance

    job.run(config)

    mock_instance.get.assert_any_call(
        "/api/rest/services/DataService/Data/FeatureServer/1001/query",
        params={
            "where": "1=1",
            "outFields": "*",
            "returnGeometry": "false",
            "orderByFields": "OBJECTID ASC",
            "resultOffset": 0,
            "resultRecordCount": 1000,
            "f": "json",
        },
    )


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_parses_current_sodir_featureserver_attributes(mock_cls, job, config, tmp_path):
    """SodirRefreshJob.run() writes FeatureServer attributes as rows."""

    def _featureserver_response(endpoint, params=None):
        return {
            "features": [
                {"attributes": {"blcName": "1/2", "blcNpdidBlock": 3382}},
                {"attributes": {"blcName": "1/3", "blcNpdidBlock": 3383}},
            ]
        }

    mock_instance = MagicMock()
    mock_instance.get.side_effect = _featureserver_response
    mock_cls.return_value = mock_instance

    result = job.run(config)

    assert result.status == "success"
    assert result.records_updated == len(SODIR_DATASETS) * 2
    df = pd.read_parquet(tmp_path / "sodir_blocks.parquet")
    assert df.to_dict("records") == [
        {"blcName": "1/2", "blcNpdidBlock": 3382},
        {"blcName": "1/3", "blcNpdidBlock": 3383},
    ]


# ---------------------------------------------------------------------------
# Test 2: Converts fetched data to DataFrames and writes Parquet files
# ---------------------------------------------------------------------------


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_writes_parquet_files(mock_cls, job, config, tmp_path):
    """SodirRefreshJob.run() converts data to DataFrame and writes Parquet."""
    mock_instance = MagicMock()
    mock_instance.get.side_effect = _mock_client_get
    mock_cls.return_value = mock_instance

    result = job.run(config)

    for dataset_key, filename in SODIR_DATASETS.items():
        parquet_path = tmp_path / filename
        assert parquet_path.exists(), f"Missing {filename}"
        df = pd.read_parquet(parquet_path)
        assert len(df) > 0, f"Empty DataFrame for {dataset_key}"


# ---------------------------------------------------------------------------
# Test 3: Partial failure — one endpoint fails, others continue
# ---------------------------------------------------------------------------


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_partial_failure_continues(mock_cls, job, config, tmp_path):
    """One failed endpoint keeps the others but the run is not a success."""

    def _partial_fail(endpoint, params=None):
        table = params.get("table") if params else None
        if table is None:
            table = endpoint.rstrip("/").split("/")[-2]
        if table == "5000":
            raise SodirAPIError("Connection timeout for wellbores")
        return _mock_client_get(endpoint, params)

    mock_instance = MagicMock()
    mock_instance.get.side_effect = _partial_fail
    mock_cls.return_value = mock_instance

    result = job.run(config)

    assert result.status == "failure"
    assert "wellbores" in result.error_msg
    assert result.records_updated == len(FAKE_BLOCKS) + len(FAKE_FIELDS)
    # No freshness signal for an incomplete set
    assert not (tmp_path / "_metadata.json").exists()
    # Blocks and fields written
    assert (tmp_path / "sodir_blocks.parquet").exists()
    assert (tmp_path / "sodir_fields.parquet").exists()
    # Wellbores NOT written
    assert not (tmp_path / "sodir_wellbores.parquet").exists()


# ---------------------------------------------------------------------------
# Test 4: All endpoints failing returns status="failure"
# ---------------------------------------------------------------------------


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_all_endpoints_fail_returns_failure(mock_cls, job, config):
    """On all endpoints failing, returns status='failure'."""
    mock_instance = MagicMock()
    mock_instance.get.side_effect = SodirAPIError("Server unreachable")
    mock_cls.return_value = mock_instance

    result = job.run(config)

    assert result.status == "failure"
    assert result.records_updated == 0
    assert result.error_msg is not None


# ---------------------------------------------------------------------------
# Test 5: records_updated equals total rows across successful endpoints
# ---------------------------------------------------------------------------


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_records_updated_counts_all_rows(mock_cls, job, config):
    """records_updated equals total rows across all successfully fetched endpoints."""
    mock_instance = MagicMock()
    mock_instance.get.side_effect = _mock_client_get
    mock_cls.return_value = mock_instance

    result = job.run(config)

    expected_total = len(FAKE_BLOCKS) + len(FAKE_WELLBORES) + len(FAKE_FIELDS)
    assert result.records_updated == expected_total


# ---------------------------------------------------------------------------
# Test 6: whole tables are read, page by page
# ---------------------------------------------------------------------------


def _paged_get(total, calls=None):
    """Serve ``total`` rows per layer the way ArcGIS pages them."""

    def _get(endpoint, params=None):
        if calls is not None:
            calls.append(dict(params))
        start = params["resultOffset"]
        stop = min(start + params["resultRecordCount"], total)
        return {
            "features": [{"attributes": {"OBJECTID": i}} for i in range(start, stop)],
            "exceededTransferLimit": stop < total,
        }

    return _get


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_reads_every_page(mock_cls, job, config, tmp_path):
    """A layer larger than one reply is stored whole, each row once."""
    mock_cls.return_value.get.side_effect = _paged_get(2345)

    result = job.run(config)

    assert result.status == "success"
    df = pd.read_parquet(tmp_path / "sodir_wellbores.parquet")
    assert df["OBJECTID"].tolist() == list(range(2345))
    assert result.records_updated == 2345 * len(SODIR_DATASETS)


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_explicit_limit_stops_early(mock_cls, job, config, tmp_path):
    calls = []
    mock_cls.return_value.get.side_effect = _paged_get(2345, calls)

    result = job.run({**config, "max_records": 1200})

    assert result.status == "success"
    assert len(pd.read_parquet(tmp_path / "sodir_blocks.parquet")) == 1200
    assert [c["resultRecordCount"] for c in calls[:2]] == [1000, 200]


@pytest.mark.parametrize(
    "reply",
    [
        {"error": {"code": 400, "message": "Invalid query"}},
        {"features": [], "exceededTransferLimit": True},
        {"features": []},
    ],
)
@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_error_or_empty_reply_is_a_failure(mock_cls, job, config, tmp_path, reply):
    """A failed query inside HTTP 200 must not pass as a refresh."""
    mock_cls.return_value.get.return_value = reply

    result = job.run(config)

    assert result.status == "failure"
    assert not list(tmp_path.glob("*.parquet"))


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_endless_paging_is_a_failure(mock_cls, job, config, monkeypatch):
    monkeypatch.setattr("worldenergydata.scheduler.jobs.sodir_refresh._MAX_PAGES", 3)
    mock_cls.return_value.get.side_effect = _paged_get(10**9)

    assert job.run(config).status == "failure"


@patch("worldenergydata.scheduler.jobs.sodir_refresh.SodirAPIClient")
def test_nonpositive_limit_is_rejected(mock_cls, job, config):
    result = job.run({**config, "max_records": 0})

    assert result.status == "failure"
    assert result.retryable is False
    mock_cls.return_value.get.assert_not_called()
