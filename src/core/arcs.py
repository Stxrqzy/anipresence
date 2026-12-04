"""Shared TMDB story-arc service; legacy correction validation is backup-only."""
import copy
import json
import hashlib
import time
from .media_identity import media_id
from ..anime.tmdb_arcs import TMDBArcProvider

MAX_EPISODE = 100000


def validate(document):
    if not isinstance(document, dict) or document.get("schema") != 1:
        raise ValueError("Expected arc schema 1")
    if type(document.get("anilist_id")) is not int or document["anilist_id"] <= 0:
        raise ValueError("An explicit AniList anime ID is required")
    if document.get("numbering") != "anilist-entry":
        raise ValueError("Ranges must use this AniList entry's episode numbers")
    source = document.get("source")
    if not isinstance(source, dict) or any(not isinstance(source.get(k), str) or not source[k].strip()
                                          for k in ("url", "license", "attribution", "accessed")):
        raise ValueError("Source URL, license, attribution and access date are required")
    if len(json.dumps(document)) > 200000:
        raise ValueError("Arc document is too large")
    arcs = document.get("arcs")
    if not isinstance(arcs, list) or len(arcs) > 256:
        raise ValueError("Expected at most 256 arcs")
    used, ids = set(), set()
    for arc in arcs:
        if not isinstance(arc, dict):
            raise ValueError("Invalid arc")
        for field in ("id", "name", "saga"):
            if not isinstance(arc.get(field), str) or not 1 <= len(arc[field]) <= 160:
                raise ValueError(f"Invalid arc {field}")
        if arc["id"] in ids:
            raise ValueError("Duplicate arc ID")
        ids.add(arc["id"])
        ranges = arc.get("ranges")
        if not isinstance(ranges, list) or not 1 <= len(ranges) <= 32:
            raise ValueError("An arc requires 1–32 episode ranges")
        for pair in ranges:
            if (not isinstance(pair, list) or len(pair) != 2 or any(type(n) is not int for n in pair)
                    or not 1 <= pair[0] <= pair[1] <= MAX_EPISODE):
                raise ValueError("Invalid episode range")
            numbers = set(range(pair[0], pair[1]+1))
            if used & numbers:
                raise ValueError("Overlapping ranges would assign an episode twice")
            used.update(numbers)
    return copy.deepcopy(document)


def progress(numbers, state):
    watched = 0
    for n in numbers:
        row = state.get("episodes", {}).get(n, {})
        watched += bool(row.get("watched") or (n <= state.get("progress", 0) and row.get("fraction") is None))
    return watched


class ArcService:
    """Nonblocking facade over the existing artwork worker and persistent TMDB cache."""
    def __init__(self, artwork, config, provider=None):
        self.artwork, self.config = artwork, config
        self.provider = provider or TMDBArcProvider()

    @staticmethod
    def key(identity):
        return f"tmdb-arcs:v1:{identity}"

    @staticmethod
    def signature(entry):
        fields = ("episodes", "season_year", "start_date", "end_date", "media_status")
        return hashlib.sha256(json.dumps({k: entry.get(k) for k in fields}, sort_keys=True).encode()).hexdigest()

    def get(self, entry, *, refresh=False, request=True):
        identity = media_id(entry)
        if not identity:
            return None
        key = self.key(identity)
        with self.artwork.lock:
            cached = self.artwork.cache.get(key, {})
            value = cached.get("value") or {}
        # Details may know exact dates while a playback sample does not. Never
        # downgrade that evidence, or store private playback/progress in this cache.
        captured = dict(value.get("entry") or {})
        fields = ("title", "title_english", "aliases", "episodes", "episodes_total",
                  "season_year", "start_date", "end_date", "media_status", "cover", "banner_url", "anilist_cover")
        captured.update({k: copy.deepcopy(entry[k]) for k in fields if entry.get(k)})
        captured["anilist_id"] = identity
        captured["episodes"] = captured.get("episodes") or captured.get("episodes_total")
        signature = self.signature(captured)
        same = value.get("signature") == signature
        cfg = self.config
        airing = captured.get("media_status") in ("RELEASING", "NOT_YET_RELEASED")
        ttl = (max(1, min(168, cfg.tmdb_arc_airing_hours))*3600 if airing
               else max(1, min(90, cfg.tmdb_arc_completed_days))*86400)
        negative = max(1, min(168, cfg.tmdb_arc_negative_hours))*3600
        if request and self.artwork.credential and not self.artwork.closed:
            def load(client, show):
                return {"signature": signature, "entry": captured, "document": self.provider.fetch(client, show, captured)}
            # Changed mapping evidence is a new query, not reuse of the old result.
            if not same and value:
                with self.artwork.lock:
                    self.artwork.cache[key] = dict(cached, at=0)
            self.artwork.metadata(key, captured, load, ttl, negative_ttl=negative, force=refresh)
        doc = value.get("document") if same else None
        if doc:
            doc = copy.deepcopy(doc)
            doc["stale"] = bool(doc.get("stale") or time.time()-cached.get("at", 0) >= min(cached.get("ttl", ttl), ttl)
                                or cached.get("retry_at", 0) > time.time())
        return doc

    def cached(self, identity):
        with self.artwork.lock:
            value = (self.artwork.cache.get(self.key(identity), {}).get("value") or {}).get("document")
            return copy.deepcopy(value)

    def available(self, identity):
        return bool((self.cached(identity) or {}).get("arcs"))

    def resolve(self, identity, episode):
        doc = self.cached(identity) or {}
        matches = [a for a in doc.get("arcs", []) if episode in a["episode_numbers"]]
        return matches[0] if len(matches) == 1 else None

    def episodes(self, identity, arc_id):
        return next((a["episodes"] for a in (self.cached(identity) or {}).get("arcs", [])
                     if a["id"] == arc_id), [])

    def adjacent(self, identity, arc_id):
        arcs = (self.cached(identity) or {}).get("arcs", [])
        index = next((i for i, a in enumerate(arcs) if a["id"] == arc_id), None)
        if index is None:
            return None, None
        return (arcs[index-1] if index else None, arcs[index+1] if index+1 < len(arcs) else None)

    @staticmethod
    def completion(arc, state):
        watched = progress(arc["episode_numbers"], state)
        known, total = len(arc["episode_numbers"]), arc["source_count"]
        return {"watched": watched, "remaining": known-watched, "mapped_count": known,
                "unknown_count": total-known, "percentage": round(100*watched/total, 1) if known == total and total else None,
                "complete": bool(total and known == total and watched == total)}

    def summary(self, identity, episode, state):
        arcs = (self.cached(identity) or {}).get("arcs", [])
        return {"completed_arcs": sum(self.completion(a, state)["complete"] for a in arcs),
                "current": self.resolve(identity, episode),
                "arcs": {a["id"]: self.completion(a, state) for a in arcs}}

    def presence(self, entry, state):
        if not self.get(entry, request=False):
            return {}
        arc = self.resolve(media_id(entry), entry.get("episode"))
        if not arc:
            return {}
        ep = next(e for e in arc["episodes"] if e["anilist_episode"] == entry["episode"])
        stats = self.completion(arc, state)
        return {"arc_name": arc["name"], "arc_episode": ep["position"], "arc_total": arc["source_count"],
                "arc_progress": stats["percentage"], "arc_start": min(arc["episode_numbers"])}
