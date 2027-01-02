"""From summaries to full items: the collection fetcher calls the item fetcher.

A listing (a search page, a user's collection page) is cheap: one request for up
to 100 items, but each one is a summary (`Item.partial`: no barcode, no tracklist...).
`complete` calls `source.get_item(id)` for each summary, one request per item at the
source's rate, and skips the items already complete in the cache: an interrupted
collection resumes where it stopped.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator

import httpx

from chine.cache import Cache
from chine.model import Item
from chine.sources.base import Source, SourceError

logger = logging.getLogger(__name__)


def complete(
    source: Source,
    items: Iterable[Item],
    cache: Cache | None = None,
    *,
    refresh: bool = False,
    on_item: Callable[[Item, str], None] | None = None,
) -> Iterator[Item]:
    """Full items for these summaries, in the same order.

    refresh: fetch again even when the cache already has the full item.
    on_item(item, state): progress callback, state = "fetch", "skip" (taken from the cache)
    or "fail" (get failed, the summary is kept).
    Values only the listing knows (Item.extra: date added, rating...) are kept.
    """
    for summary in items:
        how = "fetch"  # not a summary: the listing fetched the full item
        item = summary
        if summary.partial:
            cached = None if refresh or cache is None else cache.get(summary.key)
            if cached and not cached.partial:
                item, how = cached, "skip"
            else:
                try:
                    item, how = source.get_item(summary.source_id), "fetch"
                except (SourceError, httpx.HTTPStatusError) as exc:
                    logger.warning("%s: full item not fetched (%s), summary kept", summary.key, exc)
                    item, how = summary, "fail"
            item.extra = {**summary.extra, **item.extra}
        if on_item:
            on_item(item, how)
        yield item
