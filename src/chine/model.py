"""The common model: what every source produces and every exporter reads.

A source maps its own data to `Item`; an exporter maps `Item` to the format of a
collection manager. Neither knows about the other, so adding a site or a target
is one module.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field, fields
from enum import StrEnum
from typing import Any

FRENCH_MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
                 "octobre", "novembre", "décembre")  # fmt: skip


class Category(StrEnum):
    MUSIC = "music"
    BOOK = "book"
    MAGAZINE = "magazine"
    MOVIE = "movie"
    GAME = "game"
    OTHER = "other"


@dataclass
class Item:
    source: str  # source module name: discogs, sciencevie...
    source_id: str  # id in that source
    category: Category
    title: str
    creators: list[str] = field(default_factory=list)  # artists, authors, developers...
    year: int | None = None
    month: int | None = None  # 1-12, the issue of a monthly magazine
    media: str | None = None  # vinyl, cd, cassette, digital, book...
    formats: list[str] = field(default_factory=list)  # descriptors: LP, 7", 45 RPM, Single...
    disc_count: int | None = None
    barcode: str | None = None  # EAN/UPC, or ISBN for a book
    label: str | None = None  # record label
    catalog_number: str | None = None
    publisher: str | None = None  # book or game publisher
    series: str | None = None  # a magazine, a book series
    volume: int | None = None  # number in the series: the issue of a magazine
    country: str | None = None
    language: str | None = None
    pages: int | None = None
    genres: list[str] = field(default_factory=list)
    styles: list[str] = field(default_factory=list)
    tracklist: list[str] = field(default_factory=list)  # "A1 Title (3:12)"
    cover_url: str | None = None
    source_url: str | None = None
    notes: str | None = None
    extra: dict[str, str] = field(default_factory=dict)  # source-specific, kept for exporters
    # A summary from a listing (search hit, collection page): source.get_item() gives the full item
    partial: bool = False

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["category"] = str(self.category)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Item:
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in data.items() if k in known}
        values["category"] = Category(values.get("category", Category.OTHER))
        return cls(**values)


def first_year(value: Any) -> int | None:
    """1984, "1984", "1984-05-02", "May 1984" -> 1984; anything else -> None."""
    if isinstance(value, int):
        return value or None
    if not value:
        return None
    for token in str(value).replace("-", " ").replace("/", " ").split():
        if len(token) == 4 and token.isdigit():
            return int(token)
    return None


def only_digits(text: str) -> str:
    return re.sub(r"\D", "", text)
