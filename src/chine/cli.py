"""Command line, in three steps: fetch into the local cache, show it, export it.

chine fetch discogs collection <user>          # a whole collection (full items)
chine fetch discogs item 972537                # items by id
chine fetch discogs barcode 3259130002563      # items by barcode / ISBN
chine fetch sciencevie collection 1913-1920/0001   # the issues of a group, from this one
chine show                                     # the cache as a table
chine export dvinyl -o collection.tsv          # the cache -> a collection manager
"""

from __future__ import annotations

import argparse
import logging
import sys
from itertools import batched
from pathlib import Path

import httpx

from chine import __version__
from chine.cache import Cache
from chine.collect import complete
from chine.exporters import EXPORTERS
from chine.fetch import HttpClient
from chine.model import Category, Item
from chine.sources import SOURCES, Source, SourceError
from chine.sources.base import IDENTITY_FIELDS
from chine.table import FIELDS, filled_fields, parse_fields, render, tsv


def _source(name: str, http: HttpClient) -> Source:
    if name not in SOURCES:
        raise SourceError(f"unknown source {name!r}, see: chine sources")
    return SOURCES[name](http)


def _table(items: list[Item], fields: str | None, one_line: bool = False, as_tsv: bool = False) -> None:
    if items:
        names = filled_fields(items) if fields == "all" else parse_fields(fields)
        print(tsv(items, names) if as_tsv else render(items, names, one_line=one_line), end="" if as_tsv else "\n")
    print(f"{len(items)} item(s)", file=sys.stderr)


# One line per item on stderr: "fetch | Science et Vie n° 1", "skip  | ..." when taken from the cache
def _print_status(item: Item, state: str) -> None:
    print(f"{state:5} | {item.title}", file=sys.stderr)


def _read_codes(values: list[str], file: str | None) -> list[str]:
    codes = list(values)
    if file:
        text = sys.stdin.read() if file == "-" else Path(file).read_text("utf-8")
        codes += [line.split("#")[0].strip() for line in text.splitlines()]
    return [c for c in codes if c]


def cmd_sources(args, http, cache) -> int:
    for name, cls in SOURCES.items():
        env = f"  (env: {', '.join(cls.env)})" if cls.env else ""
        print(f"{name:14} {'/'.join(cls.categories):8} {cls.description}{env}")
    return 0


def cmd_fields(args, http, cache) -> int:
    """The Item fields each source fills (x), the names `--fields` takes."""
    fields = [field for field in FIELDS if field != "partial"]  # internal: a summary to complete
    columns = [[name, *(_field_mark(cls, field) for field in fields)] for name, cls in SOURCES.items()]
    table = [["FIELD", *fields], *columns]
    widths = [max(len(cell) for cell in column) for column in table]
    for row in zip(*table, strict=True):
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip())
    return 0


# "x" when the source fills this field; for extra, the keys it fills
def _field_mark(source: type[Source], field: str) -> str:
    if field == "extra":
        return ", ".join(source.extra_keys)
    return "x" if field in ("key", *IDENTITY_FIELDS, *source.fields) else ""


def cmd_exporters(args, http, cache) -> int:
    for name, cls in EXPORTERS.items():
        print(f"{name:14} {cls.description}")
    return 0


def cmd_fetch_item(args, http, cache) -> int:
    """The full item of each id, from the cache when it is there (unless --refresh)."""
    source = _source(args.source, http)
    items = []
    for source_id in args.ids:
        cached = _cached_item(source, source_id, cache, args.refresh)
        item = cached or source.get_item(source_id)
        _print_status(item, "skip" if cached else "fetch")
        items.append(item)
    cache.save(items)
    _table(items, None)
    return 0


# The cached item of this id, found by its key: an id written otherwise (a URL...) is fetched again
def _cached_item(source: Source, source_id: str, cache: Cache, refresh: bool) -> Item | None:
    item = None if refresh else cache.get(f"{source.name}:{source_id}")
    return item if item and not item.partial else None


def cmd_fetch_barcode(args, http, cache) -> int:
    """Look each code up, keep the first match (all with --all), fetch the full items."""
    source = _source(args.source, http)
    saved, missing = [], []
    for code in _read_codes(args.codes, args.file):
        matches = source.lookup_barcode(code)
        if not matches:
            missing.append(code)
            continue
        saved += list(complete(source, matches if args.all else matches[:1], cache, on_item=_print_status))
    cache.save(saved)
    _table(saved, None)
    for code in missing:
        print(f"not found: {code}", file=sys.stderr)
    return 1 if missing else 0


