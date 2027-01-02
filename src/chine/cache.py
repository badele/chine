"""Local store of the fetched items: one JSON file per source, fetch once, export many times.

    <cache dir>/discogs.json      {"discogs:1234": {"source": "discogs", "title": ..., "fetched_at": ...}, ...}
    <cache dir>/sciencevie.json

Readable and editable by hand (fix a year or an artist before an export), versionable
with git, and one source starts again from scratch by deleting its file. Each file is
written whole at each save, atomically (temporary file then rename); two chine runs on
two different sources never write the same file.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from chine.model import Category, Item


def default_dir() -> Path:
    if env := os.environ.get("CHINE_CACHE"):
        return Path(env)
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "chine"


class Cache:
    def __init__(self, path: Path | str | None = None):
        self.dir = Path(path) if path else default_dir()
        if self.dir.suffix == ".json":
            raise ValueError(f"the cache is a folder (one file per source), not {self.dir.name}")
        self._data: dict[str, dict[str, dict[str, Any]]] = {}  # source -> entries, loaded on use

    # One file per source

    def _file(self, source: str) -> Path:
        if not source or "/" in source or source.startswith("."):
            raise ValueError(f"invalid source name {source!r}")
        return self.dir / f"{source}.json"

    def _load(self, source: str) -> dict[str, dict[str, Any]]:
        if source not in self._data:
            path = self._file(source)
            self._data[source] = json.loads(path.read_text("utf-8") or "{}") if path.exists() else {}
        return self._data[source]

    def _write(self, source: str) -> None:
        path = self._file(source)
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self._data[source], ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def sources(self) -> list[str]:
        on_disk = {p.stem for p in self.dir.glob("*.json")} if self.dir.is_dir() else set()
        return sorted(on_disk | set(self._data))

    # Interface used by the rest of chine

    def save(self, items: list[Item]) -> int:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        touched = set()
        for item in items:
            self._load(item.source)[item.key] = {**item.to_dict(), "fetched_at": now}
            touched.add(item.source)
        for source in touched:
            self._write(source)
        return len(items)

    def get(self, key: str) -> Item | None:
        entry = self._load(key.split(":", 1)[0]).get(key)
        return Item.from_dict(entry) if entry else None

    def items(self, source: str | None = None, category: Category | None = None) -> Iterator[Item]:
        entries = [e for s in ([source] if source else self.sources()) for e in self._load(s).values()]
        for entry in sorted(entries, key=lambda e: (e.get("title") or "").lower()):
            if category and entry.get("category") != str(category):
                continue
            yield Item.from_dict(entry)

    def delete(self, key: str) -> bool:
        source = key.split(":", 1)[0]
        if self._load(source).pop(key, None) is None:
            return False
        self._write(source)
        return True
