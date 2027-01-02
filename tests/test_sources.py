"""Parsing of each source's answers (offline: recorded-shape payloads)."""

from pathlib import Path

from chine.model import Category
from chine.sources import discogs, sciencevie
from chine.sources.base import IDENTITY_FIELDS

DISCOGS_RELEASE = {
    "id": 1234,
    "title": "Hou ! La Menteuse",
    "artists": [{"name": "Dorothée (2)"}],
    "year": 1984,
    "country": "France",
    "formats": [{"name": "Vinyl", "qty": "1", "descriptions": ['7"', "45 RPM", "Single"]}],
    "labels": [{"name": "AB Productions", "catno": "AB 123"}],
    "identifiers": [{"type": "Matrix / Runout", "value": "X"}, {"type": "Barcode", "value": "3 259130 002563"}],
    "genres": ["Pop"],
    "styles": ["Chanson"],
    "tracklist": [
        {"position": "A", "title": "Hou ! La Menteuse", "duration": "3:12", "type_": "track"},
        {"position": "", "title": "Side B", "type_": "heading"},
        {"position": "B", "title": "Instrumental", "duration": "", "type_": "track"},
    ],
    "images": [
        {"type": "secondary", "uri": "https://i.discogs.com/b.jpg"},
        {"type": "primary", "uri": "https://i.discogs.com/a.jpg"},
    ],
    "uri": "https://www.discogs.com/release/1234",
}


# What an item fills must be declared by its source (Source.fields, extra_keys): `chine fields` shows it
def assert_fields_declared(item, source_class):
    filled = {name for name, value in item.to_dict().items() if value not in (None, "", [], {}, False)}
    assert filled - {*IDENTITY_FIELDS, "extra", "partial"} <= set(source_class.fields)
    assert set(item.extra) <= set(source_class.extra_keys)


def test_discogs_release():
    item = discogs.parse_release(DISCOGS_RELEASE)
    assert item.key == "discogs:1234"
    assert item.category == Category.MUSIC
    assert item.creators == ["Dorothée"]
    assert (item.media, item.formats, item.disc_count) == ("vinyl", ["Vinyl", '7"', "45 RPM", "Single"], 1)
    assert item.barcode == "3259130002563"
    assert (item.label, item.catalog_number) == ("AB Productions", "AB 123")
    assert item.tracklist == ["A Hou ! La Menteuse (3:12)", "B Instrumental"]
    assert item.cover_url == "https://i.discogs.com/a.jpg"
    assert not item.partial  # get_item(): the full release
    assert_fields_declared(item, discogs.Discogs)


def test_discogs_barcode_result():
    item = discogs.parse_search_result(
        {
            "id": 99,
            "title": "Nana Mouskouri - L'Amour En Héritage",
            "year": "1985",
            "format": ["Vinyl", '7"', "45 RPM", "Vinyl"],
            "barcode": ["3 259130 002563", "AB 1"],
            "label": ["Philips"],
            "catno": "884 088-7",
            "genre": ["Pop"],
            "cover_image": "https://i.discogs.com/c.jpg",
            "uri": "/release/99",
        }
    )
    assert (item.title, item.creators, item.year) == ("L'Amour En Héritage", ["Nana Mouskouri"], 1985)
    assert item.formats == ["Vinyl", '7"', "45 RPM"]
    assert item.barcode == "3259130002563"
    assert item.source_url == "https://www.discogs.com/release/99"
    assert item.partial  # a barcode match is a summary
    assert_fields_declared(item, discogs.Discogs)


def test_discogs_collection_entry():
    item = discogs.parse_collection_entry(
        {
            "id": 5,
            "date_added": "2026-12-01T10:00:00-08:00",
            "rating": 4,
            "basic_information": {
                "id": 5,
                "title": "Susanna",
                "artists": [{"name": "The Art Company"}],
                "year": 0,
                "formats": [{"name": "Vinyl", "qty": "2", "descriptions": ["LP"]}],
            },
        }
    )
    assert item.year is None and item.disc_count == 2
    assert item.partial  # a collection page entry is a summary
    assert item.extra == {"added_at": "2026-12-01T10:00:00-08:00", "rating": "4"}
    assert_fields_declared(item, discogs.Discogs)


def test_discogs_needs_a_token_at_start(monkeypatch):
    import pytest

    from chine.fetch import HttpClient
    from chine.sources.base import SourceError

    monkeypatch.delenv("DISCOGS_TOKEN", raising=False)
    with pytest.raises(SourceError, match="set DISCOGS_TOKEN"):
        discogs.Discogs(HttpClient())


