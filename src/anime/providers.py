"""Source capability contract. Unknown metadata is explicit, never inferred."""
from dataclasses import dataclass
from typing import Protocol

from ..core.media import MediaKey, Source


@dataclass(frozen=True)
class ProviderResult:
    value: object = None
    source: Source | None = None
    unavailable: str = ""


class DetailProvider(Protocol):
    name: str
    capabilities: frozenset[str]

    def fetch(self, media: MediaKey, capability: str) -> ProviderResult:
        """Called by a bounded background worker, never from widget paint code."""
        ...
