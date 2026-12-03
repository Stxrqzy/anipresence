"""Background coordinator for opt-in, foreground-only reading measurement."""
import time
import uuid
import math
import threading
from functools import wraps

from .media import MediaKey
from .reading import ReadingLibrary
from .reading_session import ReadingSession, ReaderSample
from ..browser.readers import ReaderRegistry


def locked(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return wrapped


class ReadingTracker:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.registry = ReaderRegistry()
        self.engine = ReadingSession()
        self.owner = None
        self.generation = None
        self.entries = []
        self.loaded = 0
        self.active = None
        self.last_sample = None
        self.chunk_start = 0
        self.chunk_seconds = 0
        self.chunk_id = ""

    @locked
    def flush(self):
        if self.active and self.engine.seconds > self.chunk_seconds:
            entry, position, _ = self.active
            seconds = self.engine.seconds-self.chunk_seconds
            ended = time.time()
            started = min(self.chunk_start, ended-seconds)
            ReadingLibrary(self.path, self.owner).store.record_session(
                self.chunk_id, MediaKey("MANGA", entry["anilist_id"]), position,
                started, ended, seconds)
            self.chunk_seconds = self.engine.seconds
            self.chunk_start = ended
            self.chunk_id = uuid.uuid4().hex

    @locked
    def reset(self):
        self.flush()
        self.engine = ReadingSession()
        self.active = None
        self.last_sample = None

    @locked
    def update(self, tabs, account, generation, enabled):
        now = time.monotonic()
        if (self.owner, self.generation) != (account, generation):
            self.reset()
            self.owner, self.generation = account, generation
            self.loaded = 0
        if not enabled:
            self.reset()
            return None
        if now-self.loaded > 30 or not self.loaded:
            library = ReadingLibrary(self.path, account)
            self.entries = [entry for entry in library.all_entries() if entry.get("url")]
            self.loaded = now
        candidates = []
        for key, payload in tabs:
            raw = payload.get("reading")
            if (not isinstance(raw, dict) or payload.get("visibility") != "visible"
                    or payload.get("focused") is not True):
                continue
            match = self.registry.detect(payload.get("url", ""), self.entries)
            if match:
                candidates.append((key, payload, raw, match))
        if len(candidates) != 1:
            self.reset()
            return None
        key, payload, raw, match = candidates[0]
        try:
            age = float(raw["interactionAge"])
            if not math.isfinite(age) or age > self.engine.IDLE_SECONDS or age < 0:
                self.reset(); return None
            stamp, document = raw["sample"], raw["document"]
            if type(stamp) is int:
                stamp = str(stamp)  # The bundled extension uses Date.now() sample IDs.
            if (not isinstance(stamp, str) or not 0 < len(stamp) <= 80
                    or not isinstance(document, str) or not 0 < len(document) <= 100):
                self.reset(); return None
            entry, position, source = match
            identity = f"{key}:{document}:{entry['anilist_id']}:{position.chapter}:{position.volume}"
            if identity != self.engine.session:
                self.reset()
                self.active = match
                self.chunk_start = time.time()
                self.chunk_seconds = 0
                self.chunk_id = uuid.uuid4().hex
            if stamp != self.last_sample:
                fraction = raw.get("fraction")
                fraction = float(fraction) if fraction is not None else None
                self.engine.sample(ReaderSample(identity, now, True, True, age, fraction))
                self.last_sample = stamp
            elif self.engine.previous and now-self.engine.previous.at > self.engine.MAX_GAP:
                self.reset()
                return None
            if time.time()-self.chunk_start >= 60:
                self.flush()
            return dict(self.engine.snapshot(), account=account, generation=generation, entry=entry, url=payload["url"], chapter=position.chapter,
                        volume=position.volume, source=source)
        except (ValueError, TypeError, KeyError):
            self.reset()
            return None
