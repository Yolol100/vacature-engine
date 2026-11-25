from __future__ import annotations

import json
import random
import time
from contextlib import contextmanager
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from threading import Lock
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen


class FetchError(RuntimeError):
    def __init__(self, category: str, message: str, *, status: int | None = None):
        super().__init__(message)
        self.category = category
        self.status = status


def _http_error_category(status: int) -> str:
    if status == 429:
        return "rate_limited"
    if status in {401, 403}:
        return "blocked_or_auth_required"
    if 500 <= status < 600:
        return "upstream_transient"
    return "http_error"


class _NoJobicyRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # The feed has an explicit canonical endpoint. Do not follow a redirect
        # that the provider request gate cannot independently pace.
        return None


def _jobicy_retry_delay(header: str | None, *, now: float) -> float:
    if header:
        value = header.strip()
        if value.isascii() and value.isdecimal() and len(value) <= 16:
            return max(1.0, float(value))
        try:
            when = parsedate_to_datetime(value)
            if when.tzinfo is not None:
                return max(1.0, when.timestamp() - now)
        except (ValueError, TypeError, OverflowError, OSError):
            pass
    return 3600.0


class _JobicyGate:
    """Share Jobicy spacing and Retry-After among this process's HTTP clients."""

    def __init__(self, *, clock=time.monotonic, sleep=time.sleep, wall_clock=time.time):
        self._lock = Lock()
        self._clock = clock
        self._sleep = sleep
        self._wall_clock = wall_clock
        self._next = float("-inf")
        self._blocked_until = float("-inf")

    @contextmanager
    def pause_and_observe(self):
        with self._lock:
            current = self._clock()
            if current < self._blocked_until:
                raise FetchError("rate_limited", "Jobicy deferred until provider cooldown ends", status=429)
            if current < self._next:
                self._sleep(self._next - current)
            self._next = self._clock() + 1.0
            try:
                yield
            except HTTPError as exc:
                if exc.code == 429:
                    delay = _jobicy_retry_delay(
                        exc.headers.get("Retry-After") if exc.headers else None,
                        now=self._wall_clock(),
                    )
                    self._blocked_until = self._clock() + delay
                    raise FetchError("rate_limited", "Jobicy responded with 429; deferred",
                                     status=429) from exc
                raise


_JOBICY_GATE = _JobicyGate()
_JOBICY_OPENER = build_opener(_NoJobicyRedirect()).open


@contextmanager
def _open_public(request: Request, *, timeout: float):
    host = urlsplit(request.full_url).hostname
    if host in {"jobicy.com", "www.jobicy.com"}:
        with _JOBICY_GATE.pause_and_observe():
            with _JOBICY_OPENER(request, timeout=timeout) as response:
                yield response
    else:
        with urlopen(request, timeout=timeout) as response:
            yield response


@dataclass
class HttpClient:
    timeout_seconds: float = 20.0
    retries: int = 2
    max_response_bytes: int = 50 * 1024 * 1024
    user_agent: str = "Webactueel-Vacature-Ingestion/0.2"

    def _get_bytes(self, url: str, *, headers: dict[str, str] | None = None) -> bytes:
        attempts = max(0, int(self.retries)) + 1
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                req_headers = {"User-Agent": self.user_agent}
                if headers:
                    req_headers.update(headers)
                request = Request(url, headers=req_headers, method="GET")
                with _open_public(request, timeout=self.timeout_seconds) as response:
                    status = getattr(response, "status", 200)
                    declared = response.headers.get("Content-Length")
                    if declared:
                        try:
                            if int(declared) > self.max_response_bytes:
                                raise FetchError(
                                    "response_too_large",
                                    f"declared response exceeds {self.max_response_bytes} bytes",
                                    status=status,
                                )
                        except ValueError:
                            pass
                    body = response.read(self.max_response_bytes + 1)
                    if len(body) > self.max_response_bytes:
                        raise FetchError(
                            "response_too_large",
                            f"response exceeds {self.max_response_bytes} bytes",
                            status=status,
                        )
                    return body
            except HTTPError as exc:
                last = exc
                category = _http_error_category(exc.code)
                if attempt + 1 >= attempts or exc.code not in {429, 500, 502, 503, 504}:
                    raise FetchError(category, f"HTTP {exc.code} for {url}", status=exc.code) from exc
            except (URLError, TimeoutError) as exc:
                last = exc
                if attempt + 1 >= attempts:
                    raise FetchError("timeout_or_network", f"network error for {url}: {exc}") from exc
            if attempt + 1 < attempts:
                delay = min(4.0, 0.25 * (2**attempt)) + random.random() * 0.1
                time.sleep(delay)
        raise FetchError("other_technical_failure", f"fetch failed: {last}")

    def head_status(self, url: str, *, headers: dict[str, str] | None = None) -> int:
        """Return a lightweight HEAD status; 404/410 are normal closed-listing evidence."""
        attempts = max(0, int(self.retries)) + 1
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                req_headers = {"User-Agent": self.user_agent, "Accept": "*/*"}
                if headers:
                    req_headers.update(headers)
                request = Request(url, headers=req_headers, method="HEAD")
                with _open_public(request, timeout=self.timeout_seconds) as response:
                    return int(getattr(response, "status", 200))
            except HTTPError as exc:
                last = exc
                if exc.code in {404, 410}:
                    return exc.code
                category = _http_error_category(exc.code)
                if attempt + 1 >= attempts or exc.code not in {429, 500, 502, 503, 504}:
                    raise FetchError(category, f"HTTP {exc.code} for {url}", status=exc.code) from exc
            except (URLError, TimeoutError) as exc:
                last = exc
                if attempt + 1 >= attempts:
                    raise FetchError("timeout_or_network", f"network error for {url}: {exc}") from exc
            if attempt + 1 < attempts:
                delay = min(4.0, 0.25 * (2**attempt)) + random.random() * 0.1
                time.sleep(delay)
        raise FetchError("other_technical_failure", f"HEAD failed: {last}")

    def get_json(self, url: str, *, headers: dict[str, str] | None = None) -> Any:
        req_headers = {"Accept": "application/json"}
        if headers:
            req_headers.update(headers)
        body = self._get_bytes(url, headers=req_headers)
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise FetchError("malformed_result", f"invalid JSON: {exc}") from exc

    def get_text(self, url: str, *, headers: dict[str, str] | None = None) -> str:
        req_headers = {"Accept": "text/html,application/xhtml+xml,text/plain;q=0.8"}
        if headers:
            req_headers.update(headers)
        body = self._get_bytes(url, headers=req_headers)
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError:
            return body.decode("utf-8", errors="replace")
