"""Tests for production Colorado ECMC FacilityDetail/Form 5A ingest (#751)."""

from datetime import datetime, time, timedelta
from types import SimpleNamespace
from urllib.error import HTTPError

import numpy as np
import pandas as pd
import pytest

from worldenergydata.modules.state_regulators.colorado_ecmc import (
    facility_detail_ingest,
)
from worldenergydata.modules.state_regulators.colorado_ecmc.facility_detail_ingest import (
    build_facility_detail_source_list,
)
from worldenergydata.modules.state_regulators.fetch import client


def test_build_source_list_derives_facility_detail_keys_from_raw_wells():
    wells = pd.DataFrame(
        [
            {
                "API": "12332498",
                "API_County": "123",
                "API_Seq": "32498",
                "API_Label": "05-123-32498",
                "Facil_Id": 420193,
                "Field_Name": "WATTENBERG",
                "Max_MD": 14829,
                "Max_TVD": 7041,
                "Latitude": 40.1,
                "Longitude": -104.8,
            }
        ]
    )

    source_list, quality = build_facility_detail_source_list(
        wells, {"allow_full_source_list": True, "max_requests": 1}
    )

    row = source_list.iloc[0]
    assert row["api_fragment"] == "12332498"
    assert row["api10"] == "0512332498"
    assert pd.isna(row["api12"])
    assert row["facility_id"] == "420193"
    assert row["field"] == "WATTENBERG"
    assert row["max_md_ft"] == 14829
    assert row["max_tvd_ft"] == 7041
    assert quality["source_rows"] == 1
    assert quality["request_rows"] == 1


@pytest.fixture
def two_wells():
    wells = pd.DataFrame(
        [
            {
                "API": "12332498",
                "API_County": "123",
                "API_Seq": "32498",
                "API_Label": "05-123-32498",
                "Facil_Id": 420193,
                "Field_Name": "WATTENBERG",
                "Max_MD": 14829,
                "Max_TVD": 7041,
            },
            {
                "API": "12324638",
                "API_County": "123",
                "API_Seq": "24638",
                "API_Label": "05-123-24638",
                "Facil_Id": 288652,
                "Field_Name": "WATTENBERG",
                "Max_MD": 10201,
                "Max_TVD": 7300,
            },
        ]
    )

    return wells


def test_build_source_list_fails_closed_without_full_list_approval(two_wells):
    wells = two_wells
    capped, quality = build_facility_detail_source_list(wells, {"max_requests": 1})
    assert list(capped["api_fragment"]) == ["12332498"]
    assert quality["request_rows"] == 1
    assert quality["allow_full_source_list"] is False

    with pytest.raises(ValueError, match="allow_full_source_list"):
        build_facility_detail_source_list(wells, {"max_requests": 2})


def test_fetch_facility_detail_pages_uses_user_agent_and_writes_status(
    tmp_path, monkeypatch
):
    source_list = pd.DataFrame([{"api_fragment": "12332498", "facility_id": "420193"}])
    payload = b"<html>API# 05-123-32498 FacilityID: 420193 Initial Test Data</html>"
    seen = {}

    class FakeResponse:
        headers = {"ETag": "abc"}

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self, size=-1):
            return payload if size != 0 else b""

        def getcode(self):
            return 200

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["user_agent"] = request.headers["User-agent"]
        seen["timeout"] = timeout
        return FakeResponse()

    _stub_urlopen(monkeypatch, fake_urlopen)

    result = facility_detail_ingest.fetch_facility_detail_pages(
        source_list,
        {
            "storage": {"base_dir": str(tmp_path)},
            "facility_detail": {
                "base_url": "https://ecmc.state.co.us/cogisdb/Facility/FacilityDetail.aspx",
                "timeout_seconds": 30,
                "request_delay_seconds": 2,
                "terms_checks": _terms_checks(),
                "user_agent": "worldenergydata-test/1.0",
                "max_retries": 0,
            },
        },
    )

    raw_path = tmp_path / "raw" / "facility_detail" / "html" / "12332498.html"
    fetched_path = tmp_path / "raw" / "facility_detail" / "status" / "fetched.jsonl"
    assert seen == {
        "url": "https://ecmc.state.co.us/cogisdb/Facility/FacilityDetail.aspx?api=12332498",
        "user_agent": "worldenergydata-test/1.0",
        "timeout": 30,
    }
    assert raw_path.read_bytes() == payload
    assert fetched_path.read_text(encoding="utf-8").count("\n") == 1
    assert result["fetched"][0]["api_fragment"] == "12332498"
    assert result["fetched"][0]["status_code"] == 200
    assert result["fetched"][0]["raw_path"] == str(raw_path)


