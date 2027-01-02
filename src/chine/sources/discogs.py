"""Discogs (music), through its API: https://www.discogs.com/developers

Every request needs a personal token (DISCOGS_TOKEN): the API refuses anonymous ones.
"""

from __future__ import annotations

import contextlib
import os
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit

import httpx

from chine.model import Category, Item, first_year, only_digits
from chine.sources.base import Source, SourceError

API = "https://api.discogs.com"
BARCODE_MATCHES = 10  # a barcode may be on several pressings
GET_A_TOKEN = "discogs.com > Settings > Developers > Generate new token"
MEDIA = {
    "vinyl": "vinyl",
    "cd": "cd",
    "cassette": "cassette",
    "file": "digital",
    "cdr": "cd",
}


class Discogs(Source):
    name = "discogs"
    description = "Discogs releases by id or barcode, user collections (API)"
    categories = (Category.MUSIC,)
    env = ("DISCOGS_TOKEN",)
    fields = ("creators", "year", "media", "formats", "disc_count", "barcode", "label", "catalog_number", "country",
              "genres", "styles", "tracklist", "cover_url", "source_url", "notes")  # fmt: skip
    extra_keys = ("added_at", "rating")  # from a collection
    host = urlsplit(API).hostname
    interval = 1.2  # until the first answer announces the quota
    quota_window = 60.0  # the announced limit is per minute

    def __init__(self, *args: Any, **kwargs: Any):
        token = os.environ.get("DISCOGS_TOKEN")
        if not token:
            raise SourceError(f"discogs: set DISCOGS_TOKEN ({GET_A_TOKEN})")
        self.auth = {"Authorization": f"Discogs token={token}"}
        super().__init__(*args, **kwargs)

    # Releases carrying a barcode, through the database search (summaries)
    def lookup_barcode(self, barcode: str) -> list[Item]:
        params = {"barcode": only_digits(barcode), "type": "release", "per_page": BARCODE_MATCHES}
        page = self._get_json("/database/search", f"barcode {barcode}", **params)
        return [parse_search_result(result) for result in page.get("results", [])]

    # The full release of an id
    def get_item(self, source_id: str) -> Item:
        release = self._get_json(f"/releases/{source_id}", f"release {source_id}")
        return parse_release(release)

    # Every release of a user's collection, page by page (summaries)
    def get_collection(self, user: str) -> Iterator[Item]:
        path = f"/users/{user}/collection/folders/0/releases"
        page, pages = 1, 1
        while page <= pages:
            data = self._get_json(path, f"collection of {user}", page=page, per_page=100, sort="added")
            pages = data.get("pagination", {}).get("pages", 1)
            yield from map(parse_collection_entry, data.get("releases", []))
            page += 1

    # GET with the token; a refusal or a missing page becomes a message saying what to do
    def _get_json(self, path: str, what: str, **params: Any) -> Any:
        try:
            return self.http.get_json(API + path, params=params, headers=self.auth)
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            if status == 401:
                raise SourceError(f"discogs: {what} refused: {self._why_refused()}") from error
            if status == 404:
                raise SourceError(f"discogs: {what} not found") from error
            raise

    # Explains a 401 by asking Discogs who owns the token
    def _why_refused(self) -> str:
        try:
            owner = self.http.get_json(f"{API}/oauth/identity", headers=self.auth)["username"]
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 401:
                return f"Discogs refuses DISCOGS_TOKEN itself (revoked, mistyped?): get a new one ({GET_A_TOKEN})"
            return "DISCOGS_TOKEN could not be checked"
        except httpx.HTTPError:
            return "DISCOGS_TOKEN could not be checked"
        return f"DISCOGS_TOKEN belongs to {owner}: this collection is private, only its owner can read it"