def cmd_fetch_collection(args, http, cache) -> int:
    """The items of a collection, completed with get_item() when the listing gives summaries."""
    source = _source(args.source, http)
    if args.source == "sciencevie":  # full items, already looked up in the cache
        cache_to_reuse = None if args.refresh else cache
        items = source.get_collection(
            args.name, all_groups=args.all_groups, cache=cache_to_reuse, on_item=_print_status
        )
    elif args.all_groups:
        raise SourceError("--all-groups is for sciencevie only")
    elif args.summary:
        items = source.get_collection(args.name)
    else:
        items = complete(source, source.get_collection(args.name), cache, refresh=args.refresh, on_item=_print_status)
    saved = 0
    for batch in batched(items, 25):  # saved as it goes: an interruption loses at most 25 items
        cache.save(list(batch))
        saved += len(batch)
    print(f"{saved} item(s) of {args.name} saved from {args.source}", file=sys.stderr)
    return 0


def cmd_show(args, http, cache) -> int:
    """The cached items as a table, default fields or --fields."""
    items = list(cache.items(args.source, Category(args.category) if args.category else None))
    _table(items, args.fields, one_line=args.one_line, as_tsv=args.tsv)
    return 0


def cmd_export(args, http, cache) -> int:
    exporter = EXPORTERS[args.exporter]()
    items = list(cache.items(args.source, Category(args.category) if args.category else None))
    if not items:
        print("nothing to export: fetch items first (chine fetch ...)", file=sys.stderr)
        return 1
    output = Path(args.output or f"chine-{args.exporter}{exporter.extension}")
    paths = exporter.export(items, output)
    for path in paths:
        print(f"written: {path}", file=sys.stderr)
    print(f"{len(items)} item(s) exported", file=sys.stderr)
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="chine", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"chine {__version__}")
    p.add_argument(
        "--cache", help="cache folder, one JSON file per source (default: $CHINE_CACHE or ~/.local/share/chine)"
    )
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)
    categories = [str(category) for category in Category]

    sub.add_parser("sources", help="list the sources").set_defaults(run=cmd_sources)
    sub.add_parser("fields", help="list the fields each source fills").set_defaults(run=cmd_fields)
    sub.add_parser("exporters", help="list the exporters").set_defaults(run=cmd_exporters)

    fields_help = (
        "comma-separated fields (default: title,creators,year,media,formats,country,barcode),"
        " extra.<key> for one key of extra (extra.cover_title), or all: every field filled, see chine fields"
    )

    # Step 1: fetch into the cache
    f = sub.add_parser("fetch", help="1. fetch items from a source into the cache")
    f.add_argument("source", help="see: chine sources")
    fsub = f.add_subparsers(dest="what", required=True)
    s = fsub.add_parser("collection", help="a whole collection: a Discogs user, Science & Vie issues")
    s.add_argument("name", help="discogs: a user; sciencevie: the first issue (1913-1920/0001 or its page URL)")
    s.add_argument("--summary", action="store_true", help="only the listing: fast, but no barcode, tracklist...")
    s.add_argument("--refresh", action="store_true", help="fetch the items again, even if cached")
    s.add_argument("--all-groups", action="store_true", help="sciencevie: continue into the following groups")
    s.set_defaults(run=cmd_fetch_collection)
    s = fsub.add_parser("item", help="items by their id in the source")
    s.add_argument("ids", nargs="+")
    s.add_argument("--refresh", action="store_true", help="fetch the items again, even if cached")
    s.set_defaults(run=cmd_fetch_item)
    s = fsub.add_parser("barcode", help="items by barcode / ISBN (args, or --file, '-' for stdin)")
    s.add_argument("codes", nargs="*")
    s.add_argument("--file", help="one code per line, # comments allowed")
    s.add_argument("--all", action="store_true", help="keep every match of a code, not only the first")
    s.set_defaults(run=cmd_fetch_barcode)

    # Step 2: show the cache
    s = sub.add_parser("show", help="2. show the cached items as a table")
    s.add_argument("--source", help="only the items of this source")
    s.add_argument("--category", choices=categories)
    s.add_argument("--fields", help=fields_help)
    s.add_argument("--one-line", action="store_true", help="one line per item: long values cut with …")
    s.add_argument("--tsv", action="store_true", help="tab-separated values on stdout, for a file or a spreadsheet")
    s.set_defaults(run=cmd_show)

    s = sub.add_parser("export", help="3. export the cached items for a collection manager")
    s.add_argument("exporter", choices=list(EXPORTERS))
    s.add_argument("-o", "--output", help="output file (default: chine-<exporter>.<ext>)")
    s.add_argument("--source", help="only the items of this source")
    s.add_argument("--category", choices=categories)
    s.set_defaults(run=cmd_export)

    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s")
    http = HttpClient()
    cache = Cache(args.cache)
    try:
        return args.run(args, http, cache)
    except (SourceError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except httpx.HTTPStatusError as exc:
        print(f"error: {exc.request.url.host} answered {exc.response.status_code}", file=sys.stderr)
        return 4
    except httpx.HTTPError as exc:
        print(f"error: network: {exc}", file=sys.stderr)
        return 4
    finally:
        http.close()
