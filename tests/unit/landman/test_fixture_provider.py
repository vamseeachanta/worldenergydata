"""The fixture provider searches the packaged synthetic records offline (#924)."""

import json
import math
import socket
from datetime import date, datetime, timedelta

import numpy as np
import pytest
from typer.testing import CliRunner

from worldenergydata.cli.commands.landman import app
from worldenergydata.landman.exceptions import LandmanError, ProviderError
from worldenergydata.landman.landman import Landman
from worldenergydata.landman.providers.fixture import FixtureProvider


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def test_owner_search_returns_the_matching_synthetic_record():
    result = Landman().search_ownership(
        "TX", "MIDLAND", owner_name="public sample", provider="fixture"
    )
    assert [r.record_id for r in result.ownership_records] == ["SYN-TX-MIDLAND-001"]
    record = result.ownership_records[0]
    assert record.net_mineral_acres == 80.0
    assert record.effective_date == date(2024, 1, 15)
    assert record.provider == "fixture"
    assert result.errors == []


def test_county_suffix_and_legal_description_match():
    records = FixtureProvider().search_ownership(
        {
            "state": "tx",
            "county": "Reeves",
            "legal_description": "section 8,  Block 13, t-2-s",
        }
    )
    assert [r.record_id for r in records] == ["SYN-TX-REEVES-001"]


def test_no_match_is_an_empty_list():
    assert FixtureProvider().search_ownership({"state": "NM", "county": "LEA"}) == []


@pytest.mark.parametrize(
    "bad",
    [
        True,
        np.bool_(True),
        math.nan,
        np.int32(5),
        complex(1, 2),
        timedelta(days=1),
        datetime(2024, 1, 1),
        np.ma.masked,
        "",
        "1",
    ],
)
@pytest.mark.parametrize("key", ["state", "county", "owner_name", "legal_description"])
def test_criteria_other_than_usable_text_are_refused(key, bad):
    criteria = {"state": "TX", "county": "MIDLAND", key: bad}
    with pytest.raises(ValueError, match=key):
        FixtureProvider().search_ownership(criteria)


@pytest.mark.parametrize("key", ["state", "county"])
def test_missing_state_or_county_is_refused(key):
    criteria = {"state": "TX", "county": "MIDLAND", key: None}
    with pytest.raises(ValueError, match=key):
        FixtureProvider().search_ownership(criteria)


@pytest.mark.parametrize(
    "call",
    [
        lambda m: m.get_title_records("TX", "MIDLAND", provider="fixture"),
        lambda m: FixtureProvider().search_deeds({}),
    ],
)
def test_unsupported_operations_raise_a_capability_error(call):
    with pytest.raises(ProviderError) as caught:
        call(Landman())
    assert caught.value.error_code == "PROVIDER_OPERATION_UNSUPPORTED"
    assert caught.value.details["supported"] == ["ownership", "leases"]


@pytest.mark.parametrize(
    "data_types",
    [["ownership", "title"], ["title"], ["all", "title"], ("title", "all")],
)
def test_router_refuses_an_unsupported_type_before_searching(monkeypatch, data_types):
    searched = []
    monkeypatch.setattr(
        FixtureProvider, "search_ownership", lambda self, c: searched.append(c) or []
    )
    with pytest.raises(ProviderError) as caught:
        Landman().router(
            {
                "provider": "fixture",
                "data_types": data_types,
                "search": {"state": "TX", "county": "MIDLAND"},
            }
        )
    assert caught.value.error_code == "PROVIDER_OPERATION_UNSUPPORTED"
    assert caught.value.details["operation"] == "title"
    assert searched == []


