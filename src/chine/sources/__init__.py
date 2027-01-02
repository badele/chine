"""Registry of the sources. A new source: one module here, one line in SOURCES."""

from chine.sources.base import Source, SourceError
from chine.sources.discogs import Discogs
from chine.sources.sciencevie import ScienceVie

SOURCES: dict[str, type[Source]] = {cls.name: cls for cls in (Discogs, ScienceVie)}

__all__ = ["SOURCES", "Source", "SourceError"]
