"""Quotas announced in the headers, and the pace computed from them."""

import httpx
import pytest

from chine.fetch import HttpClient
from chine.fetch.ratelimit import MARGIN, Quota, plan, read_quota, retry_after

NOW = 1_800_000_000.0


def test_read_the_header_families():
    assert read_quota({"x-discogs-ratelimit": "25", "x-discogs-ratelimit-remaining": "3"}) == Quota(3, 25)
    # limit from used + remaining
    assert read_quota({"x-discogs-ratelimit-used": "20", "x-discogs-ratelimit-remaining": "40"}) == Quota(40, 60)
    # reset as a Unix time (GitHub, MusicBrainz) or as seconds
    headers = {"x-ratelimit-limit": "300", "x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(NOW) + 30)}
    assert read_quota(headers, now=NOW) == Quota(0, 300, 30)
    headers = {"ratelimit-limit": "100;w=60", "ratelimit-remaining": "7", "ratelimit-reset": "12"}
    assert read_quota(headers) == Quota(7, 100, 12, 60.0)
    assert read_quota({"content-type": "application/json"}) is None
    assert read_quota({"x-ratelimit-remaining": "lots"}) is None


def test_plan():
    # window known: interval from the limit, with the margin; plenty left: no pause
    assert plan(Quota(40, 60), window=60) == (pytest.approx(MARGIN), 0.0)
    # low in a moving window: until QUOTA_LOW + 1 came back
    assert plan(Quota(2, 25), window=60) == (pytest.approx(60 / 25 * MARGIN), pytest.approx(4 * 60 / 25))
    # a reset is announced: wait for it
    assert plan(Quota(0, 300, reset=30), window=None) == (None, 30.0)
    # window unknown, no reset: nothing to compute, the interval is kept
    assert plan(Quota(1, 300), window=None) == (None, 0.0)


def test_retry_after():
    assert retry_after({"retry-after": "7"}) == 7.0
    assert retry_after({"retry-after": "Fri, 15 Jan 2027 08:00:30 GMT"}, now=1_800_000_000.0) > 0
    assert retry_after({"retry-after": "soon"}) is None
    assert retry_after({}) is None


def test_http_client_follows_any_api_quota():
    """A new API with X-RateLimit-* headers is followed without any code in its source."""
    slept = []
    quota = {"x-ratelimit-limit": "100", "x-ratelimit-remaining": "50"}
    http = HttpClient(
        interval=0,
        sleep=slept.append,
        transport=httpx.MockTransport(lambda r: httpx.Response(200, headers=quota, json={})),
    )
    http.set_quota_window("api.example.org", 60)
    http.get("https://api.example.org/a")
    assert http.interval_for("api.example.org") == pytest.approx(60 / 100 * MARGIN)
    http.set_interval("api.example.org", 0)

    quota.update({"x-ratelimit-remaining": "1", "x-ratelimit-reset": "20"})
    http.get("https://api.example.org/a")
    assert slept[-1] == 20.0  # waits for the announced reset

    http.set_interval("other.example.org", 0)
    quota.clear()
    http.get("https://other.example.org/b")
    assert http.interval_for("other.example.org") == 0  # no quota announced: the interval is kept