def test_fetch_facility_detail_pages_treats_403_as_terminal_failure(
    tmp_path, monkeypatch
):
    source_list = pd.DataFrame([{"api_fragment": "12332498", "facility_id": "420193"}])
    calls = {"count": 0}

    def fake_urlopen(request, timeout):
        calls["count"] += 1
        raise HTTPError(request.full_url, 403, "Forbidden", hdrs={}, fp=None)

    _stub_urlopen(monkeypatch, fake_urlopen)

    result = facility_detail_ingest.fetch_facility_detail_pages(
        source_list,
        {
            "storage": {"base_dir": str(tmp_path)},
            "facility_detail": {
                "base_url": "https://ecmc.state.co.us/cogisdb/Facility/FacilityDetail.aspx",
                "timeout_seconds": 30,
                "request_delay_seconds": 2,
                "terms_checks": _terms_checks(),
                "user_agent": "worldenergydata-test/1.0",
                "max_retries": 3,
            },
        },
    )

    failed_path = tmp_path / "raw" / "facility_detail" / "status" / "failed.jsonl"
    assert calls["count"] == 1
    assert result["failed"][0]["status_code"] == 403
    assert result["failed"][0]["error_class"] == "HTTPError"
    assert result["failed"][0]["retryable"] is False
    assert failed_path.read_text(encoding="utf-8").count("\n") == 1


def test_fetch_facility_detail_pages_excludes_identity_mismatch(tmp_path, monkeypatch):
    source_list = pd.DataFrame([{"api_fragment": "12332498", "facility_id": "420193"}])
    payload = b"<html>API# 05-123-00001 FacilityID: 999999 Initial Test Data</html>"

    class FakeResponse:
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self, size=-1):
            return payload

        def getcode(self):
            return 200

    _stub_urlopen(monkeypatch, lambda request, timeout: FakeResponse())

    result = facility_detail_ingest.fetch_facility_detail_pages(
        source_list,
        {
            "storage": {"base_dir": str(tmp_path)},
            "facility_detail": {
                "base_url": "https://ecmc.state.co.us/cogisdb/Facility/FacilityDetail.aspx",
                "timeout_seconds": 30,
                "request_delay_seconds": 2,
                "terms_checks": _terms_checks(),
                "user_agent": "worldenergydata-test/1.0",
                "max_retries": 0,
                "stop_on_identity_mismatch": True,
            },
        },
    )

    assert result["fetched"] == []
    assert result["failed"][0]["status"] == "identity_mismatch"
    assert result["failed"][0]["retryable"] is False


def test_build_form5a_pressure_candidates_converts_initial_test_pressures():
    classified = pd.DataFrame(
        [
            {
                "api10": "0512332498",
                "facility_id": "420193",
                "field": "WATTENBERG",
                "test_date": pd.Timestamp("2017-05-19"),
                "test_type": "CASING_PRESS",
                "measure_value": 1700,
                "source_section": "initial_test_data",
                "pressure_role": "candidate_pressure_observation",
                "interval_bottom_ft": 14700,
                "vertical_td_ft": 7041,
                "max_tvd_ft": 7041,
                "max_md_ft": 14829,
                "source_url": "https://ecmc.example/facility?api=12332498",
                "raw_path": "/mnt/ace/raw/12332498.html",
                "sha256": "abc123",
            },
            {
                "api10": "0512332498",
                "facility_id": "420193",
                "field": "WATTENBERG",
                "test_date": pd.Timestamp("2017-05-19"),
                "test_type": "TUBING_PRESS",
                "measure_value": 1300,
                "source_section": "initial_test_data",
                "pressure_role": "candidate_pressure_observation",
                "interval_bottom_ft": 14700,
                "vertical_td_ft": 7041,
                "max_tvd_ft": 7041,
                "max_md_ft": 14829,
                "source_url": "https://ecmc.example/facility?api=12332498",
                "raw_path": "/mnt/ace/raw/12332498.html",
                "sha256": "abc123",
            },
        ]
    )

    candidates, quality = facility_detail_ingest.build_form5a_pressure_candidates(
        classified, {"pressure_observations": {"atmospheric_psi": 14.7}}
    )
    by_type = candidates.set_index("test_type")

    casing = by_type.loc["CASING_PRESS"]
    tubing = by_type.loc["TUBING_PRESS"]
    assert casing["well_key"] == "CO_ECMC_FACILITY:420193"
    assert casing["state"] == "CO"
    assert casing["pressure_kind"] == "initial_test_casing_pressure_unverified"
    assert casing["pressure_psig"] == 1700
    assert casing["pressure_psia"] == pytest.approx(1714.7)
    assert casing["reference_depth_ft"] == 14700
    assert casing["reference_depth_source"] == "interval_bottom_ft"
    assert casing["era"] == "completion_initial_test"
    assert casing["source_name"] == "colorado_ecmc_form5a_facility_detail"
    assert casing["screen_promotable"] is False
    assert tubing["pressure_kind"] == "flowing_tubing_initial_test"
    assert tubing["screen_promotable"] is False
    assert quality["candidate_pressure_rows"] == 2
    assert quality["screen_promotable_rows"] == 0


