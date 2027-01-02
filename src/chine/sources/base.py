"""Contract of a source: turn a site (or its API) into `Item`s."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator

from chine.fetch import HttpClient
from chine.model import Category, Item

IDENTITY_FIELDS = ("source", "source_id", "category", "title")  # filled by every source


class SourceError(Exception):
    """A source cannot answer (missing token, unknown id...): a message for the user."""


class Source(ABC):
    name: str = ""
    description: str = ""
    # Categories of items this source provides (music, book...). Informative for now: only shown
    # by `chine sources`; not the --category option, which filters items on Item.category.
    categories: tuple[Category, ...] = ()
    env: tuple[str, ...] = ()  # environment variables it reads (tokens), shown by `chine sources`
    # Item fields it fills besides IDENTITY_FIELDS, and its Item.extra keys, shown by `chine fields`
    fields: tuple[str, ...] = ()
    extra_keys: tuple[str, ...] = ()
    host: str = ""  # host of its API or site, where the pace below applies
    # Starting seconds between two requests to its host, kept when the answers announce no
    # quota. When they do (X-RateLimit-*, chine.fetch.ratelimit), HttpClient follows it.
    interval: float = 1.0
    quota_window: float | None = None  # seconds the announced limit covers, if the API does not say

    def __init__(self, http: HttpClient):
        self.http = http
        if self.host:
            http.set_interval(self.host, self.interval)
            if self.quota_window:
                http.set_quota_window(self.host, self.quota_window)

    # The full item of an id: one request
    @abstractmethod
    def get_item(self, source_id: str) -> Item: ...

    # Items carrying a barcode (EAN/UPC/ISBN). A summary (Item.partial) is completed with
    # get_item() by chine.collect.complete().
    def lookup_barcode(self, barcode: str) -> list[Item]:
        raise SourceError(f"{self.name} has no barcode lookup")

    # Every item of a collection (a user's on Discogs), summaries or full items
    def get_collection(self, name: str) -> Iterator[Item]:
        raise SourceError(f"{self.name} has no collections")
