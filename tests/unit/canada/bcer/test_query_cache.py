"""One query must never be answered with the stored page of another."""

from unittest.mock import MagicMock

import pytest

from worldenergydata.canada.bcer.api_client import BCERClient


@pytest.fixture
def client():
    """A client whose server holds five rows and sends at most three a page."""
    active = BCERClient(max_records_per_request=4)
    active.cache.clear()

    def reply(method, url, params):
        start = int(params["resultOffset"])
        size = min(int(params["resultRecordCount"]), 3)
        response = MagicMock()
        response.json.return_value = {
            "features": [
                {"attributes": {"ID": n, "FIELDS": params["outFields"]}}
                for n in range(5)[start : start + size]
            ],
            "exceededTransferLimit": start + size < 5,
        }
        return response

    active._execute_with_retry = MagicMock(side_effect=reply)
    yield active
    active.cache.clear()
    active.close()


def _ids(rows):
    return [row["attributes"]["ID"] for row in rows]


def test_full_query_after_a_single_record_lookup_is_complete(client):
    assert _ids(client._query_feature_service("wells", max_records=1)) == [0]
    assert _ids(client._query_feature_service("wells")) == [0, 1, 2, 3, 4]


def test_stored_pages_give_the_same_rows_without_a_request(client):
    first = client._query_feature_service("wells")
    calls = client._execute_with_retry.call_count
    assert client._query_feature_service("wells") == first
    assert client._execute_with_retry.call_count == calls


def test_other_fields_are_requested_again(client):
    client._query_feature_service("wells", out_fields="ID")
    rows = client._query_feature_service("wells", out_fields="DEPTH")
    assert {row["attributes"]["FIELDS"] for row in rows} == {"DEPTH"}


def test_limit_holds_for_new_and_stored_pages(client):
    for _ in range(2):
        assert _ids(client._query_feature_service("wells", max_records=4)) == [
            0,
            1,
            2,
            3,
        ]
