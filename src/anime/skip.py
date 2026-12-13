"""On-demand AniSkip intervals, joined by AniList's explicit MAL identity."""
import threading
import time
from collections import OrderedDict
from dataclasses import asdict
import requests

from .anilist import AniListClient
from .. import __version__
from ..core.media import MediaKey, Source, SkipInterval


def load_intervals(identity, episode, duration):
    media = MediaKey("ANIME", identity)
    if type(episode) is not int or episode < 1 or not 60 <= duration <= 14400:
        return []
    client = AniListClient()
    try:
        raw = client._query("query($id:Int){Media(id:$id,type:ANIME){id idMal episodes}}", {"id": identity}).get("Media") or {}
    finally:
        client._session.close()
    mal = raw.get("idMal")
    if raw.get("id") != identity or type(mal) is not int or mal <= 0 or raw.get("episodes") and episode > raw["episodes"]:
        return []
    url = f"https://api.aniskip.com/v2/skip-times/{mal}/{episode}"
    with requests.get(url, params=[("types[]", kind) for kind in ("op", "ed", "recap")]
                      + [("episodeLength", duration)], headers={"User-Agent": f"AniPresence/{__version__} (desktop companion)"},
                      timeout=(5, 10), stream=True) as response:
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_content(8192):
            content.extend(chunk)
            if len(content) > 100_000:
                raise ValueError("AniSkip response is too large")
        import json
        payload = json.loads(content)
    result = []
    for row in (payload.get("results") or [])[:20]:
        try:
            interval = SkipInterval(media, episode, float(row["interval"]["startTime"]),
                                    float(row["interval"]["endTime"]), float(row["episodeLength"]),
                                    row["skipType"], Source("AniSkip", url, time.time(), "community"))
            # Broad/incorrect intervals cannot become whole-episode skipping.
            if interval.applicable(media, episode, duration) and interval.end-interval.start <= min(300, duration*.4):
                result.append({"start": interval.start, "end": interval.end, "duration": interval.duration,
                               "category": interval.category, "source": url, "id": str(row.get("skipId") or "")[:80]})
        except (KeyError, TypeError, ValueError):
            continue
    return result


class SkipService:
    """One running query, one newest pending query; cache misses too."""
    def __init__(self):
        self.lock = threading.Lock()
        self.cache = OrderedDict()
        self.running = False
        self.pending = None
        self.closed = False

    def get(self, identity, episode, duration):
        key = (identity, episode, round(duration, 1))
        with self.lock:
            if self.closed:
                return []
            cached = self.cache.get(key)
            if cached and time.monotonic()-cached[0] < (86400 if cached[1] else 600):
                self.cache.move_to_end(key)
                return list(cached[1])
            self.pending = key
            if not self.running:
                self.running = True
                threading.Thread(target=self._run, daemon=True, name="skip-metadata").start()
        return []

    def _run(self):
        while True:
            with self.lock:
                key, self.pending = self.pending, None
                if key is None or self.closed:
                    self.running = False
                    return
                cached = self.cache.get(key)
                if cached and time.monotonic()-cached[0] < 600:
                    continue
            try:
                values = load_intervals(*key)
            except Exception:
                values = []
            with self.lock:
                self.cache[key] = (time.monotonic(), values)
                while len(self.cache) > 128:
                    self.cache.popitem(last=False)

    def close(self):
        with self.lock:
            self.closed = True; self.pending = None
