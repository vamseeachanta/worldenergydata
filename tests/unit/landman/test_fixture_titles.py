"""The fixture provider searches a packaged synthetic deed offline (#924)."""

import json
import math
import socket
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from worldenergydata.landman.exceptions import ProviderError
from worldenergydata.landman.landman import Landman
from worldenergydata.landman.models import RecordType
from worldenergydata.landman.providers.fixture import FixtureProvider

_ROW = {
    "record_id": "X",
    "state": "TX",
    "county": "MIDLAND",
    "legal_description": "Section 1, Block 2",
    "owner_name": "SAMPLE OWNER",
}
_TITLE = {
    "document_id": "D",
    "record_type": "deed",
    "state": "TX",
    "county": "MIDLAND",
    "legal_description": "Section 1, Block 2",
    "grantor": "SAMPLE SELLER",
    "grantee": "SAMPLE OWNER",
}
_BASE = {"state": "TX", "county": "MIDLAND"}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def _provider(tmp_path, **title):
    path = tmp_path / "example.json"
    example = {"mode": "fixture-only", "records": [_ROW], "titles": [_TITLE | title]}
    path.write_text(json.dumps(example))
    return FixtureProvider(path)


def test_title_search_returns_the_synthetic_deed():
    titles = Landman().get_title_records(
        "TX", "Midland County", grantee="public sample minerals", provider="fixture"
    )
    assert [t.document_id for t in titles] == ["SYN-TX-MIDLAND-D001"]
    deed = titles[0]
    assert deed.record_type is RecordType.MINERAL_DEED
    assert deed.grantor == "PUBLIC SAMPLE GRANTOR"
    assert (deed.execution_date, deed.recorded_date) == (
        date(2024, 1, 15),
        date(2024, 2, 1),
    )
    assert deed.consideration is None
    assert deed.minerals_included is True
    assert deed.provider == "fixture"


def test_grantor_legal_description_and_document_number_narrow_the_search():
    provider = FixtureProvider()
    assert len(provider.search_title(_BASE | {"grantor": "sample grantor"})) == 1
    assert provider.search_title(_BASE | {"grantor": "OTHER"}) == []
    legal = {"legal_description": "section 12,  block 42, t-1-s"}
    assert len(provider.search_title(_BASE | legal)) == 1
    for number in ("SYN-2024-001", " syn-tx-midland-d001 "):
        assert len(provider.search_title(_BASE | {"document_number": number})) == 1
    assert provider.search_title(_BASE | {"document_number": "SYN-2024"}) == []
    assert provider.search_title({"state": "TX", "county": "REEVES"}) == []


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
        "  ",
    ],
)
@pytest.mark.parametrize(
    "key",
    [
        "state",
        "county",
        "owner_name",
        "grantor",
        "grantee",
        "legal_description",
        "document_number",
    ],
)
def test_title_criteria_other_than_usable_text_are_refused(key, bad):
    with pytest.raises(ValueError, match=key):
        FixtureProvider().search_title(_BASE | {key: bad})


def test_router_all_now_includes_title():
    cfg = Landman().router({"provider": "fixture", "search": _BASE})
    assert cfg["landman"]["data_collected"] == ["ownership", "leases", "title"]
    assert cfg["landman"]["record_count"] == 3


def test_owner_name_matches_the_grantor_or_the_grantee():
    provider = FixtureProvider()
    for owner in ("sample grantor", "public sample minerals"):
        assert len(provider.search_title(_BASE | {"owner_name": owner})) == 1
    assert provider.search_title(_BASE | {"owner_name": "NOBODY"}) == []


@pytest.mark.parametrize("data_types", [["all"], ["title"]])
def test_router_counts_no_deed_for_an_owner_who_is_no_party(data_types):
    search = _BASE | {"owner_name": "NOBODY"}
    cfg = Landman().router(
        {"provider": "fixture", "search": search, "data_types": data_types}
    )
    assert cfg["landman"]["status"] == "completed"
    assert cfg["landman"]["record_count"] == 0


def test_a_file_without_titles_refuses_title_search(tmp_path):
    path = tmp_path / "example.json"
    path.write_text(json.dumps({"mode": "fixture-only", "records": [_ROW]}))
    with pytest.raises(ProviderError) as caught:
        FixtureProvider(path).search_title(_BASE)
    assert caught.value.details["supported"] == ["ownership"]


def test_titles_without_leases_offer_ownership_and_title(tmp_path):
    provider = _provider(tmp_path)
    assert provider.operations == ("ownership", "title")
    assert [t.document_id for t in provider.search_title(_BASE)] == ["D"]


@pytest.mark.parametrize("key", ["execution_date", "recorded_date"])
def test_a_null_title_date_means_no_date(tmp_path, key):
    deed = _provider(tmp_path, **{key: None}).search_title(_BASE)[0]
    assert getattr(deed, key) is None


@pytest.mark.parametrize(
    "field",
    [
        {"record_type": "warranty"},
        {"record_type": None},
        {"grantee": ""},
        {"grantor": "   "},
        {"county": None},
        {"document_id": 7},
        {"execution_date": "2024-02-30"},
        {"execution_date": "01/15/2024"},  # ISO dates only
        {"execution_date": "20240115"},  # basic ISO, not YYYY-MM-DD
        {"execution_date": False},  # falsy values are not "no date"
        {"recorded_date": ""},
        {"recorded_date": 0},
        {"recorded_date": []},
        {"recorded_date": "1799-12-31"},  # before the 1800 floor
        {"execution_date": "2024-02-02", "recorded_date": "2024-02-01"},
        {"minerals_included": 1},
        {"minerals_included": "true"},
        {"minerals_included": None},
        {"book": 12},
        {"notes": True},
        {"consideration": 1000.0},  # no currency basis, so not packaged
        {"price": 1.0},
    ],
)
def test_a_bad_fixture_title_is_refused(tmp_path, field):
    with pytest.raises(ValueError):
        _provider(tmp_path, **field)


def test_dates_on_their_limits_are_accepted(tmp_path):
    same_day = {"execution_date": "2024-02-01", "recorded_date": "2024-02-01"}
    assert _provider(tmp_path, **same_day).search_title(_BASE)
    assert _provider(tmp_path, recorded_date="1800-01-01").search_title(_BASE)


def test_titles_that_are_not_a_list_are_refused(tmp_path):
    path = tmp_path / "example.json"
    path.write_text(
        json.dumps({"mode": "fixture-only", "records": [_ROW], "titles": {}})
    )
    with pytest.raises(ValueError, match="titles"):
        FixtureProvider(path)
