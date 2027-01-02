"""Quotas announced by an API in its answers, and the pace that respects them.

Many APIs say in every answer how many requests they allow and how many are left:

  Discogs          X-Discogs-Ratelimit, -Used, -Remaining         moving 60 s window
  common           X-RateLimit-Limit, -Remaining, -Used, -Reset   (GitHub, MusicBrainz...)
  IETF draft       RateLimit-Limit, -Remaining, -Reset            "100;w=60" gives the window

HttpClient reads them after each answer (with or without a token, the headers tell):
- interval = window / limit × MARGIN, when the window is known (header "w=" or declared
  by the source): the pace the API allows, with room for another app on the same IP;
- when QUOTA_LOW requests or fewer are left, a pause: until the reset when the API gives
  it, else until enough requests came back in a moving window (one every window/limit s).
A 429 or 503 is then retried after Retry-After (HttpClient).
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

MARGIN = 1.2  # interval 20% longer than the quota allows: the IP may be shared (another app at home)
QUOTA_LOW = 5  # requests left below which chine waits for the quota to come back

# (limit, remaining, used, reset) header names, lower case; None when the family has none
FAMILIES = (
    ("x-discogs-ratelimit", "x-discogs-ratelimit-remaining", "x-discogs-ratelimit-used", None),
    ("x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-used", "x-ratelimit-reset"),
    ("ratelimit-limit", "ratelimit-remaining", None, "ratelimit-reset"),
)
EPOCH = 1_000_000_000  # a reset above this is a Unix time, not a number of seconds


@dataclass(frozen=True)
class Quota:
    remaining: int
    limit: int | None = None
    reset: float | None = None  # seconds until the quota is full again
    window: float | None = None  # seconds the limit applies to, when the API says it


def read_quota(headers: Mapping[str, str], now: float | None = None) -> Quota | None:
    """The quota announced by an answer, or None when it announces none."""
    for limit_name, remaining_name, used_name, reset_name in FAMILIES:
        remaining = _int(headers.get(remaining_name))
        if remaining is None:
            continue
        raw_limit = headers.get(limit_name) or ""
        limit = _int(raw_limit)
        if limit is None and used_name:
            used = _int(headers.get(used_name))
            limit = None if used is None else used + remaining
        window = re.search(r"\bw=(\d+)", raw_limit)
        reset = _int(headers.get(reset_name)) if reset_name else None
        if reset is not None and reset > EPOCH:
            reset = max(0, reset - (time.time() if now is None else now))
        return Quota(remaining, limit, reset, float(window.group(1)) if window else None)
    return None


def plan(
    quota: Quota, window: float | None, margin: float = MARGIN, low: int = QUOTA_LOW
) -> tuple[float | None, float]:
    """(interval to keep, or None: unknown; pause now, in seconds) for an announced quota."""
    window = quota.window or window
    interval = window / quota.limit * margin if window and quota.limit else None
    pause = 0.0
    if quota.remaining <= low:
        if quota.reset is not None:
            pause = float(quota.reset)
        elif window and quota.limit:
            pause = (low + 1 - quota.remaining) * window / quota.limit
    return interval, pause


def retry_after(headers: Mapping[str, str], now: float | None = None) -> float | None:
    """Retry-After in seconds: a number, or an HTTP date."""
    value = (headers.get("retry-after") or "").strip()
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - (time.time() if now is None else now))
    except (TypeError, ValueError):
        return None


def _int(value: str | None) -> int | None:
    """First integer of a header value ("100", "100;w=60", "100, 100;w=60")."""
    match = re.match(r"\s*(\d+)", value or "")
    return int(match.group(1)) if match else None
