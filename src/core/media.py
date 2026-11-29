"""Typed identities for new cross-media features; legacy anime records stay valid."""
import re
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class MediaKind(str, Enum):
    ANIME = "ANIME"
    MANGA = "MANGA"  # AniList also models manhwa, manhua and novels as MANGA.


@dataclass(frozen=True)
class MediaKey:
    kind: MediaKind
    anilist_id: int

    def __post_init__(self):
        object.__setattr__(self, "kind", MediaKind(self.kind))
        if type(self.anilist_id) is not int or not 0 < self.anilist_id < 2**31:
            raise ValueError("A positive AniList ID is required")

    @property
    def key(self):
        return f"anilist:{self.kind.value}:{self.anilist_id}"

    @classmethod
    def parse(cls, value):
        provider, kind, identity = value.split(":")
        if provider != "anilist":
            raise ValueError("Unsupported identity provider")
        return cls(MediaKind(kind), int(identity))


@dataclass(frozen=True)
class ReadingPosition:
    """Lossless chapter/volume labels; special chapters have no invented ordinal."""
    chapter: str = ""
    volume: str = ""

    def __post_init__(self):
        for field in ("chapter", "volume"):
            value = getattr(self, field)
            if not isinstance(value, str) or len(value) > 80 or any(ord(c) < 32 for c in value):
                raise ValueError("Invalid reading position")
            object.__setattr__(self, field, value.strip())

    @staticmethod
    def integer_progress(label):
        # Decimal/special chapter completions stay local: 10.5 is not chapter 11.
        if re.fullmatch(r"\d{1,7}", label):
            return int(label)
        return None

    @property
    def chapter_number(self):
        if re.fullmatch(r"\d{1,7}(?:\.\d{1,6})?", self.chapter):
            return Decimal(self.chapter)
        return None


@dataclass(frozen=True)
class Source:
    provider: str
    url: str
    fetched_at: float
    confidence: str = "provider"


@dataclass(frozen=True)
class SkipInterval:
    media: MediaKey
    episode: int
    start: float
    end: float
    duration: float
    category: str
    source: Source

    def applicable(self, media, episode, duration):
        import math
        values = (self.start, self.end, self.duration, duration)
        return (self.media == media and self.media.kind == MediaKind.ANIME
                and type(episode) is int and episode == self.episode and episode > 0
                and self.category in {"op", "ed", "recap", "mixed-op", "mixed-ed"}
                and all(isinstance(v, (int, float)) and math.isfinite(v) for v in values)
                and 0 <= self.start < self.end <= self.duration
                and duration > 0 and abs(duration-self.duration) <= 2)
