"""Conservative active-time measurement, independent of any reader site's DOM.

Completion is a suggestion until explicitly confirmed. No progress or duration
is inferred from scrolling alone. Call with monotonic timestamps.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class ReaderSample:
    session: str
    at: float
    visible: bool
    focused: bool
    interaction_age: float
    fraction: float | None = None


class ReadingSession:
    IDLE_SECONDS = 90
    MAX_GAP = 15
    MIN_COMPLETION_SECONDS = 60

    def __init__(self):
        self.session = ""
        self.seconds = 0.0
        self.previous = None
        self.positions = set()

    def sample(self, sample):
        if (not sample.session or not math.isfinite(sample.at)
                or not math.isfinite(sample.interaction_age) or sample.interaction_age < 0):
            return self.snapshot()
        if sample.session != self.session:
            self.session = sample.session
            self.seconds = 0.0
            self.previous = None
            self.positions.clear()
        previous = self.previous
        if previous and sample.at <= previous.at:
            return self.snapshot()
        active = self._active(sample)
        if previous and active and self._active(previous):
            elapsed = sample.at-previous.at
            if elapsed <= self.MAX_GAP:
                self.seconds += elapsed
        if active and sample.fraction is not None and math.isfinite(sample.fraction) and 0 <= sample.fraction <= 1:
            self.positions.add(min(9, int(sample.fraction*10)))
        self.previous = sample
        return self.snapshot()

    def _active(self, sample):
        return sample.visible and sample.focused and sample.interaction_age <= self.IDLE_SECONDS

    def snapshot(self):
        return {"session": self.session, "seconds": self.seconds,
                "completion_suggested": self.seconds >= self.MIN_COMPLETION_SECONDS
                and 0 in self.positions and 9 in self.positions and len(self.positions) >= 5}
