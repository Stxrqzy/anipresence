"""Anime identities and bounded episode/special labels."""
from dataclasses import dataclass
from enum import Enum


class MediaKind(str, Enum):
    ANIME = "ANIME"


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


def unit_label(value):
    """Lossless bounded episode/special label; empty denotes the whole title."""
    if not isinstance(value, str) or len(value) > 80 or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid position label")
    return value.strip()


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
