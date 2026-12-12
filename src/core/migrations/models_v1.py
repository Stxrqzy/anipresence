"""Frozen mixed-media types used only to validate/recover pre-4.0 data."""
import re
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class MediaKind(str, Enum):
    ANIME = "ANIME"
    MANGA = "MANGA"


@dataclass(frozen=True)
class MediaKey:
    kind: MediaKind
    anilist_id: int

    def __post_init__(self):
        object.__setattr__(self, "kind", MediaKind(self.kind))
        if type(self.anilist_id) is not int or not 0 < self.anilist_id < 2**31:
            raise ValueError("A positive legacy AniList ID is required")

    @property
    def key(self):
        return f"anilist:{self.kind.value}:{self.anilist_id}"

    @classmethod
    def parse(cls, value):
        if not isinstance(value, str):
            raise ValueError("Invalid legacy media identity")
        provider, kind, identity = value.split(":")
        if provider != "anilist":
            raise ValueError("Unsupported legacy identity provider")
        return cls(MediaKind(kind), int(identity))


@dataclass(frozen=True)
class ReadingPosition:
    chapter: str = ""
    volume: str = ""

    def __post_init__(self):
        for name in ("chapter", "volume"):
            value = getattr(self, name)
            if not isinstance(value, str) or len(value) > 80 or any(ord(c) < 32 for c in value):
                raise ValueError("Invalid legacy position")
            object.__setattr__(self, name, value.strip())

    @property
    def chapter_number(self):
        if re.fullmatch(r"\d{1,7}(?:\.\d{1,6})?", self.chapter):
            return Decimal(self.chapter)
        return None
