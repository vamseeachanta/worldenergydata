"""Retry waits in the metocean BaseClient (refs #431).

Waits must grow exponentially and carry random jitter. ``random.uniform``
and ``time.sleep`` are patched so the test is deterministic and fast.
No network: the HTTP client is a stub returning synthetic responses.
"""

import email.utils
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest

from worldenergydata.metocean.clients import base_client
from worldenergydata.metocean.clients.base_client import BaseClient
from worldenergydata.metocean.constants import DataSource
from worldenergydata.metocean.exceptions import RateLimitError

URL = "https://example.invalid/data"


class _Client(BaseClient):
    def fetch_stations(self, bbox=None, active_only=True):
        return []

    def fetch_realtime(self, station_id, parameters=None):
        return []

    def fetch_historical(self, *args, **kwargs):
        return []


def _client(statuses):
    client = _Client(source=list(DataSource)[0], base_url=URL)
    client.config = SimpleNamespace(
        max_retries=3, retry_delay=5, rate_limit_delay=0, request_timeout=1
    )
    client.client = MagicMock()
    client.client.request.side_effect = [
        httpx.Response(code, request=httpx.Request("GET", URL)) for code in statuses
    ]
    return client


@pytest.mark.parametrize(
    "jitter, expected",
    [
        # uniform returns its upper bound: full exponential waits 5, 10, 20.
        (lambda a, b: b, [5.0, 10.0, 20.0]),
        # uniform returns its lower bound: half of each wait.
        (lambda a, b: a, [2.5, 5.0, 10.0]),
    ],
)
def test_server_error_waits_grow_exponentially_with_jitter(jitter, expected):
    client = _client([503, 503, 503, 200])
    with (
        patch.object(base_client.random, "uniform", side_effect=jitter) as uniform,
        patch.object(base_client.time, "sleep") as sleep,
    ):
        response = client._make_request("")

    assert response.status_code == 200
    assert [c.args[0] for c in sleep.call_args_list] == expected
    assert uniform.call_count == 3


# Retry-After (RFC 9110, section 10.2.3): delay-seconds or an HTTP-date.
def _rate_limited(header, replies):
    obj = _client([])
    # Build the date after the client, so slow construction does not eat the wait.
    request = httpx.Request("GET", URL)
    if header == "in 120 s":
        header = email.utils.formatdate(time.time() + 120, usegmt=True)
    headers = {} if header is None else {"Retry-After": header}
    obj.client.request.side_effect = [
        httpx.Response(code, headers=headers, request=request) for code in replies
    ]
    return obj


@pytest.mark.parametrize(
    "header, low, high",
    [
        ("120", 120.0, 120.0),
        (None, 60.0, 60.0),
        ("-5", 60.0, 60.0),
        ("Wed, 21 Oct 2015 07:28:00 GMT", 0.0, 0.0),  # past date: no wait
        ("in 120 s", 115.0, 120.0),  # the date drops the fraction of a second
    ],
)
def test_rate_limit_waits_for_retry_after(header, low, high):
    obj = _rate_limited(header, [429, 200])
    with patch.object(base_client.time, "sleep") as sleep:
        assert obj._make_request("").status_code == 200
    (wait,) = [c.args[0] for c in sleep.call_args_list]
    assert low <= wait <= high


def test_rate_limit_error_carries_whole_seconds_from_an_http_date():
    obj = _rate_limited("in 120 s", [429] * 4)
    with patch.object(base_client.time, "sleep"):
        with pytest.raises(RateLimitError) as info:
            obj._make_request("")
    assert isinstance(info.value.details["retry_after"], int)
    assert 115 < info.value.details["retry_after"] <= 120
