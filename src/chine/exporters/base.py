"""Contract of an exporter: turn `Item`s into what a collection manager imports."""

from __future__ import annotations

import csv
from abc import ABC, abstractmethod
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from chine.model import Item


class Exporter(ABC):
    name: str = ""
    description: str = ""
    extension: str = ".csv"

    @abstractmethod
    def export(self, items: Iterable[Item], output: Path, **options: Any) -> list[Path]:
        """Write the items; return the files written (or an empty list for a push to an API)."""


def join(values: Iterable[Any], sep: str = ", ") -> str:
    return sep.join(str(v) for v in values if v not in (None, ""))


def write_csv(path: Path, columns: list[str], rows: Iterable[dict[str, Any]], delimiter: str = ",") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", delimiter=delimiter)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "" if v is None else v for k, v in row.items()})
    return path
