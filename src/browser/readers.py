"""Modular reader recognition using explicitly saved title-to-reader associations.

Unrecognised pages are never guessed from images or an arbitrary document title.
"""
import re
from urllib.parse import urlsplit, urlunsplit

from ..core.media import ReadingPosition
from ..core.reading import safe_reading_url

CHAPTER_PATH = re.compile(r"^(.*?/(?:chapter|chapters|ch)[/-])(\d+(?:\.\d+)?)(/?)$", re.I)


def reader_url(url):
    if not safe_reading_url(url):
        return ""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, parts.query, ""))


class SavedPageReader:
    name = "Saved reader page"

    def detect(self, url, entry):
        if reader_url(url) and reader_url(url) == reader_url(entry.get("url", "")):
            return ReadingPosition(str(entry.get("chapter") or ""), str(entry.get("volume") or ""))


class ChapterPathReader:
    name = "Associated chapter reader"

    def detect(self, url, entry):
        saved = reader_url(entry.get("url", ""))
        current = reader_url(url)
        if not saved or not current:
            return None
        a, b = urlsplit(saved), urlsplit(current)
        if (a.scheme, a.netloc, a.query) != (b.scheme, b.netloc, b.query):
            return None
        old, new = CHAPTER_PATH.fullmatch(a.path), CHAPTER_PATH.fullmatch(b.path)
        if old and new and old.group(1) == new.group(1):
            # A volume from an earlier URL need not apply to this chapter.
            return ReadingPosition(new.group(2))


class ReaderRegistry:
    """Index immutable library snapshots; replace the list after association edits."""

    def __init__(self):
        self.integration_runtime = None
        self.adapters = (ChapterPathReader(), SavedPageReader())
        self._entries = None
        self._length = 0
        self._index = {}

    @staticmethod
    def association_key(url):
        normalized = reader_url(url)
        if not normalized:
            return None
        parts = urlsplit(normalized)
        chapter = CHAPTER_PATH.fullmatch(parts.path)
        return ("chapter", parts.scheme, parts.netloc, parts.query, chapter.group(1)) if chapter else ("page", normalized)

    def detect(self, url, entries):
        candidates = entries
        if not self.integration_runtime and all(type(adapter) in (ChapterPathReader, SavedPageReader) for adapter in self.adapters):
            if entries is not self._entries or len(entries) != self._length:
                self._index = {}
                for entry in entries:
                    key = self.association_key(entry.get("url", ""))
                    if key is not None:
                        self._index.setdefault(key, []).append(entry)
                self._entries, self._length = entries, len(entries)
            candidates = self._index.get(self.association_key(url), ())
        matches = []
        for entry in candidates:
            if self.integration_runtime:
                try: position = self.integration_runtime.reading(url, entry)
                except (ValueError, TypeError): position = None
                if position is not None:
                    matches.append((entry, position, "Reviewed reading integration"))
                    continue
            for adapter in self.adapters:
                position = adapter.detect(url, entry)
                if position is not None:
                    matches.append((entry, position, adapter.name))
                    break
        # Conflicting user associations require a correction, not a best guess.
        return matches[0] if len(matches) == 1 else None
