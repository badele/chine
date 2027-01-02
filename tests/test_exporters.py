import csv
import json

from chine.cache import Cache
from chine.exporters import EXPORTERS
from chine.model import Category, Item

VINYL = Item(
    source="discogs",
    source_id="1",
    category=Category.MUSIC,
    title="Hou ! La Menteuse",
    creators=["Dorothée"],
    year=1984,
    media="vinyl",
    formats=["Vinyl", '7"', "45 RPM", "Single", "Stereo"],
    disc_count=1,
    barcode="3259130002563",
    label="AB",
    genres=["Pop"],
    styles=["Chanson", "Variété"],
    cover_url="https://img/a.jpg",
    source_url="https://www.discogs.com/release/1",
    extra={"added_at": "2026-12-01"},
)
BOOK = Item(
    source="openlibrary",
    source_id="978",
    category=Category.BOOK,
    title="Le Petit Prince",
    creators=["Saint-Exupéry"],
    publisher="Gallimard",
    pages=96,
    media="book",
)


def read(path):
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t" if path.suffix == ".tsv" else ","))


def test_dvinyl_music_columns(tmp_path):
    [path] = EXPORTERS["dvinyl"]().export([VINYL], tmp_path / "out.tsv")
    [row] = read(path)
    assert row["title"] == "Hou ! La Menteuse" and row["artist"] == "Dorothée"
    assert (row["media_type"], row["disc_size"], row["speed"], row["release_type"]) == (
        "vinyl",
        '7"',
        "45 RPM",
        "Single",
    )
    assert row["format_type"] == "Stereo"
    assert row["styles"] == "Chanson, Variété"
    assert row["cover_image"] == "https://img/a.jpg"
    assert row["added_at"] == "2026-12-01"
    assert "https://www.discogs.com/release/1" in row["comments"]


def test_dvinyl_one_file_per_category(tmp_path):
    paths = EXPORTERS["dvinyl"]().export([VINYL, BOOK], tmp_path / "out.tsv")
    assert sorted(p.name for p in paths) == ["out-book.tsv", "out-music.tsv"]
    [book] = read(tmp_path / "out-book.tsv")
    assert (book["author"], book["publisher"], book["pages"]) == ("Saint-Exupéry", "Gallimard", "96")


def test_dvinyl_magazine_columns(tmp_path):
    issue = Item(source="sciencevie", source_id="1997-2000/0953", category=Category.MAGAZINE,
                 title="Science et Vie n° 953", series="Science et Vie", volume=953, year=1997, month=2, language="fr",
                 pages=164, extra={"cover_title": "La pilule qui dope la mémoire"})  # fmt: skip
    [path] = EXPORTERS["dvinyl"]().export([issue], tmp_path / "sv.tsv")
    [row] = read(path)
    assert (row["creator"], row["numero"], row["year"], row["mois"]) == ("Science et Vie", "953", "1997", "février")
    assert (row["couverture"], row["pages"]) == ("La pilule qui dope la mémoire", "164")


def test_cache_one_file_per_source(tmp_path):
    cache = Cache(tmp_path)
    cache.save([VINYL, BOOK])
    cache.save([VINYL])  # upsert, no duplicate
    assert sorted(p.name for p in tmp_path.iterdir()) == ["discogs.json", "openlibrary.json"]  # no temp file
    assert cache.get("discogs:1") == VINYL
    assert [i.key for i in cache.items()] == ["discogs:1", "openlibrary:978"]
    assert [i.key for i in cache.items(category=Category.BOOK)] == ["openlibrary:978"]
    assert [i.key for i in cache.items(source="discogs")] == ["discogs:1"]

    # A fix made by hand in a source file is what the next run reads
    data = json.loads((tmp_path / "discogs.json").read_text())
    assert data["discogs:1"]["fetched_at"]
    data["discogs:1"]["year"] = 1985
    (tmp_path / "discogs.json").write_text(json.dumps(data))
    reopened = Cache(tmp_path)
    assert reopened.get("discogs:1").year == 1985

    assert reopened.delete("openlibrary:978") and not reopened.delete("openlibrary:978")
    assert [i.key for i in Cache(tmp_path).items()] == ["discogs:1"]

    # Deleting a source file starts that source again, the others stay
    (tmp_path / "discogs.json").unlink()
    assert Cache(tmp_path).get("discogs:1") is None


def test_cache_saving_one_source_leaves_the_others_untouched(tmp_path):
    Cache(tmp_path).save([BOOK])
    before = (tmp_path / "openlibrary.json").stat().st_mtime_ns
    Cache(tmp_path).save([VINYL])
    assert (tmp_path / "openlibrary.json").stat().st_mtime_ns == before


def test_cache_path_must_be_a_folder(tmp_path):
    import pytest

    with pytest.raises(ValueError, match="folder"):
        Cache(tmp_path / "chine.json")