@pytest.mark.parametrize(
    "data_types",
    [
        None,
        "all",
        "ownership",
        {"ownership": 1},
        [math.nan],
        [np.nan],
        [None],
        [True],
        [np.bool_(True)],
        [np.int64(0)],
        [np.timedelta64(1, "D")],
        [np.ma.masked],
        [timedelta(days=1)],
        [datetime(2024, 1, 15)],
        [date(2024, 1, 15)],
        [1 + 2j],
        [b"ownership"],
        ["OWNERSHIP"],
        [" ownership"],
        ["all", ""],
        [["ownership"]],
        [np.array(["ownership"])],
    ],
)
def test_router_refuses_data_types_outside_its_domain(data_types):
    with pytest.raises(LandmanError) as caught:
        Landman().router(
            {
                "provider": "fixture",
                "data_types": data_types,
                "search": {"state": "TX", "county": "MIDLAND"},
            }
        )
    assert caught.value.error_code == "LANDMAN_INVALID_DATA_TYPES"


def test_router_all_means_the_supported_types():
    cfg = Landman().router(
        {"provider": "fixture", "search": {"state": "TX", "county": "MIDLAND"}}
    )
    assert cfg["landman"]["status"] == "completed"
    assert cfg["landman"]["record_count"] == 2  # one ownership, one lease


@pytest.mark.parametrize(
    "example",
    [
        {"mode": "live", "records": [{}]},
        {"mode": "fixture-only", "records": []},
        {
            "mode": "fixture-only",
            "records": [
                {
                    "record_id": "X",
                    "state": "TX",
                    "county": "MIDLAND",
                    "legal_description": "Section 1, Block 2",
                    "owner_name": "SAMPLE OWNER",
                    "net_mineral_acres": "NaN",
                }
            ],
        },
    ],
)
def test_a_bad_fixture_file_is_refused(tmp_path, example):
    path = tmp_path / "example.json"
    path.write_text(json.dumps(example))
    with pytest.raises(ValueError):
        FixtureProvider(path)


def test_auto_never_picks_the_synthetic_records():
    status = Landman().get_provider_status()
    assert status["fixture"] == "fixture_only"
    assert status["auto"] == "not_implemented"
    with pytest.raises(ProviderError):
        Landman().search_ownership("TX", "MIDLAND")


def test_cli_search_with_the_fixture_provider_succeeds_offline():
    result = CliRunner().invoke(
        app,
        ["search", "-s", "TX", "-c", "MIDLAND", "-p", "fixture", "--format", "json"],
    )
    assert result.exit_code == 0, result.output
    assert "SYN-TX-MIDLAND-001" in result.output
    assert "Total records found: 1" in result.output


def test_cli_providers_table_labels_the_fixture():
    result = CliRunner().invoke(app, ["providers"])
    assert result.exit_code == 0, result.output
    assert "Synthetic fixture only" in result.output


@pytest.mark.parametrize("kind", ["leases", "title", "deeds"])
@pytest.mark.parametrize("fmt", ["table", "json"])
def test_cli_search_refuses_record_types_other_than_ownership(kind, fmt):
    result = CliRunner().invoke(
        app,
        ["search", "-s", "TX", "-c", "MIDLAND", "-p", "fixture"]
        + ["--type", kind, "--format", fmt],
    )
    assert result.exit_code == 1
    assert "PROVIDER_OPERATION_UNSUPPORTED" in result.output
    assert "SYN-TX-MIDLAND-001" not in result.output
    assert "Total records found" not in result.output


@pytest.mark.parametrize("kind", ["ownership", "all"])
def test_cli_search_ownership_and_all_still_return_the_record(kind):
    result = CliRunner().invoke(
        app,
        ["search", "-s", "TX", "-c", "MIDLAND", "-p", "fixture", "--type", kind]
        + ["--format", "json"],
    )
    assert result.exit_code == 0, result.output
    assert "SYN-TX-MIDLAND-001" in result.output


@pytest.mark.parametrize("kind", ["LEASES", "lease", "", "nan"])
def test_cli_search_refuses_malformed_record_types(kind):
    result = CliRunner().invoke(
        app, ["search", "-s", "TX", "-c", "MIDLAND", "-p", "fixture", "--type", kind]
    )
    assert result.exit_code != 0
    assert "SYN-TX-MIDLAND-001" not in result.output
