"""Items as a text table, for `chine show` and the fetch commands, or as TSV (`show --tsv`)."""

from __future__ import annotations

import csv
import io
import shutil
from dataclasses import fields as dataclass_fields

from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from chine.model import Item

DEFAULT_FIELDS = ["title", "creators", "year", "media", "formats", "country", "barcode"]
PSEUDO_FIELDS = ["key"]  # computed: "source:id"
EXTRA = "extra."  # extra.cover_title: one key of Item.extra
FIELDS = PSEUDO_FIELDS + [f.name for f in dataclass_fields(Item)]


def parse_fields(value: str | None, default: list[str] = DEFAULT_FIELDS) -> list[str]:
    """--fields title,creators,extra.cover_title -> the list, checked against the Item fields."""
    if not value:
        return list(default)
    names = [n.strip() for n in value.split(",") if n.strip()]
    unknown = [n for n in names if n not in FIELDS and not n.startswith(EXTRA)]
    if unknown:
        raise ValueError(f"unknown field(s) {', '.join(unknown)}; fields: {', '.join(FIELDS)}")
    return names


def filled_fields(items: list[Item]) -> list[str]:
    """--fields all: the fields at least one of these items fills, empty columns left out, and
    one column per key of Item.extra."""
    extra_keys = dict.fromkeys(key for item in items for key in item.extra)
    names = [name for name in FIELDS if name != "extra"] + [EXTRA + key for key in extra_keys]
    return [name for name in names if any(cell(item, name) for item in items)]


def cell(item: Item, name: str) -> str:
    if name == "key":
        value = item.key
    elif name.startswith(EXTRA):
        value = item.extra.get(name.removeprefix(EXTRA))
    else:
        value = getattr(item, name)
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    if isinstance(value, dict):
        return ", ".join(f"{k}={v}" for k, v in value.items())
    if isinstance(value, bool):
        return "yes" if value else ""
    return str(value).strip()


def render(items: list[Item], names: list[str], one_line: bool = False, width: int | None = None) -> str:
    """Columns fitting the terminal: long values wrap in their cell, or are cut with … (one_line)."""
    table = Table(box=box.ROUNDED, show_lines=not one_line)  # a line between items when they wrap
    for name in names:
        table.add_column(name.upper(), overflow="fold")
    for item in items:
        table.add_row(*(_cell_text(cell(item, name), one_line) for name in names))
    console = Console(file=io.StringIO(), width=width or shutil.get_terminal_size((160, 20)).columns)
    console.print(table)
    return "\n".join(line.rstrip() for line in console.file.getvalue().splitlines())


# Text, not str: brackets are not rich markup. A one-line cell is cut at the column width; the
# column itself stays wrappable, so rich narrows the widest columns first.
def _cell_text(value: str, one_line: bool) -> Text:
    if one_line:
        return Text(" ".join(value.split()), no_wrap=True, overflow="ellipsis")
    return Text(value)


def tsv(items: list[Item], names: list[str]) -> str:
    """Tab-separated values, headed by the field names: a value on several lines is quoted."""
    text = io.StringIO()
    writer = csv.writer(text, delimiter="\t", lineterminator="\n")
    writer.writerow(names)
    writer.writerows([cell(item, name) for name in names] for item in items)
    return text.getvalue()
