"""Transport contract of the weekly feed client (#431). No network is used."""

import traceback
from unittest.mock import Mock, patch

import pytest
import requests

from worldenergydata.eia import client as eia_client
from worldenergydata.eia.client import EIAFeedClient, EIAFeedError

# The "+" and "/" are percent-encoded in a URL, so both spellings must go.
KEY = "synthetic+key/1234"
GET = "worldenergydata.eia.client.requests.get"


@pytest.fixture
def client():
    return EIAFeedClient(api_key=KEY)


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    """Record the waits instead of sleeping."""
    recorded = []
    monkeypatch.setattr(eia_client.time, "sleep", recorded.append)
    return recorded


def reply(status=200, body=None, text=""):
    response = Mock(status_code=status, text=text)
    response.json.return_value = body
    return response


def page(*series, **extra):
    return reply(body={"response": {"data": [{"series": s} for s in series], **extra}})


@pytest.mark.parametrize("error", [requests.ConnectionError, requests.Timeout])
def test_network_error_never_carries_the_key(client, error, caplog):
    """The error is built from a real prepared URL, as requests does."""

    def fail(url, *, params, timeout):
        prepared = requests.Request("GET", url, params=params).prepare()
        raise error(f"Max retries exceeded with url: {prepared.url} ({KEY})")

    with patch(GET, side_effect=fail), pytest.raises(EIAFeedError) as caught:
        client.fetch_petroleum_weekly()

    shown = "".join(traceback.format_exception(caught.value)) + caplog.text
    assert "synthetic+key" not in shown
    assert "synthetic%2Bkey" not in shown
    assert "REDACTED" in str(caught.value)


def test_error_body_never_carries_the_key(client):
    with patch(GET, return_value=reply(403, text=f"invalid api_key {KEY}")):
        with pytest.raises(EIAFeedError, match="403: invalid api_key REDACTED"):
            client.fetch_petroleum_weekly()


@pytest.mark.parametrize(
    "first", [reply(429), reply(500), reply(503), requests.ConnectionError("reset")]
)
def test_passing_failure_is_retried(client, waits, first):
    with patch(GET, side_effect=[first, page("A", total=1)]) as get:
        assert len(client.fetch_petroleum_weekly()) == 1
    assert get.call_count == 2
    assert waits == [2.0]


def test_retries_are_bounded(client, waits):
    with patch(GET, return_value=reply(503, text="down")) as get:
        with pytest.raises(EIAFeedError, match="503: down"):
            client.fetch_petroleum_weekly()
    assert get.call_count == 3
    assert waits == [2.0, 4.0]


@pytest.mark.parametrize("status", [400, 403, 404])
def test_client_error_is_not_retried(client, waits, status):
    with patch(GET, return_value=reply(status)) as get:
        with pytest.raises(EIAFeedError, match=str(status)):
            client.fetch_petroleum_weekly()
    get.assert_called_once()
    assert waits == []


@pytest.mark.parametrize(
    "body",
    [
        {"error": "bad request"},
        {"response": {}},
        {"response": {"data": None}},
        {"response": {"data": {"series": "A"}}},
        {"response": None},
        [],
    ],
)
def test_body_without_a_data_list_is_an_error(client, body):
    with patch(GET, return_value=reply(body=body)):
        with pytest.raises(EIAFeedError, match="response.data"):
            client.fetch_petroleum_weekly()


def test_body_that_is_not_json_is_an_error(client):
    response = reply()
    response.json.side_effect = requests.JSONDecodeError("Expecting value", "<html>", 0)
    with patch(GET, return_value=response):
        with pytest.raises(EIAFeedError, match="not JSON"):
            client.fetch_petroleum_weekly()


def test_missing_total_reads_to_the_first_empty_page(client):
    """Before, a missing total counted as 0 and the first page ended the fetch."""
    pages = [page("A", "B"), page("C"), page()]
    with patch(GET, side_effect=pages) as get:
        records = client.fetch_petroleum_weekly()
    assert [record["series"] for record in records] == ["A", "B", "C"]
    assert get.call_count == 3


def test_endless_pages_stop_at_the_limit(client, monkeypatch):
    monkeypatch.setattr(eia_client, "MAX_PAGES", 4)
    with patch(GET, return_value=page("A")) as get:
        with pytest.raises(EIAFeedError, match="within 4 pages"):
            client.fetch_petroleum_weekly()
    assert get.call_count == 4


def test_rows_short_of_the_total_are_reported(client, caplog):
    with patch(GET, side_effect=[page("A", total=3), page(total=3)]):
        assert len(client.fetch_petroleum_weekly()) == 1
    assert "ended at 1 of 3 rows" in caplog.text
