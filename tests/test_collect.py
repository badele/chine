"""The collection fetcher calls the item fetcher for each summary, and reuses the cache."""

from dataclasses import replace

import httpx
import pytest

from chine.cache import Cache
from chine.collect import complete
from chine.fetch import HttpClient
from chine.model import Category, Item
from chine.sources.base import Source, SourceError


def summary(n: int) -> Item:
    return Item(source="fake", source_id=str(n), category=Category.MUSIC, title=f"t{n}", partial=True,
                extra={"added_at": f"2026-12-0{n}"})  # fmt: skip


class Fake(Source):
    name = "fake"

    def __init__(self, fail: set[str] = frozenset()):
        super().__init__(HttpClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))))
        self.calls: list[str] = []
        self.fail = fail

    def get_item(self, source_id):
        self.calls.append(source_id)
        if source_id in self.fail:
            raise SourceError("gone")
        return Item(source="fake", source_id=source_id, category=Category.MUSIC, title=f"t{source_id}",
                    barcode=f"00{source_id}", extra={"rating": "5"})  # fmt: skip


def test_summaries_become_full_items_with_listing_extras():
    source = Fake()
    items = list(complete(source, [summary(1), summary(2)]))
    assert source.calls == ["1", "2"]
    assert [i.partial for i in items] == [False, False]
    assert items[0].barcode == "001"
    assert items[0].extra == {"added_at": "2026-12-01", "rating": "5"}  # listing + full item


def test_cached_full_items_are_not_fetched_again(tmp_path):
    cache = Cache(tmp_path)
    cache.save([replace(summary(1), partial=False, barcode="cached")])  # complete in the cache
    cache.save([summary(2)])  # only a summary in the cache
    source, seen = Fake(), []
    items = list(complete(source, [summary(1), summary(2)], cache, on_item=lambda i, how: seen.append(how)))
    assert source.calls == ["2"]
    assert seen == ["skip", "fetch"]
    assert items[0].barcode == "cached"

    source = Fake()
    list(complete(source, [summary(1)], cache, refresh=True))
    assert source.calls == ["1"]


def test_a_failed_get_keeps_the_summary():
    seen = []
    items = list(complete(Fake(fail={"2"}), [summary(1), summary(2)], on_item=lambda i, how: seen.append(how)))
    assert seen == ["fetch", "fail"]
    assert items[1].partial and items[1].title == "t2"


def test_full_items_pass_through():
    source = Fake()
    full = replace(summary(1), partial=False)
    assert list(complete(source, [full])) == [full]
    assert source.calls == []


def test_fetch_item_takes_the_cached_item_without_a_request(tmp_path, capsys, monkeypatch):
    from chine import cli

    issue = Item(source="sciencevie", source_id="1913-1920/0001", category=Category.MAGAZINE, title="cached")
    Cache(tmp_path).save([issue])
    monkeypatch.setattr(HttpClient, "request", lambda *args, **kwargs: pytest.fail("no request expected"))
    assert cli.main(["--cache", str(tmp_path), "fetch", "sciencevie", "item", "1913-1920/0001"]) == 0
    output = capsys.readouterr()
    assert "cached" in output.out
    assert "skip  | cached" in output.err