def test_build_form5a_pressure_candidates_excludes_missing_field_or_depth():
    classified = pd.DataFrame(
        [
            {
                "api10": "0512332498",
                "facility_id": "420193",
                "field": None,
                "test_date": pd.Timestamp("2017-05-19"),
                "test_type": "CASING_PRESS",
                "measure_value": 1700,
                "source_section": "initial_test_data",
                "pressure_role": "candidate_pressure_observation",
                "interval_bottom_ft": 14700,
            },
            {
                "api10": "0512332499",
                "facility_id": "420194",
                "field": "WATTENBERG",
                "test_date": pd.Timestamp("2017-05-20"),
                "test_type": "TUBING_PRESS",
                "measure_value": 1300,
                "source_section": "initial_test_data",
                "pressure_role": "candidate_pressure_observation",
                "interval_bottom_ft": 0,
                "vertical_td_ft": None,
                "max_tvd_ft": None,
                "max_md_ft": None,
            },
        ]
    )

    candidates, quality = facility_detail_ingest.build_form5a_pressure_candidates(
        classified, {"pressure_observations": {"atmospheric_psi": 14.7}}
    )

    assert candidates.empty
    assert quality["candidate_pressure_rows"] == 2
    assert quality["excluded_missing_field"] == 1
    assert quality["excluded_missing_depth"] == 1
    assert quality["usable_candidate_rows"] == 0


def test_evaluate_screen_promotion_keeps_form5a_candidate_only():
    candidates = pd.DataFrame(
        [
            {
                "well_key": "CO_ECMC_FACILITY:420193",
                "pressure_kind": "flowing_tubing_initial_test",
                "screen_promotable": False,
            }
        ]
    )

    promotion = facility_detail_ingest.evaluate_screen_promotion(
        candidates, {"screen_promotable_rows": 0}, {}
    )

    assert promotion["status"] == "candidate_only"
    assert promotion["screen_promotable_rows"] == 0


def _stub_urlopen(monkeypatch, open_response):
    monkeypatch.setattr(
        client, "build_opener", lambda *args: SimpleNamespace(open=open_response)
    )


def _terms_checks():
    return [
        {
            "origin": "https://ecmc.state.co.us",
            "terms_url": "https://ecmc.state.co.us/terms",
            "checked_at": "2020-01-01T00:00:00+00:00",
            "bulk_allowed": True,
        }
    ]


def _pressure(**values):
    return {
        "source_section": "initial_test_data",
        "test_type": "CASING_PRESS",
        "pressure_role": "candidate_pressure_observation",
        "field": "TEST",
        "measure_value": 100,
        "vertical_td_ft": 7900,
        **values,
    }


def test_matched_api_fragments_keep_earliest_pressures_separate():
    rows = [
        _pressure(
            identity_status="matched", requested_api_fragment=fragment, test_date=date
        )
        for fragment in ("12339345", "12332498")
        for date in ("12:30:00", "2017-05-19")
    ]
    candidates, _ = facility_detail_ingest.build_form5a_pressure_candidates(
        pd.DataFrame(rows), {}
    )
    assert set(candidates.well_key) == {
        "CO_ECMC_API10:0512339345",
        "CO_ECMC_API10:0512332498",
    }
    assert candidates.is_earliest_observation.sum() == 2
    assert candidates.test_date.isna().sum() == 2
    assert candidates.is_earliest_observation.equals(candidates.test_date.notna())


@pytest.mark.parametrize("atmosphere", [-14.7, float("nan"), True, float("inf"), 0])
def test_invalid_atmosphere_refused(atmosphere):
    with pytest.raises(ValueError, match="atmospheric_psi"):
        facility_detail_ingest.build_form5a_pressure_candidates(
            pd.DataFrame([_pressure()]),
            {"pressure_observations": {"atmospheric_psi": atmosphere}},
        )


