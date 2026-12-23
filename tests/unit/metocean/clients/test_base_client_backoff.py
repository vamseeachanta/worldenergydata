"""Retry waits in the metocean BaseClient (refs #431).

Waits must grow exponentially and carry random jitter. ``random.uniform``
and ``time.sleep`` are patched so the test is deterministic and fast.
No network: the HTTP client is a stub returning synthetic responses.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest

from worldenergydata.metocean.clients import base_client
from worldenergydata.metocean.clients.base_client import BaseClient
from worldenergydata.metocean.constants import DataSource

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
