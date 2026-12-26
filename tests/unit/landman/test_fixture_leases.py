"""The fixture provider searches packaged synthetic leases offline (#924)."""

import json
import math
import socket
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from worldenergydata.landman.exceptions import ProviderError
from worldenergydata.landman.landman import Landman
from worldenergydata.landman.models import LeaseStatus
from worldenergydata.landman.providers.fixture import FixtureProvider

_ROW = {
    "record_id": "X",
    "state": "TX",
    "county": "MIDLAND",
    "legal_description": "Section 1, Block 2",
    "owner_name": "SAMPLE OWNER",
}
_LEASE = {
    "lease_id": "L",
    "state": "TX",
    "county": "MIDLAND",
    "legal_description": "Section 1, Block 2",
    "lessor": "SAMPLE OWNER",
    "lessee": "SAMPLE OPERATOR",
}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def _provider(tmp_path, **lease):
    path = tmp_path / "example.json"
    example = {"mode": "fixture-only", "records": [_ROW], "leases": [_LEASE | lease]}
    path.write_text(json.dumps(example))
    return FixtureProvider(path)


def test_lease_search_returns_the_synthetic_lease():
    leases = Landman().get_lease_records(
        "TX", "Midland County", owner_name="public sample", provider="fixture"
    )
    assert [r.lease_id for r in leases] == ["SYN-TX-MIDLAND-L001"]
    lease = leases[0]
    assert lease.royalty_rate == 0.1875  # 3/16
    assert lease.primary_term_years == 3
    assert lease.gross_acres == 160.0
    assert lease.effective_date == date(2024, 3, 1)
    assert lease.status is LeaseStatus.ACTIVE
    assert lease.provider == "fixture"


def test_lessee_and_legal_description_narrow_the_search():
    provider = FixtureProvider()
    base = {"state": "TX", "county": "MIDLAND"}
    assert len(provider.search_leases(base | {"lessee": "sample operating"})) == 1
    assert provider.search_leases(base | {"lessee": "OTHER"}) == []
    legal = {"legal_description": "section 12,  block 42, t-1-s"}
    assert len(provider.search_leases(base | legal)) == 1
    assert provider.search_leases({"state": "TX", "county": "REEVES"}) == []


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
@pytest.mark.parametrize(
    "key", ["state", "county", "owner_name", "lessee", "legal_description"]
)
def test_lease_criteria_other_than_usable_text_are_refused(key, bad):
    criteria = {"state": "TX", "county": "MIDLAND", key: bad}
    with pytest.raises(ValueError, match=key):
        FixtureProvider().search_leases(criteria)


def test_router_all_now_includes_leases():
    cfg = Landman().router(
        {"provider": "fixture", "search": {"state": "TX", "county": "MIDLAND"}}
    )
    assert cfg["landman"]["data_collected"] == ["ownership", "leases", "title"]
    assert cfg["landman"]["record_count"] == 3


def test_deed_search_still_refuses():
    with pytest.raises(ProviderError) as caught:
        FixtureProvider().search_deeds({"state": "TX", "county": "MIDLAND"})
    assert caught.value.details["supported"] == ["ownership", "leases", "title"]


def test_a_file_without_leases_offers_ownership_only(tmp_path):
    path = tmp_path / "example.json"
    path.write_text(json.dumps({"mode": "fixture-only", "records": [_ROW]}))
    provider = FixtureProvider(path)
    assert provider.operations == ("ownership",)
    with pytest.raises(ProviderError):
        provider.search_leases({"state": "TX", "county": "MIDLAND"})


def test_royalty_and_term_on_their_limits_are_accepted(tmp_path):
    lease = _provider(
        tmp_path, royalty_rate=0.5, primary_term_years=1, gross_acres=1000000
    ).search_leases({"state": "TX", "county": "MIDLAND"})[0]
    assert (lease.royalty_rate, lease.primary_term_years) == (0.5, 1)
    assert _provider(tmp_path, royalty_rate=0.0, primary_term_years=99)


@pytest.mark.parametrize(
    "field",
    [
        {"royalty_rate": 0.5000001},
        {"royalty_rate": 18.75},  # a percentage, not a decimal
        {"royalty_rate": -0.1},
        {"royalty_rate": True},
        {"royalty_rate": "0.1875"},
        {"royalty_rate": None},
        {"primary_term_years": 0},
        {"primary_term_years": 2.5},
        {"primary_term_years": False},
        {"gross_acres": 0},
        {"gross_acres": True},
        {"status": "leased"},
        {"effective_date": "2024-13-01"},
        {"effective_date": False},  # falsy values are not "no date"
        {"expiration_date": ""},
        {"expiration_date": False},
        {"recorded_date": 0},
        {"recorded_date": 0.0},
        {"effective_date": []},
        {"expiration_date": {}},
        {"lessee": ""},
        {"county": None},
        {"lease_id": 7},
        {"bonus_per_acre": 500.0},
    ],
)
def test_a_bad_fixture_lease_is_refused(tmp_path, field):
    with pytest.raises(ValueError):
        _provider(tmp_path, **field)


@pytest.mark.parametrize("key", ["effective_date", "expiration_date", "recorded_date"])
def test_a_null_lease_date_means_no_date(tmp_path, key):
    lease = _provider(tmp_path, **{key: None}).search_leases(
        {"state": "TX", "county": "MIDLAND"}
    )[0]
    assert getattr(lease, key) is None


def test_leases_that_are_not_a_list_are_refused(tmp_path):
    path = tmp_path / "example.json"
    path.write_text(
        json.dumps({"mode": "fixture-only", "records": [_ROW], "leases": {}})
    )
    with pytest.raises(ValueError, match="leases"):
        FixtureProvider(path)
