"""Bounded relation-graph discovery and deterministic release/story ordering."""
import copy
import threading
import time
from .anilist import AniListClient
from .details import entry_from_media

RELATIONS = {"PREQUEL", "SEQUEL", "PARENT", "SIDE_STORY", "SPIN_OFF", "ALTERNATIVE", "SUMMARY", "COMPILATION"}
FIELDS = """id type isAdult title { english romaji native } coverImage { large }
episodes format seasonYear startDate { year month day }"""
_cache = {}
_lock = threading.Lock()


def release_key(entry):
    date = entry.get("start_date") or {}
    return (date.get("year") or entry.get("season_year") or 9999, date.get("month") or 12,
            date.get("day") or 31, entry.get("anilist_id") or 0)


def story_order(nodes, edges):
    """Prequel-before-sequel ordering; date order breaks ties and relation cycles."""
    outgoing = {key: set() for key in nodes}
    incoming = {key: 0 for key in nodes}
    for source, target, relation in edges:
        if relation not in ("PREQUEL", "SEQUEL") or source not in nodes or target not in nodes:
            continue
        before, after = (target, source) if relation == "PREQUEL" else (source, target)
        if before != after and after not in outgoing[before]:
            outgoing[before].add(after); incoming[after] += 1
    result = []
    remaining = set(nodes)
    while remaining:
        available = [key for key in remaining if incoming[key] == 0] or list(remaining)
        key = min(available, key=lambda k: release_key(nodes[k]))
        result.append(key); remaining.remove(key)
        for other in outgoing[key]:incoming[other] -= 1
    return result


def load_franchise(root, hide_adult=True, limit=24, include_reading=False):
    root = int(root)
    key = (root, bool(hide_adult), limit, bool(include_reading))
    with _lock:
        cached = _cache.get(key)
        if cached and time.monotonic()-cached[0] < 600:
            return copy.deepcopy(cached[1])
    client = AniListClient()
    nodes, edges, pending, fetched = {}, set(), [root], set()
    truncated = False
    def add(media):
        nonlocal truncated
        identity = media["id"]
        if media.get("type") not in (("ANIME", "MANGA") if include_reading else ("ANIME",)) or hide_adult and media.get("isAdult"):
            return False
        if identity not in nodes and len(nodes) >= limit:
            truncated = True; return False
        nodes[identity] = dict(entry_from_media(media), start_date=media.get("startDate") or {})
        return True
    try:
        while pending:
            batch = [identity for identity in pending[:4] if identity not in fetched]
            del pending[:4]
            if not batch:continue
            document = "query {" + "\n".join(
                f"m{i}: Media(id:{identity}{'' if include_reading else ',type:ANIME'}) {{ {FIELDS} relations {{ edges {{ relationType node {{ {FIELDS} }} }} }} }}"
                for i, identity in enumerate(batch)) + "}"
            data = client._query(document, {})
            for index, identity in enumerate(batch):
                fetched.add(identity)
                media = data.get(f"m{index}")
                if not media or not add(media):continue
                for edge in (media.get("relations") or {}).get("edges") or []:
                    relation, related = edge.get("relationType"), edge.get("node") or {}
                    allowed = RELATIONS | ({"SOURCE", "ADAPTATION", "CHARACTER"} if include_reading else set())
                    if relation not in allowed or not related.get("id") or not add(related):continue
                    edges.add((identity,related["id"],relation))
                    if related["id"] not in fetched and related["id"] not in pending:pending.append(related["id"])
        if root not in nodes:raise ValueError("This anime is unavailable or hidden by your content settings.")
        result = {"root":root, "nodes":nodes, "edges":sorted(edges), "truncated":truncated}
        with _lock:
            if len(_cache) >= 20:_cache.pop(next(iter(_cache)))
            _cache[key] = (time.monotonic(),copy.deepcopy(result))
        return result
    finally:
        client._session.close()