def test_invalid_scalar_types_cannot_supply_pressure_depth_or_atmosphere():
    invalid = [
        np.timedelta64(1, "ns"),
        np.datetime64(1, "ns"),
        np.complex128(10 + 5j),
        10 + 0j,
        True,
        np.bool_(True),
        np.ma.masked,
        None,
        float("nan"),
        timedelta(days=1),
        datetime(2024, 1, 1),
        "1_2",
    ]
    rows = pd.DataFrame([_pressure() for _ in invalid])
    rows["measure_value"] = pd.Series(invalid, dtype=object)
    excluded, quality = facility_detail_ingest.build_form5a_pressure_candidates(
        rows, {}
    )
    assert excluded.empty
    assert quality["excluded_missing_pressure"] == len(invalid)

    rows["interval_bottom_ft"] = rows["measure_value"]
    rows["measure_value"] = np.int32(100)
    config = {"pressure_observations": {"atmospheric_psi": "14.7"}}
    candidates, _ = facility_detail_ingest.build_form5a_pressure_candidates(
        rows, config
    )
    assert candidates.reference_depth_ft.tolist() == [7900] * len(invalid)
    assert candidates.pressure_psia.tolist() == [114.7] * len(invalid)
    for value in invalid:
        config["pressure_observations"]["atmospheric_psi"] = value
        with pytest.raises(ValueError, match="atmospheric_psi"):
            facility_detail_ingest.build_form5a_pressure_candidates(rows, config)


def test_invalid_pressure_excluded_and_depth_falls_back():
    rows = [
        _pressure(measure_value=True),
        _pressure(measure_value="inf"),
        _pressure(interval_bottom_ft=True),
    ]
    candidates, quality = facility_detail_ingest.build_form5a_pressure_candidates(
        pd.DataFrame(rows), {}
    )
    assert quality["excluded_missing_pressure"] == 2
    assert candidates.pressure_psia.tolist() == [114.7]
    assert candidates.reference_depth_ft.tolist() == [7900]


def test_only_complete_calendar_dates_can_rank_first():
    invalid = [
        "13/01/2024",
        "12:30:00",
        "2024-02",
        "May 19",
        "today",
        "2024-02-30",
        "2024-02-29 garbage",
        20240230,
        20240228.5,
        True,
        np.bool_(True),
        np.ma.masked,
        float("nan"),
        None,
        time(12, 30),
        timedelta(days=1),
        np.timedelta64(20240229, "ns"),
        datetime(2024, 2, 29),
        np.datetime64("2024-02-29"),
        20240229 + 0j,
    ]
    frame = pd.DataFrame([_pressure() for _ in invalid])
    frame["test_date"] = pd.Series(invalid, dtype=object)
    candidates, _ = facility_detail_ingest.build_form5a_pressure_candidates(frame, {})
    assert len(candidates) == len(invalid)
    assert candidates.test_date.isna().all()
    assert candidates.test_year.isna().all()
    assert not candidates.is_earliest_observation.any()

    frame["test_date"] = pd.NA
    missing, _ = facility_detail_ingest.build_form5a_pressure_candidates(frame, {})
    assert missing.test_date.isna().all()
    assert missing.test_year.isna().all()
    assert not missing.is_earliest_observation.any()


def test_integer_dates_rank_as_calendar_days():
    rows = [
        _pressure(test_date=20240228),
        _pressure(test_date="2020-02-01"),
        _pressure(test_date=np.int32(20240229)),
        _pressure(test_date=np.float32(20240302)),
    ]
    candidates, _ = facility_detail_ingest.build_form5a_pressure_candidates(
        pd.DataFrame(rows), {}
    )
    assert candidates.test_date.tolist() == [
        pd.Timestamp("2020-02-01"),
        pd.Timestamp("2024-02-28"),
        pd.Timestamp("2024-02-29"),
        pd.Timestamp("2024-03-02"),
    ]
    assert candidates.is_earliest_observation.tolist() == [True, False, False, False]


@pytest.mark.parametrize(
    "config",
    [
        {"max_requests": 2, "allow_full_source_list": "false"},
        {"max_requests": -1},
        {"max_requests": 1.5},
        {"max_requests": True},
    ],
)
def test_invalid_request_limits_refused(two_wells, config):
    with pytest.raises(ValueError, match="max_requests|allow_full_source_list"):
        build_facility_detail_source_list(two_wells, config)


def test_nullable_facility_ids_match_page(two_wells):
    two_wells["Facil_Id"] = [420193, None]
    requests, _ = build_facility_detail_source_list(two_wells, {"max_requests": 1})
    row = requests.iloc[0].to_dict()
    row.update(rendered_api_fragment="12332498", rendered_facility_id="420193")
    assert facility_detail_ingest._identity_status(row) == "matched"
