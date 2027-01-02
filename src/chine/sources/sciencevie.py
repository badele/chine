"""Science & Vie back issues, on Jean-Luc Blary's site: https://www.blary.eu/science_et_vie/

HTML pages, no API. An issue id is "<group>/<number>" (1913-1920/0001), as in the URL of
its page, which is empty without its group. Each page links to the next issue (td.droite),
from the last issue of a group to the first of the next group.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterator
from itertools import pairwise
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from chine.cache import Cache
from chine.model import FRENCH_MONTHS, Category, Item, first_year
from chine.sources.base import Source, SourceError

logger = logging.getLogger(__name__)
SITE = "https://www.blary.eu"
ISSUE_PAGE = f"{SITE}/science_et_vie/svdetail.pml"
SERIES = {"h": "hors-série", "s": "spécial"}  # first letter of the group: h1945-1960, s1994-2020
COVER = "(?:EN COUVERTURE|À LA UNE)"  # how the table of contents marks the cover story, since 1997
MAIN_FILE = "DOSSIER(?: [A-ZÀ-Ý]+)?"  # the issue's main file: "DOSSIER", "DOSSIER VIRUS", since 1993


class ScienceVie(Source):
    name = "sciencevie"
    description = "Science & Vie back issues: table of contents, cover, CBZ/PDF links (blary.eu, HTML)"
    categories = (Category.MAGAZINE,)
    fields = ("year", "month", "media", "series", "volume", "language", "pages", "notes", "cover_url", "source_url")
    extra_keys = ("cover_title", "cbz", "pdf", "next")
    host = urlsplit(SITE).hostname
    interval = 2.0  # a personal site announcing no quota: stay polite

    def get_item(self, source_id: str) -> Item:
        issue_id = issue_id_of(source_id)
        return parse_issue(self._issue_page(issue_id), issue_id)

    # This issue and the next ones of its group (of all groups with all_groups), page after page.
    # With a cache, the issues already in it are not fetched again. on_item(issue, "fetch" or "skip").
    def get_collection(
        self,
        name: str,
        all_groups: bool = False,
        cache: Cache | None = None,
        on_item: Callable[[Item, str], None] | None = None,
    ) -> Iterator[Item]:
        issue_id = issue_id_of(name)
        first_group = group_of(issue_id)
        previous = None
        while issue_id and (all_groups or group_of(issue_id) == first_group):
            cached = self._cached_issue(issue_id, cache)
            issue = cached or self._next_issue(issue_id, previous)
            if on_item:
                on_item(issue, "skip" if cached else "fetch")
            yield issue
            previous, issue_id = issue, issue.extra.get("next")

    # The issue a "next" arrow leads to. A few arrows are wrong (n° 903 -> 1993-1996/0892): then the
    # issue numbered after the previous one, in the group of the arrow.
    def _next_issue(self, issue_id: str, previous: Item | None) -> Item:
        try:
            return self.get_item(issue_id)
        except SourceError:
            if previous is None or previous.volume is None:
                raise
            number = issue_id.split("/")[1]
            following = f"{group_of(issue_id)}/{previous.volume + 1:0{len(number)}d}"
            logger.warning(
                "sciencevie: the next issue of n° %s is not %s, trying %s", previous.volume, issue_id, following
            )
            return self.get_item(following)

    # An issue of the cache whose next issue is known; the last one is fetched again, a new issue may follow it
    def _cached_issue(self, issue_id: str, cache: Cache | None) -> Item | None:
        issue = cache.get(f"{self.name}:{issue_id}") if cache else None
        return issue if issue and issue.extra.get("next") else None

    def _issue_page(self, issue_id: str) -> str:
        group, number = issue_id.split("/")
        return self.http.get(ISSUE_PAGE, params={"groupe": group, "numero": number}).text


# "1913-1920/0001", or the URL of the issue page -> "1913-1920/0001"
def issue_id_of(text: str) -> str:
    in_url = re.search(r"groupe=([\w-]+)&(?:amp;)?numero=(\w+)", text)
    if in_url:
        return "/".join(in_url.groups())
    if re.fullmatch(r"[\w-]+/\w+", text):
        return text
    raise SourceError(f"sciencevie: {text!r} is not an issue (1913-1920/0001, or the URL of its page)")


def group_of(issue_id: str) -> str:
    return issue_id.split("/")[0]


# An issue page: "avril 1913 – 148 pages", the cover, the table of contents, the downloads, the next issue
def parse_issue(page: str, issue_id: str) -> Item:
    soup = BeautifulSoup(page, "html.parser")
    if soup.h3 is None:
        raise SourceError(f"sciencevie: no issue {issue_id}")
    date_and_pages = soup.h3.get_text(" ")  # "mai 1915<br />(3e no spécial)": the year stays a word
    pages = re.search(r"(\d+) pages", date_and_pages)
    group, number = issue_id.split("/")
    cover = soup.select_one(f'img[src^="/science_et_vie/{group}/"]')
    notes = "\n".join(_contents_line(entry) for entry in soup.select("p.liste"))
    cover_title = cover_title_of(notes)
    series = f"Science et Vie {SERIES.get(group[0], '')}".strip()
    return Item(
        source="sciencevie",
        source_id=issue_id,
        category=Category.MAGAZINE,
        title=f"{series} n° {int(number)}",
        year=first_year(date_and_pages),
        month=month_of(date_and_pages),
        media="magazine",
        series=series,
        volume=int(number),
        language="fr",
        pages=int(pages.group(1)) if pages else None,
        notes=notes,
        cover_url=urljoin(SITE, cover["src"]) if cover else None,
        source_url=f"{ISSUE_PAGE}?groupe={group}&numero={number}",
        extra={
            **({"cover_title": cover_title} if cover_title else {}),
            **_downloads(soup),
            "next": _next_issue_id(soup),
        },
    )


# "avril 1913 – 148 pages" -> 4; the first month of "juillet-août 1950"
def month_of(date: str) -> int | None:
    found = re.search("|".join(FRENCH_MONTHS), date.lower())
    return FRENCH_MONTHS.index(found.group()) + 1 if found else None


# The cover story in the table of contents, marked « EN COUVERTURE » or « À LA UNE », else the main
# file (« DOSSIER »: usually another story than the cover when both are marked). None before 1993,
# and for the few issues whose cover story is a plain article: nothing marks it.
def cover_title_of(notes: str) -> str | None:
    return _cover_story(notes) or _main_file(notes)


# "• EN COUVERTURE : X"; the first article of an "== À LA UNE ==" section, after the theme of an
# "== À LA UNE : Algorithmes ==" one (the small line above the headline on the cover)
def _cover_story(notes: str) -> str | None:
    for line, next_line in pairwise([*notes.splitlines(), ""]):
        titled = re.fullmatch(rf"• {COVER} : (.+)", line)
        if titled:
            return titled.group(1)
        section = re.fullmatch(rf"== {COVER}(?: : (.+))? ==", line)
        if section and next_line.startswith("• "):
            return _with_theme(section.group(1), next_line.removeprefix("• "))
        if section and section.group(1):
            return section.group(1)
    return None


# "• DOSSIER : X", "• DOSSIER VIRUS : X", or the title of a "== DOSSIER : Physique : X ==" section,
# without its discipline ("Physique : ")
def _main_file(notes: str) -> str | None:
    found = re.search(
        rf"^(?:• {MAIN_FILE} : (.+)|== {MAIN_FILE} : (?:[A-ZÀ-Ý][a-zà-ÿ]+ : )?(.+?) ?:? ==)$", notes, re.M
    )
    return (found.group(1) or found.group(2)) if found else None


# "Algorithmes : Une nouvelle intelligence est née"; "La fin du nucléaire ? L’industrie au pied du mur"
def _with_theme(theme: str | None, headline: str) -> str:
    if not theme:
        return headline
    theme = theme.rstrip(" :")  # "== DOSSIER : POLLUTION, LES DANGERS DE LA VILLE : =="
    return f"{theme} {headline}" if theme.endswith(("?", "!")) else f"{theme} : {headline}"


# "• An article", or "== ACTUS ==" for a section heading (coloured line, recent issues)
def _contents_line(entry: Tag) -> str:
    text = " ".join(entry.get_text().split())  # small capitals are split in spans: F<span>ORUM</span>
    return f"== {text} ==" if entry.get("style") else text


# The issue the "next" arrow leads to, None on the last one
def _next_issue_id(soup: BeautifulSoup) -> str | None:
    link = soup.select_one("td.droite a")
    return issue_id_of(link["href"]) if link else None


# {"cbz": url, "pdf": url}, for the issues old enough to be downloadable
def _downloads(soup: BeautifulSoup) -> dict[str, str]:
    links = [urljoin(SITE, link["href"]) for link in soup.select("td.bouton.vert a")]
    return {link.rsplit(".", 1)[-1]: link for link in links}
