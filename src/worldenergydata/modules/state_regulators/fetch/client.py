"""Synchronous, bounded, cache-first state-regulator fetching."""

import socket
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import datetime, timezone
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .policy import (
    BudgetExceeded,
    FetchConfig,
    ResponseTooLarge,
    TermsCheck,
    TermsDenied,
    UnreachableTarget,
    header_delay,
    origin_of,
)
from .storage import CacheStore, FetchResult, atomic_json, validate_response


def _response_headers(headers: Any) -> dict[str, str]:
    """Combine repeated limit and length fields from urllib text headers."""
    fields = {}
    combined = {
        "ratelimit-limit": "RateLimit-Limit",
        "content-length": "Content-Length",
    }
    repeated: dict[str, list[str]] = {}
    for name, value in headers.items():
        key = combined.get(name.lower())
        if key:
            repeated.setdefault(key, []).append(value)
        else:
            fields[name] = value
    for name, values in repeated.items():
        fields[name] = ", ".join(values)
    return fields


class _RejectedResponse(ValueError):
    """Carry pacing headers when successful transport yields invalid evidence."""

    def __init__(self, message: str, headers: dict[str, str]) -> None:
        super().__init__(message)
        self.headers = headers


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> None:
        return None


class Fetcher:
    """All network attempts share a persisted rolling per-host budget."""

    def __init__(
        self,
        config: FetchConfig,
        terms: list[TermsCheck],
        *,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.terms = terms
        self.clock = clock
        self.sleep = sleep
        self.store = CacheStore(config.cache_root)
        self.opener = build_opener(_NoRedirect())

    def _host(self, url: str) -> str:
        origin_of(url)
        return str(urlsplit(url).hostname).lower()

    def _reserve(self, url: str) -> None:
        host = self._host(url)
        state = self.store.state["hosts"].setdefault(
            host, {"attempts": [], "next_at": 0}
        )
        delay = max(0.0, state["next_at"] - self.clock())
        if delay > self.config.max_sleep_seconds:
            resume = datetime.fromtimestamp(state["next_at"], timezone.utc)
            raise BudgetExceeded(f"Wait for {host}; resume at {resume.isoformat()} UTC")
        if delay:
            self.sleep(delay)
        now = self.clock()
        state["attempts"] = [
            t for t in state["attempts"] if t > now - self.config.budget_window
        ]
        if len(state["attempts"]) >= self.config.budget_requests:
            raise BudgetExceeded(
                f"Request budget exhausted for {host}; resume after the window"
            )
        state["attempts"].append(now)
        state["next_at"] = now + self.config.fallback_interval
        self.store.save()

    def _cooldown(self, url: str, headers: Any) -> None:
        delay = header_delay(
            dict(headers),
            self.config.fallback_interval,
            self.config.budget_window,
            datetime.fromtimestamp(self.clock(), timezone.utc),
        )
        self.store.state["hosts"][self._host(url)]["next_at"] = self.clock() + delay
        self.store.save()

    def fetch(self, url: str) -> FetchResult:
        """First uncached fetch is preflight; no duplicate probe connection."""
        origin_of(url)
        # Earlier recorded permission keeps cached data readable after withdrawal.
        # This path makes no network request; purging is an explicit operator action.
        cached = self.store.get(url)
        if cached:
            return cached
        permission = next((check for check in self.terms if check.permits(url)), None)
        if permission is None:
            raise TermsDenied(f"No recorded bulk permission for {origin_of(url)}")
        atomic_json(
            self.store.root / "terms-checks.json",
            [asdict(t) for t in self.terms],
            root=self.store.root,
        )
        for attempt in range(self.config.max_retries + 1):
            self._reserve(url)
            try:
                payload, headers = self._request(url)
            except (ResponseTooLarge, _RejectedResponse) as rejected:
                self._cooldown(url, rejected.headers)
                raise
            except HTTPError as error:
                self._cooldown(url, _response_headers(error.headers))
                error.close()
                if error.code != 429 or attempt == self.config.max_retries:
                    raise
            else:
                self._cooldown(url, headers)
                return self.store.put(
                    url, payload, headers, asdict(permission), retry_count=attempt
                )
        raise AssertionError("Retry loop exhausted without a result")

    def _request(self, url: str) -> tuple[bytes, dict[str, str]]:
        request = Request(url, headers={"User-Agent": self.config.user_agent})
        try:
            with self.opener.open(request, timeout=self.config.timeout) as response:
                headers = _response_headers(response.headers)
                cap = self.config.max_response_bytes
                length = response.headers.get("Content-Length")
                try:
                    advertised = int(length) if length is not None else 0
                except ValueError:
                    advertised = 0
                message = f"Response from {origin_of(url)} exceeds cap of {cap} bytes"
                if advertised > cap:
                    raise ResponseTooLarge(message, headers)
                try:
                    payload = response.read(cap + 1)
                except (HTTPException, OSError):
                    self._cooldown(url, headers)
                    raise
                if len(payload) > cap:
                    raise ResponseTooLarge(message, headers)
                try:
                    validate_response(url, payload, headers, response.getcode())
                except ValueError as error:
                    raise _RejectedResponse(str(error), headers) from error
                return payload, headers
        except HTTPError:
            raise
        except (URLError, OSError) as error:
            reason = error.reason if isinstance(error, URLError) else error
            layer = (
                "name-resolution"
                if isinstance(reason, socket.gaierror)
                else "network-reachability"
            )
            raise UnreachableTarget(
                f"{layer}: target={origin_of(url)} machine=the build host; {reason}"
            ) from error

    def preflight(self, url: str) -> FetchResult:
        """Reachability is verified by the first budgeted fetch, retaining its bytes."""
        return self.fetch(url)

    def run(
        self, urls: Iterable[str], *, dry_run: bool = False
    ) -> list[FetchResult] | dict[str, Any]:
        if dry_run:
            return self.project(urls)
        return [self.preflight(url) for url in urls]

    def project(self, urls: Iterable[str]) -> dict[str, Any]:
        """Offline baseline estimate; retries/latency and unknown windows remain uncertain."""
        unique = list(dict.fromkeys(urls))
        start = projected = self.clock()
        count = 0
        attempts: dict[str, list[float]] = {}
        next_at: dict[str, float] = {}
        limit = self.config.budget_requests
        for url in unique:
            host = self._host(url)
            if self.store.get(url) is not None:
                continue
            count += 1
            if host not in attempts:
                state = self.store.state["hosts"].get(host, {})
                attempts[host] = sorted(state.get("attempts", []))
                next_at[host] = state.get("next_at", 0)
            projected = max(projected, next_at[host])
            history = attempts[host]
            # The Nth most recent start must expire before another fits,
            # even when the saved history used a higher request budget.
            if len(history) >= limit:
                projected = max(projected, history[-limit] + self.config.budget_window)
            history.append(projected)
            next_at[host] = projected + self.config.fallback_interval
        return {
            "projected_requests": count,
            "cached_urls": len(unique) - count,
            "estimated_seconds": projected - start,
            "maximum_attempts": count * (self.config.max_retries + 1),
            "terms_permitted": all(
                any(t.permits(url) for t in self.terms) for url in unique
            ),
            "assumptions": (
                "Serial pacing baseline; excludes latency and retries. "
                "Unknown vendor window uses configured window. "
                "Budget exhaustion stops execution for later resume."
            ),
        }
