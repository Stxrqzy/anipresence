"""Licensed, offline arc metadata, explicitly mapped to AniList entry numbering.

Missing coverage is always unclassified. Never apply an offset from a similarly
named series: split cours, remakes and specials have separate AniList identities.
"""
import copy
import json
from functools import lru_cache
from pathlib import Path
from .private_store import PrivateStore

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


@lru_cache(maxsize=1)
def bundled():
    path = Path(__file__).resolve().parents[2] / "assets" / "arcs.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    return {row["anilist_id"]: validate(row) for row in rows}


def episodes(arc, total=MAX_EPISODE):
    return [n for start, end in arc["ranges"] for n in range(start, min(end, total)+1)]


def groups(document, total):
    """Preserve discontinuous membership and expose every uncovered episode."""
    rows = copy.deepcopy(document["arcs"]) if document else []
    covered = set()
    for row in rows:
        row["episodes"] = episodes(row, total)
        covered.update(row["episodes"])
    missing = [n for n in range(1, min(MAX_EPISODE, total)+1) if n not in covered]
    if missing:
        rows.append({"id": "unclassified", "name": "Unclassified episodes", "saga": "Other episodes",
                     "episodes": missing, "ranges": []})
    return [row for row in rows if row["episodes"]]


def progress(numbers, state):
    watched = 0
    for n in numbers:
        row = state.get("episodes", {}).get(n, {})
        watched += bool(row.get("watched") or (n <= state.get("progress", 0) and row.get("fraction") is None))
    return watched


class ArcRepository:
    def __init__(self, path, account):
        self.store = PrivateStore(path, account)

    def get(self, identity):
        local = self.store.get("arcs", str(identity))
        if local:
            return validate(local["body"])
        return copy.deepcopy(bundled().get(identity))

    def save(self, identity, document):
        document = validate(document)
        if document["anilist_id"] != identity:
            raise ValueError("The correction belongs to a different anime")
        self.store.put("arcs", str(identity), document)

    def reset(self, identity):
        with self.store.connect() as db:
            db.execute("DELETE FROM documents WHERE owner=? AND collection='arcs' AND identity=?",
                       (self.store.owner, str(identity)))
