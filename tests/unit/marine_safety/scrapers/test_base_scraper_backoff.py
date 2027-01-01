"""Retry waits in the marine_safety BaseScraper (refs #431).

Waits must grow exponentially and carry random jitter, as in the metocean
BaseClient. ``random.uniform`` and ``time.sleep`` are patched so the test is
deterministic and fast. No network: the HTTP client is a stub returning
synthetic responses or raising synthetic errors.
"""

import email.utils
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest

from worldenergydata.marine_safety.constants import DataSource
from worldenergydata.marine_safety.exceptions import HTTPError, RateLimitError
from worldenergydata.marine_safety.scrapers import base_scraper
from worldenergydata.marine_safety.scrapers.base_scraper import BaseScraper

URL = "https://example.invalid/data"


class _Scraper(BaseScraper):
    def scrape(self, *args, **kwargs):
        return []

    def validate_data(self, data):
        return True


def _scraper(side_effect, retry_delay=5):
    scraper = _Scraper(source=list(DataSource)[0], base_url=URL)
    scraper.config = SimpleNamespace(
        max_retries=3, retry_delay=retry_delay, rate_limit_delay=0, request_timeout=1
    )
    scraper.client = MagicMock()
    scraper.client.request.side_effect = side_effect
    return scraper


def _responses(statuses):
    return [httpx.Response(c, request=httpx.Request("GET", URL)) for c in statuses]


UPPER = (lambda a, b: b, [5.0, 10.0, 20.0])  # full exponential waits
LOWER = (lambda a, b: a, [2.5, 5.0, 10.0])  # half of each wait


@pytest.mark.parametrize("jitter, expected", [UPPER, LOWER])
def test_server_error_waits_grow_exponentially_with_jitter(jitter, expected):
    scraper = _scraper(_responses([503, 503, 503, 200]))
    with (
        patch.object(base_scraper.random, "uniform", side_effect=jitter) as uniform,
        patch.object(base_scraper.time, "sleep") as sleep,
    ):
        response = scraper._make_request("")

    assert response.status_code == 200
    assert [c.args[0] for c in sleep.call_args_list] == expected
    assert uniform.call_count == 3


@pytest.mark.parametrize(
    "error",
    [
        httpx.ReadTimeout("slow", request=httpx.Request("GET", URL)),
        httpx.ConnectError("down", request=httpx.Request("GET", URL)),
    ],
    ids=["timeout", "network"],
)
@pytest.mark.parametrize("jitter, expected", [UPPER, LOWER])
def test_timeout_and_network_waits_use_the_same_backoff(error, jitter, expected):
    ok = httpx.Response(200, request=httpx.Request("GET", URL))
    scraper = _scraper([error, error, error, ok])
    with (
        patch.object(base_scraper.random, "uniform", side_effect=jitter),
        patch.object(base_scraper.time, "sleep") as sleep,
    ):
        assert scraper._make_request("").status_code == 200

    assert [c.args[0] for c in sleep.call_args_list] == expected


def test_jitter_bounds_are_half_and_all_of_the_base_wait():
    scraper = _scraper([], retry_delay=4)
    with patch.object(base_scraper.random, "uniform", return_value=0.0) as uniform:
        assert scraper._backoff_delay(3) == 8.0  # base 4 * 2**2 = 16
    uniform.assert_called_once_with(0, 8.0)


def test_client_error_is_not_retried():
    scraper = _scraper(_responses([404]))
    with patch.object(base_scraper.time, "sleep") as sleep:
        with pytest.raises(HTTPError):
            scraper._make_request("")
    sleep.assert_not_called()
    assert scraper.client.request.call_count == 1


def test_server_errors_stop_after_max_retries():
    scraper = _scraper(_responses([503] * 4))
    with (
        patch.object(base_scraper.random, "uniform", side_effect=lambda a, b: b),
        patch.object(base_scraper.time, "sleep") as sleep,
    ):
        with pytest.raises(HTTPError):
            scraper._make_request("")
    assert scraper.client.request.call_count == 4
    assert [c.args[0] for c in sleep.call_args_list] == [5.0, 10.0, 20.0]


# Retry-After (RFC 9110, section 10.2.3): delay-seconds or an HTTP-date.
def _rate_limited(header, replies):
    obj = _scraper([])
    obj.logger = MagicMock()  # its module logger crashes on warning (separate issue)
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
    with patch.object(base_scraper.time, "sleep") as sleep:
        assert obj._make_request("").status_code == 200
    (wait,) = [c.args[0] for c in sleep.call_args_list]
    assert low <= wait <= high


def test_rate_limit_error_carries_whole_seconds_from_an_http_date():
    obj = _rate_limited("in 120 s", [429] * 4)
    with patch.object(base_scraper.time, "sleep"):
        with pytest.raises(RateLimitError) as info:
            obj._make_request("")
    assert isinstance(info.value.details["retry_after"], int)
    assert 115 < info.value.details["retry_after"] <= 120