def test_discogs_401_says_why(monkeypatch):
    import httpx
    import pytest

    from chine.fetch import HttpClient
    from chine.sources.base import SourceError

    monkeypatch.setenv("DISCOGS_TOKEN", "x" * 40)

    def discogs_answering(identity_status, owner=None):
        def answer(request):
            if request.url.path == "/oauth/identity":
                return httpx.Response(identity_status, json={"username": owner})
            return httpx.Response(401, json={})

        http = HttpClient(interval=0, retries=0, sleep=lambda s: None, transport=httpx.MockTransport(answer))
        return discogs.Discogs(http)

    with pytest.raises(SourceError, match="refuses DISCOGS_TOKEN itself"):
        list(discogs_answering(401).get_collection("someone"))
    with pytest.raises(SourceError, match="belongs to me: this collection is private"):
        list(discogs_answering(200, owner="me").get_collection("someone"))
    with pytest.raises(SourceError, match="collection of someone refused: DISCOGS_TOKEN could not be checked"):
        list(discogs_answering(503).get_collection("someone"))


def test_discogs_follows_its_announced_quota(monkeypatch):
    """Discogs headers + its 60 s window: paced on the announced limit, pause when it runs low."""
    import httpx
    import pytest

    from chine.fetch import HttpClient
    from chine.fetch.ratelimit import MARGIN

    monkeypatch.setenv("DISCOGS_TOKEN", "x" * 40)
    slept = []
    quota = {"x-discogs-ratelimit": "60", "x-discogs-ratelimit-used": "20", "x-discogs-ratelimit-remaining": "40"}
    http = HttpClient(
        interval=0,
        sleep=slept.append,
        transport=httpx.MockTransport(lambda r: httpx.Response(200, headers=quota, json=DISCOGS_RELEASE)),
    )
    source = discogs.Discogs(http)
    http.set_interval(source.host, 0)
    source.get_item("1234")
    assert http.interval_for(source.host) == pytest.approx(60 / 60 * MARGIN)
    assert slept == []

    quota["x-discogs-ratelimit-remaining"] = "2"
    source.get_item("1234")
    assert slept[-1] == pytest.approx(4 * 60 / 60)  # 2 left, back to QUOTA_LOW + 1: 4 to come back


PAGES = Path(__file__).parent / "pages"


def test_sciencevie_old_issue():
    page = (PAGES / "sciencevie-0001.html").read_text("utf-8")
    issue = sciencevie.parse_issue(page, "1913-1920/0001")
    assert (issue.title, issue.year, issue.pages, issue.media) == ("Science et Vie n° 1", 1913, 148, "magazine")
    assert (issue.month, issue.series, issue.volume) == (4, "Science et Vie", 1)
    assert issue.cover_url == "https://www.blary.eu/science_et_vie/1913-1920/sv0001.jpg"
    assert issue.notes.splitlines() == [
        "• Le problème de l’heure",
        "• LES CLASSIQUES DE LA SCIENCE : Pourquoi les races se modifient lentement",  # small capitals glued back
        "• Les sports féminins",
    ]
    assert sorted(issue.extra) == ["cbz", "next", "pdf"]
    assert issue.extra["next"] == "1913-1920/0002"
    assert_fields_declared(issue, sciencevie.ScienceVie)


def test_sciencevie_recent_issue_with_sections():
    page = (PAGES / "sciencevie-1144.html").read_text("utf-8")
    issue = sciencevie.parse_issue(page, "2013-2016/1144")
    assert (issue.title, issue.year, issue.pages) == ("Science et Vie n° 1144", 2013, 140)
    assert issue.notes.splitlines() == [
        "• FORUM",
        "== ACTUS ==",
        "• Labos : Ce sont bien des cellules de tyrannosaure – etc.",
        "== FONDAMENTAL ==",
        "• À LA UNE : On sait recréer l’Univers !",
    ]
    assert "pdf" not in issue.extra  # less than 50 years old: not downloadable
    assert_fields_declared(issue, sciencevie.ScienceVie)


def test_sciencevie_issue_ids():
    import pytest

    from chine.sources.base import SourceError

    url = "https://www.blary.eu/science_et_vie/svdetail.pml?groupe=1913-1920&numero=0001"
    assert sciencevie.issue_id_of(url) == sciencevie.issue_id_of("1913-1920/0001") == "1913-1920/0001"
    with pytest.raises(SourceError, match="is not an issue"):
        sciencevie.issue_id_of("1913")


def test_sciencevie_collection_stays_in_its_group_unless_all_groups():
    import httpx

    from chine.fetch import HttpClient

    def page(next_issue: str = "") -> str:
        arrow = f'<td class="droite"><a href="svdetail.pml?{next_issue}">next</a></td>' if next_issue else ""
        return arrow + "<h3>mai 1913 – 10 pages</h3>"

    site = {  # 0001 -> 0002 -> 0003, in the next group -> end
        "0001": page("groupe=1913-1920&amp;numero=0002"),
        "0002": page("groupe=1921-1925&amp;numero=0003"),
        "0003": page(),
    }

    def answer(request):
        return httpx.Response(200, text=site[request.url.params["numero"]])

    http = HttpClient(sleep=lambda s: None, transport=httpx.MockTransport(answer))
    source = sciencevie.ScienceVie(http)
    in_group = [issue.source_id for issue in source.get_collection("1913-1920/0001")]
    assert in_group == ["1913-1920/0001", "1913-1920/0002"]
    every_group = [issue.source_id for issue in source.get_collection("1913-1920/0001", all_groups=True)]
    assert every_group == ["1913-1920/0001", "1913-1920/0002", "1921-1925/0003"]


