"""Router "all" honours every search key; wrappers refuse non-text input."""

import math
import socket
from datetime import date, timedelta

import numpy as np
import pytest

from worldenergydata.landman.landman import Landman, LandmanValidationError
from worldenergydata.landman.providers.fixture import FixtureProvider
from worldenergydata.landman.validators import LandmanDataValidator

_WHERE = {"state": "TX", "county": "MIDLAND"}
_NOT_TEXT = [
    math.nan,
    None,
    True,
    np.bool_(True),
    np.int32(7),
    np.ma.masked,
    timedelta(days=1),
    date(2020, 1, 1),
    1 + 2j,
]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def _route(search):
    return Landman().router({"provider": "fixture", "search": search})["landman"]


def test_all_with_a_lessee_searches_leases_only():
    out = _route(_WHERE | {"lessee": "NOBODY"})
    assert out["status"] == "completed"
    assert out["data_collected"] == ["leases"]
    assert out["record_count"] == 0


def test_all_with_a_matching_lessee_counts_the_lease_only():
    out = _route(_WHERE | {"lessee": "PUBLIC SAMPLE OPERATING"})
    assert (out["data_collected"], out["record_count"]) == (["leases"], 1)


def test_all_without_extra_keys_still_searches_both():
    out = _route(dict(_WHERE))
    assert (out["data_collected"], out["record_count"]) == (
        ["ownership", "leases"],
        2,
    )


def test_all_with_a_key_no_type_takes_is_refused():
    with pytest.raises(LandmanValidationError, match="grantor"):
        _route(_WHERE | {"grantor": "NOBODY"})


@pytest.mark.parametrize("kind", ["ownership", "leases"])
def test_a_named_type_refuses_a_key_it_does_not_take(kind):
    out = Landman().router(
        {"provider": "fixture", "data_types": [kind], "search": _WHERE | {"x": "Y"}}
    )["landman"]
    assert out["status"] == "error"
    assert "'x'" in out["results"][f"{kind}_error"]


def _route_types(data_types, search):
    cfg = {"provider": "fixture", "data_types": data_types, "search": search}
    return Landman().router(cfg)["landman"]


@pytest.mark.parametrize(
    "data_types",
    [["all", "ownership"], ["ownership", "all"], ["all", "ownership", "all"]],
)
def test_a_type_named_next_to_all_is_refused_not_dropped(data_types):
    out = _route_types(data_types, _WHERE | {"lessee": "NOBODY"})
    assert out["status"] == "partial"
    assert (out["data_collected"], out["record_count"]) == (["leases"], 0)
    assert "'lessee'" in out["results"]["ownership_error"]


def test_a_type_named_next_to_all_without_extra_keys_is_searched_once():
    out = _route_types(["all", "leases"], dict(_WHERE))
    assert out["status"] == "completed"
    assert (out["data_collected"], out["record_count"]) == (["ownership", "leases"], 2)


@pytest.mark.parametrize("key", ["lessee", "grantor", 1, None])
def test_all_ignores_a_key_whose_value_is_none(key):
    out = _route(_WHERE | {key: None})
    assert out["status"] == "completed"
    assert (out["data_collected"], out["record_count"]) == (["ownership", "leases"], 2)


def test_a_named_ownership_search_ignores_a_none_lessee():
    out = _route_types(["ownership"], _WHERE | {"lessee": None})
    assert (out["status"], out["record_count"]) == ("completed", 1)


def test_provider_ignores_a_none_key():
    assert len(FixtureProvider().search_ownership(_WHERE | {"lessee": None})) == 1
    assert len(FixtureProvider().search_leases(_WHERE | {"grantee": None})) == 1


@pytest.mark.parametrize("key", [1, None])
def test_all_refuses_a_non_text_key_as_validation(key):
    with pytest.raises(LandmanValidationError, match="No record type"):
        _route(_WHERE | {key: "X"})


def test_provider_ownership_refuses_a_lessee():
    with pytest.raises(ValueError, match="lessee"):
        FixtureProvider().search_ownership(_WHERE | {"lessee": "NOBODY"})


@pytest.mark.parametrize("bad", _NOT_TEXT, ids=repr)
@pytest.mark.parametrize(
    "check",
    [
        "validate_state_code",
        "validate_county_name",
        "validate_owner_name",
        "validate_legal_description",
        "validate_document_number",
    ],
)
def test_validators_refuse_non_text(check, bad):
    ok, error = getattr(LandmanDataValidator(), check)(bad)
    assert not ok and error


def test_validators_accept_numpy_text():
    assert LandmanDataValidator().validate_state_code(np.str_("TX"))[0]


@pytest.mark.parametrize("bad", _NOT_TEXT, ids=repr)
@pytest.mark.parametrize(
    "wrapper", ["search_ownership", "get_lease_records", "get_title_records"]
)
def test_wrappers_refuse_a_non_text_state(wrapper, bad):
    with pytest.raises(LandmanValidationError):
        getattr(Landman(), wrapper)(bad, "MIDLAND", provider="fixture")


@pytest.mark.parametrize("bad", [math.nan, np.int32(3), True, None])
@pytest.mark.parametrize(
    "wrapper", ["search_ownership", "get_lease_records", "get_title_records"]
)
def test_wrappers_refuse_a_non_text_county(wrapper, bad):
    with pytest.raises(LandmanValidationError):
        getattr(Landman(), wrapper)("TX", bad, provider="fixture")


@pytest.mark.parametrize(
    "key", ["grantor", "grantee", "legal_description", "document_number"]
)
@pytest.mark.parametrize("bad", ["", "  ", math.nan, np.int32(3), False])
def test_title_wrapper_refuses_an_empty_or_non_text_filter(key, bad):
    with pytest.raises(LandmanValidationError, match=key.replace("_", ".")):
        Landman().get_title_records("TX", "MIDLAND", provider="fixture", **{key: bad})


@pytest.mark.parametrize("key", ["owner_name", "lessee", "legal_description"])
def test_lease_wrapper_refuses_an_empty_filter(key):
    with pytest.raises(LandmanValidationError, match=key.replace("_", ".")):
        Landman().get_lease_records("TX", "MIDLAND", provider="fixture", **{key: ""})


def test_ownership_wrapper_refuses_an_empty_owner():
    with pytest.raises(LandmanValidationError, match="owner_name"):
        Landman().search_ownership("TX", "MIDLAND", owner_name="", provider="fixture")


def test_ownership_wrapper_still_finds_the_record():
    result = Landman().search_ownership(
        "TX", "MIDLAND", owner_name="public sample", provider="fixture"
    )
    assert len(result.ownership_records) == 1