# Full release (/releases/{id})
def parse_release(release: dict[str, Any]) -> Item:
    media, formats, disc_count = _formats(release.get("formats"))
    label = (release.get("labels") or [{}])[0]
    images = release.get("images") or []
    primary_image = next((image for image in images if image.get("type") == "primary"), None)
    cover = primary_image or (images[0] if images else {})
    return Item(
        source="discogs",
        source_id=str(release["id"]),
        category=Category.MUSIC,
        title=release.get("title", ""),
        creators=_artists(release),
        year=first_year(release.get("year") or release.get("released")),
        media=media,
        formats=formats,
        disc_count=disc_count,
        barcode=_barcode(release.get("identifiers")),
        label=label.get("name"),
        catalog_number=label.get("catno"),
        country=release.get("country"),
        genres=release.get("genres") or [],
        styles=release.get("styles") or [],
        tracklist=[_track(track) for track in release.get("tracklist", []) if track.get("type_", "track") == "track"],
        cover_url=cover.get("uri"),
        source_url=release.get("uri"),
        notes=release.get("notes"),
    )


# Search result (/database/search): "Artist - Title" in one string (summary)
def parse_search_result(result: dict[str, Any]) -> Item:
    artist, _, title = (result.get("title") or "").partition(" - ")
    if not title:
        artist, title = "", artist
    formats = list(dict.fromkeys(result.get("format") or []))
    barcodes = [only_digits(code) for code in result.get("barcode") or []]
    return Item(
        source="discogs",
        source_id=str(result["id"]),
        category=Category.MUSIC,
        title=title.strip(),
        creators=[clean_artist(artist)] if artist else [],
        year=first_year(result.get("year")),
        media=next((MEDIA[word.lower()] for word in formats if word.lower() in MEDIA), None),
        formats=formats,
        barcode=next((code for code in barcodes if len(code) >= 8), None),
        label=(result.get("label") or [None])[0],
        catalog_number=result.get("catno"),
        country=result.get("country"),
        genres=result.get("genre") or [],
        styles=result.get("style") or [],
        cover_url=result.get("cover_image"),
        source_url=f"https://www.discogs.com{result['uri']}" if result.get("uri") else None,
        partial=True,
    )


# Entry of a collection page: the release in basic_information (summary)
def parse_collection_entry(entry: dict[str, Any]) -> Item:
    release = entry.get("basic_information", {})
    release_id = release.get("id") or entry["id"]
    media, formats, disc_count = _formats(release.get("formats"))
    label = (release.get("labels") or [{}])[0]
    item = Item(
        source="discogs",
        source_id=str(release_id),
        category=Category.MUSIC,
        title=release.get("title", ""),
        creators=_artists(release),
        year=first_year(release.get("year")),
        media=media,
        formats=formats,
        disc_count=disc_count,
        label=label.get("name"),
        catalog_number=label.get("catno"),
        genres=release.get("genres") or [],
        styles=release.get("styles") or [],
        cover_url=release.get("cover_image") or None,
        source_url=f"https://www.discogs.com/release/{release_id}",
        partial=True,
    )
    if entry.get("date_added"):
        item.extra["added_at"] = entry["date_added"]
    if entry.get("rating"):
        item.extra["rating"] = str(entry["rating"])
    return item


# Artist without the number Discogs adds to homonyms: "Dorothée (2)" -> "Dorothée"
def clean_artist(name: str) -> str:
    return re.sub(r"\s+\(\d+\)$", "", name.strip()).rstrip("*").strip()


def _artists(release: dict[str, Any]) -> list[str]:
    return [clean_artist(artist["name"]) for artist in release.get("artists", []) if artist.get("name")]


# "A1 Title (3:12)"
def _track(track: dict[str, Any]) -> str:
    duration = f"({track['duration']})" if track.get("duration") else ""
    return " ".join(part for part in (track.get("position"), track.get("title"), duration) if part)


# Formats of a release -> (media, format words, disc count)
def _formats(formats: list[dict[str, Any]] | None) -> tuple[str | None, list[str], int | None]:
    media, words, disc_count = None, [], 0
    for fmt in formats or []:
        name = fmt.get("name") or ""
        media = media or MEDIA.get(name.lower())
        words += [name, *(fmt.get("descriptions") or []), fmt.get("text")]
        with contextlib.suppress(ValueError):  # qty is a string, not always a number
            disc_count += int(fmt.get("qty") or 0)
    return media, [word for word in dict.fromkeys(words) if word], disc_count or None


def _barcode(identifiers: list[dict[str, Any]] | None) -> str | None:
    for identifier in identifiers or []:
        if identifier.get("type") == "Barcode" and identifier.get("value"):
            return only_digits(identifier["value"]) or None
    return None
