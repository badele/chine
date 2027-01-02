from dataclasses import replace

import pytest

from chine.model import Category, Item
from chine.table import DEFAULT_FIELDS, filled_fields, parse_fields, render, tsv

ITEM = Item(
    source="discogs",
    source_id="972537",
    category=Category.MUSIC,
    title="Hou ! La Menteuse",
    creators=["Dorothée"],
    year=1984,
    media="vinyl",
    formats=["Vinyl", '7"', "45 RPM"],
    notes="line one\nline two",
)


def test_default_and_chosen_fields():
    assert parse_fields(None) == DEFAULT_FIELDS
    assert parse_fields(" key, title ,year") == ["key", "title", "year"]
    with pytest.raises(ValueError, match="unknown field"):
        parse_fields("title,nope")


# The rows of a rendered table, as lists of cells (the borders left out)
def cells_of(text: str) -> list[list[str]]:
    rows = [line.strip("│").split("│") for line in text.splitlines() if line.startswith("│")]
    return [[cell.strip() for cell in row] for row in rows]


def test_render_aligns_lists_and_keys():
    header, row = cells_of(render([ITEM], ["key", "title", "formats", "year"], width=200))
    assert header == ["KEY", "TITLE", "FORMATS", "YEAR"]
    assert row == ["discogs:972537", "Hou ! La Menteuse", 'Vinyl, 7", 45 RPM', "1984"]


def test_render_wraps_long_values_in_their_cell():
    text = render([ITEM], ["title", "notes"], width=24)
    assert all(len(line) <= 24 for line in text.splitlines())
    assert "line one" in text and "line two" in text and "…" not in text


def test_render_one_line_cuts_long_values():
    text = render([ITEM], ["title", "notes"], one_line=True, width=24)
    assert all(len(line) <= 24 for line in text.splitlines())
    assert "…" in text
    assert len(cells_of(text)) == 2  # the header and one row: the newline of the notes does not break it


def test_render_shows_brackets_as_text():
    assert "[Single]" in render([replace(ITEM, title="[Single]")], ["title"], width=80)


def test_render_uses_the_whole_width():
    long_notes = replace(ITEM, notes="x" * 100)
    assert "x" * 100 in render([long_notes], ["title", "notes"], width=200)


def test_one_key_of_extra():
    issue = replace(ITEM, extra={"cover_title": "La pilule qui dope la mémoire", "next": "g/2"})
    assert parse_fields("title,extra.cover_title") == ["title", "extra.cover_title"]
    assert cells_of(render([issue], ["extra.cover_title"], width=80))[1] == ["La pilule qui dope la mémoire"]
    assert filled_fields([issue])[-2:] == ["extra.cover_title", "extra.next"]


def test_all_fields_leaves_the_empty_ones_out():
    names = filled_fields([ITEM])
    assert names[:2] == ["key", "source"]
    assert {"creators", "formats", "notes"} <= set(names)
    assert not {"barcode", "tracklist", "extra", "partial"} & set(names)


def test_tsv_is_headed_by_the_field_names():
    import csv
    import io

    issue = replace(ITEM, extra={"cover_title": "La pilule"})
    text = tsv([issue], ["key", "formats", "notes", "extra.cover_title"])
    [row] = csv.DictReader(io.StringIO(text), delimiter="\t")
    assert row == {
        "key": "discogs:972537",
        "formats": 'Vinyl, 7", 45 RPM',
        "notes": "line one\nline two",  # quoted: still one row
        "extra.cover_title": "La pilule",
    }
