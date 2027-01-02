"""DVinyl (https://github.com/Kyonew/Dvinyl): TSV for its generic CSV import.

Admin panel > Imports > « Import CSV générique »: one module per import, so one
file per category (music, book...). The columns carry DVinyl's own field names (v4.0.1,
plugins/<module>/index.ts and core/csvMapping.ts): its mapping screen pre-fills
them, nothing to map by hand.

Covers are URLs (cover_image): enable « image download » in DVinyl (per collection
or instance-wide) so it copies them locally.

DVinyl has no magazine module: create a custom one (/create-plugin) with the creator label
« Magazine » (Science et Vie), the year and comments options, and the fields « Numéro »,
« Pages » (numbers), « Mois » (text: « avril ») and « Couverture » (text, the cover story). The import
maps the columns to them, DVinyl matching columns to labels without accents or case.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from chine.exporters.base import Exporter, join, write_csv
from chine.model import FRENCH_MONTHS, Category, Item

# Values of DVinyl's music select fields (plugins/music/formatDetails.ts)
DISC_SIZES = ('7"', '10"', '12"')
SPEEDS = ("33 ⅓ RPM", "45 RPM", "78 RPM")
RELEASE_TYPES = ("Single", "Maxi-Single", "EP", "Mini-Album", "LP", "Album", "Compilation")

COLUMNS: dict[Category, list[str]] = {
    Category.MUSIC: [
        "title",
        "artist",
        "year",
        "media_type",
        "format_type",
        "disc_size",
        "speed",
        "release_type",
        "disc_count",
        "barcode",
        "label",
        "catalog_number",
        "country",
        "genres",
        "styles",
        "cover_image",
        "quantity",
        "added_at",
        "comments",
    ],
    Category.BOOK: [
        "title",
        "author",
        "publisher",
        "year",
        "barcode",
        "pages",
        "language",
        "genres",
        "cover_image",
        "quantity",
        "added_at",
        "series",
        "volume",
        "comments",
    ],
    Category.MAGAZINE: [
        "title",
        "creator",
        "numero",
        "year",
        "mois",
        "couverture",
        "pages",
        "cover_image",
        "quantity",
        "added_at",
        "comments",
    ],
    Category.MOVIE: [
        "title",
        "director",
        "studio",
        "year",
        "barcode",
        "format",
        "genres",
        "cover_image",
        "quantity",
        "comments",
    ],
    Category.GAME: [
        "title",
        "developer",
        "publisher",
        "year",
        "platform",
        "barcode",
        "genres",
        "cover_image",
        "quantity",
        "comments",
    ],
    Category.OTHER: ["title", "year", "barcode", "genres", "styles", "cover_image", "quantity", "comments"],
}


def _speed(word: str) -> str | None:
    w = word.replace("1/3", "⅓").replace("  ", " ")
    return next((s for s in SPEEDS if s.lower() == w.lower()), None)


def music_row(item: Item) -> dict[str, Any]:
    size = next((w for w in item.formats if w in DISC_SIZES), None)
    speed = next((s for w in item.formats if (s := _speed(w))), None)
    release = next((w for w in item.formats if w in RELEASE_TYPES), None)
    media_words = {"vinyl", "cd", "cassette", "file", "digital media"}
    rest = [w for w in item.formats if w not in (size, speed, release) and w.lower() not in media_words]
    return {
        "artist": join(item.creators),
        "media_type": item.media if item.media in ("vinyl", "cd", "cassette", "digital") else "",
        "format_type": join(rest),
        "disc_size": size,
        "speed": speed,
        "release_type": release,
        "disc_count": item.disc_count,
        "label": item.label,
        "catalog_number": item.catalog_number,
        "country": item.country,
    }


def row(item: Item) -> dict[str, Any]:
    base = {
        "title": item.title,
        "year": item.year,
        "barcode": item.barcode,
        "genres": join(item.genres),
        "styles": join(item.styles),
        "cover_image": item.cover_url,
        "quantity": 1,
        "added_at": item.extra.get("added_at", ""),
        "comments": join([item.notes, f"Source: {item.source_url}" if item.source_url else None], "\n\n"),
    }
    if item.category == Category.MUSIC:
        base |= music_row(item)
    elif item.category == Category.BOOK:
        base |= {
            "author": join(item.creators),
            "publisher": item.publisher,
            "pages": item.pages,
            "language": item.language,
            "series": item.series,
            "volume": item.volume,
        }
    elif item.category == Category.MAGAZINE:
        base |= {
            "creator": item.series,
            "numero": item.volume,
            "mois": _month_name(item),
            "couverture": item.extra.get("cover_title", ""),
            "pages": item.pages,
        }
    elif item.category == Category.MOVIE:
        base |= {"director": join(item.creators), "studio": item.publisher, "format": join(item.formats)}
    elif item.category == Category.GAME:
        base |= {"developer": join(item.creators), "publisher": item.publisher, "platform": join(item.formats)}
    return base


class DVinylExporter(Exporter):
    name = "dvinyl"
    description = "DVinyl generic CSV import (tab-separated), one file per module (music, book, magazine...)"
    extension = ".tsv"  # tabs: no comma of a title or a URL can shift a column

    def export(self, items: Iterable[Item], output: Path, **options: Any) -> list[Path]:
        by_category: dict[Category, list[Item]] = defaultdict(list)
        for item in items:
            by_category[item.category].append(item)
        written = []
        for category, group in sorted(by_category.items()):
            path = output if len(by_category) == 1 else _file_of_category(output, category)
            written.append(write_csv(path, COLUMNS[category], (row(item) for item in group), delimiter="\t"))
        return written


# collection.tsv -> collection-music.tsv: DVinyl imports one module at a time
def _file_of_category(output: Path, category: Category) -> Path:
    return output.with_name(f"{output.stem}-{category}{output.suffix or '.tsv'}")


# « avril » for a French magazine, else the number
def _month_name(item: Item) -> str:
    if not item.month:
        return ""
    return FRENCH_MONTHS[item.month - 1] if item.language == "fr" else str(item.month)
