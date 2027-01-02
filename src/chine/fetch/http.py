"""Polite HTTP: one client, a minimal interval per host, the announced quotas, honest retries."""

from __future__ import annotations

import logging
import os
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from chine import __version__
from chine.fetch.ratelimit import plan, read_quota, retry_after

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = f"chine/{__version__} (+https://github.com/badele/chine)"
RETRY_STATUSES = (429, 502, 503, 504)


def user_agent() -> str:
    return os.environ.get("CHINE_USER_AGENT") or DEFAULT_USER_AGENT


class HttpClient:
    """httpx client with a minimal interval between two requests to the same host.

    `intervals` sets the starting interval per host (MusicBrainz asks for 1 request per
    second). When an answer announces a quota (chine.fetch.ratelimit), the interval follows
    it and chine pauses before the quota runs out. 429/5xx are retried after Retry-After
    (capped).
    """

    def __init__(
        self,
        *,
        interval: float = 1.0,
        intervals: dict[str, float] | None = None,
        retries: int = 3,
        max_wait: float = 60.0,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
    ):
        self.interval, self.intervals = interval, dict(intervals or {})
        self.retries, self.max_wait, self.sleep = retries, max_wait, sleep
        self.windows: dict[str, float] = {}  # quota window per host, when the API does not say it
        self._last: dict[str, float] = {}
        self.client = httpx.Client(
            headers={"User-Agent": user_agent(), "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"},
            follow_redirects=True,
            timeout=timeout,
            transport=transport,
        )

    def set_interval(self, host: str, seconds: float) -> None:
        self.intervals[host] = seconds

    def set_quota_window(self, host: str, seconds: float) -> None:
        """Seconds the announced limit of this host applies to (Discogs: 60)."""
        self.windows[host] = seconds

    def interval_for(self, host: str) -> float:
        return self.intervals.get(host, self.interval)

    def _follow_quota(self, host: str, response: httpx.Response, pause: bool) -> None:
        quota = read_quota(response.headers)
        if quota is None:
            return
        interval, wait = plan(quota, self.windows.get(host))
        if interval is not None and abs(interval - self.interval_for(host)) > 0.01:
            logger.info("%s: quota of %s requests, one every %.1fs", host, quota.limit, interval)
            self.set_interval(host, interval)
        if pause and wait > 0:
            log = logger.warning if wait > 60 else logger.info
            log("%s: %s request(s) left in the quota, pausing %.0fs", host, quota.remaining, wait)
            self.sleep(wait)

    def _wait_turn(self, host: str) -> None:
        interval = self.interval_for(host)
        elapsed = time.monotonic() - self._last.get(host, float("-inf"))
        if elapsed < interval:
            self.sleep(interval - elapsed)
        self._last[host] = time.monotonic()

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        host = urlsplit(url).hostname or ""
        for attempt in range(self.retries + 1):
            self._wait_turn(host)
            response = self.client.request(method, url, **kwargs)
            retry = response.status_code in RETRY_STATUSES and attempt < self.retries
            self._follow_quota(host, response, pause=not retry)  # a retry waits on its own
            if retry:
                # A rate limit window is often a minute: 15, 30, 60 s without Retry-After
                default = 15.0 * 2**attempt if response.status_code == 429 else 2.0 * 2**attempt
                wait = min(retry_after(response.headers) or default, self.max_wait)
                logger.warning("%s %s -> %s, retry in %.0fs", method, url, response.status_code, wait)
                self.sleep(wait)
                continue
            response.raise_for_status()
            return response
        raise AssertionError("unreachable")

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def get_json(self, url: str, **kwargs: Any) -> Any:
        return self.get(url, **kwargs).json()

    def close(self) -> None:
        self.client.close()
