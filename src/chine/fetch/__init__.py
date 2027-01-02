"""Network layer: a polite HTTP client (interval per host, announced quotas, retries)."""

from chine.fetch.http import HttpClient

__all__ = ["HttpClient"]
