"""Registry of the exporters. A new target: one module here, one line in EXPORTERS."""

from chine.exporters.base import Exporter
from chine.exporters.dvinyl import DVinylExporter

EXPORTERS: dict[str, type[Exporter]] = {cls.name: cls for cls in (DVinylExporter,)}

__all__ = ["EXPORTERS", "Exporter"]
