"""Shared source-link validation, independent of media type or account services."""
from urllib.parse import urlsplit


def safe_source_url(url):
    try:
        parsed = urlsplit(url)
        return (parsed.scheme in {"http", "https"} and bool(parsed.hostname)
                and not parsed.username and not parsed.password and len(url) <= 2000)
    except (TypeError, ValueError):
        return False
