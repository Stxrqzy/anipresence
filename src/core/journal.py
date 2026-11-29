"""Validated private journal records shared by anime and reading details."""
import math

from .media import MediaKey, ReadingPosition
from .private_store import PrivateStore


class Journal:
    def __init__(self, path, account):
        self.store = PrivateStore(path, account)

    @staticmethod
    def key(media, unit):
        ReadingPosition(unit)
        return media.key + ":" + unit.strip()

    def get(self, media, unit=""):
        return self.store.get("journal", self.key(media, unit))

    def save(self, media, unit, note, tags, rating=None, bookmark=None, spoiler=True, expected=None):
        if not isinstance(media, MediaKey) or not isinstance(note, str) or len(note) > 20000:
            raise ValueError("Invalid journal entry")
        if rating is not None and (type(rating) not in (int, float) or not math.isfinite(rating) or not 0 <= rating <= 10):
            raise ValueError("Rating must be between 0 and 10")
        if bookmark is not None and (type(bookmark) not in (int, float) or not math.isfinite(bookmark) or not 0 <= bookmark <= 86400):
            raise ValueError("Bookmark must be a valid playback timestamp")
        if not isinstance(tags, list) or len(tags) > 20 or any(not isinstance(t, str) or len(t) > 60 for t in tags):
            raise ValueError("Use up to 20 short tags")
        body = {"media": media.key, "unit": unit, "note": note, "tags": list(dict.fromkeys(t.strip() for t in tags if t.strip())),
                "rating": rating, "bookmark": bookmark, "spoiler": bool(spoiler)}
        return self.store.put("journal", self.key(media, unit), body, expected=expected)