def test_sciencevie_collection_fetches_only_what_the_cache_misses(tmp_path):
    import httpx

    from chine.cache import Cache
    from chine.fetch import HttpClient

    site = {
        "0001": '<td class="droite"><a href="svdetail.pml?groupe=g&amp;numero=0002">next</a></td><h3>1913</h3>',
        "0002": "<h3>1913</h3>",  # the last issue
    }
    fetched = []

    def answer(request):
        fetched.append(request.url.params["numero"])
        return httpx.Response(200, text=site[request.url.params["numero"]])

    source = sciencevie.ScienceVie(HttpClient(sleep=lambda s: None, transport=httpx.MockTransport(answer)))
    cache = Cache(tmp_path)
    cache.save(list(source.get_collection("g/0001", cache=cache)))
    assert fetched == ["0001", "0002"]
    fetched.clear()
    states = []
    issues = source.get_collection("g/0001", cache=cache, on_item=lambda issue, state: states.append(state))
    assert [issue.source_id for issue in issues] == ["g/0001", "g/0002"]
    assert fetched == ["0002"]  # 0001 from the cache; 0002 again, being the last one
    assert states == ["skip", "fetch"]


def test_sciencevie_cover_title():
    assert sciencevie.cover_title_of("• Forum\n• EN COUVERTURE : La pilule qui dope la mémoire") == (
        "La pilule qui dope la mémoire"
    )
    assert sciencevie.cover_title_of("== À LA UNE : Algorithmes ==\n• Une nouvelle intelligence est née") == (
        "Algorithmes : Une nouvelle intelligence est née"
    )
    assert sciencevie.cover_title_of("== À LA UNE : La fin du nucléaire ? ==\n• L’industrie au pied du mur") == (
        "La fin du nucléaire ? L’industrie au pied du mur"
    )
    assert sciencevie.cover_title_of("== À LA UNE ==\n• À quoi pensent les bêtes\n• 8 pensées animales") == (
        "À quoi pensent les bêtes"
    )
    assert sciencevie.cover_title_of("• DOSSIER : Menaces sur l’eau\n• EN COUVERTURE : La pilule") == "La pilule"
    assert sciencevie.cover_title_of("• L’évènement : Le cryptage\n• DOSSIER : On a retrouvé Adam") == (
        "On a retrouvé Adam"
    )
    assert sciencevie.cover_title_of("== DOSSIER : Anthropologie : L’homme change-t-il ? ==\n• Plus grands") == (
        "L’homme change-t-il ?"
    )
    assert sciencevie.cover_title_of("• DOSSIER : Ovnis : enquête sur une nouvelle piste") == (
        "Ovnis : enquête sur une nouvelle piste"
    )
    assert sciencevie.cover_title_of("• Recherche\n• DOSSIER VIRUS : La fin de l’Homme ?") == "La fin de l’Homme ?"
    assert sciencevie.cover_title_of("• L’évènement : Le cryptage en semi-liberté\n• Forum") is None


def test_sciencevie_year_before_a_line_break():
    page = "<h3>mai 1915<br />(3<sup>e</sup> n<sup>o</sup> spécial) – 196 pages + carte</h3>"
    issue = sciencevie.parse_issue(page, "1913-1920/0020")
    assert (issue.year, issue.month, issue.pages) == (1915, 5, 196)
    assert sciencevie.parse_issue(page, "h1945-1960/0012").title == "Science et Vie hors-série n° 12"


def test_sciencevie_collection_gets_past_a_wrong_next_arrow():
    import httpx

    from chine.fetch import HttpClient

    site = {  # 0903's arrow leads to a missing 0892: 0904 is read instead
        ("1989-1992", "0903"): '<td class="droite"><a href="svdetail.pml?groupe=1993-1996&amp;numero=0892">n</a></td>'
        "<h3>décembre 1992</h3>",
        ("1993-1996", "0904"): "<h3>janvier 1993</h3>",
    }

    def answer(request):
        page = site.get((request.url.params["groupe"], request.url.params["numero"]), "<p>no issue</p>")
        return httpx.Response(200, text=page)

    source = sciencevie.ScienceVie(HttpClient(sleep=lambda s: None, transport=httpx.MockTransport(answer)))
    issues = source.get_collection("1989-1992/0903", all_groups=True)
    assert [issue.source_id for issue in issues] == ["1989-1992/0903", "1993-1996/0904"]
