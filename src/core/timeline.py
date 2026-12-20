"""Measured anime coverage and explicit, independent viewing cycles."""
import math
import json
import time
import uuid

from .media import MediaKey, unit_label
from .private_store import privacy_atomic

MAX_INTERVALS = 512


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def merge_intervals(intervals):
    result = []
    for start, end in sorted(intervals):
        if result and start <= result[-1][1]:
            result[-1][1] = max(end, result[-1][1])
        else:
            result.append([start, end])
    return result


def measured_span(previous, video, now):
    """Return content interval plus real elapsed seconds; gaps/seeks never count."""
    current = {"at": now, "position": video.current_time, "duration": video.duration,
               "rate": video.playback_rate, "paused": video.paused, "seeking": video.seeking,
               "source": video.src, "seek_generation": video.seek_generation,
               "valid": video.has_video and video.ready_state >= 2}
    if not all(number(current[key]) for key in ("at", "position", "duration", "rate")):
        return None, None
    if not current["valid"] or not 0 <= current["position"] <= current["duration"] <= 86400 or not .1 <= current["rate"] <= 16:
        return None, None
    if not previous:
        return current, None
    elapsed, delta = now-previous["at"], current["position"]-previous["position"]
    expected = elapsed*previous["rate"]
    if (not previous["valid"] or previous["paused"] or current["paused"] or previous["seeking"] or current["seeking"]
            or previous["source"] != current["source"] or previous["seek_generation"] != current["seek_generation"]
            or abs(previous["duration"]-current["duration"]) > 2 or previous["rate"] != current["rate"]
            or not 0 < elapsed <= 20 or delta <= 0 or abs(delta-expected) > max(.75, expected*.2)):
        return current, None
    return current, (previous["position"], current["position"], min(elapsed, delta/current["rate"]))


def validate_record(body):
    MediaKey.parse(body["media"])
    if not isinstance(body.get("cycle"), str) or (body["cycle"] != "first" and
            (len(body["cycle"]) != 32 or any(c not in "0123456789abcdef" for c in body["cycle"]))):
        raise ValueError("Invalid viewing cycle")
    if unit_label(body.get("unit")) != body.get("unit") or not body["unit"]:
        raise ValueError("Invalid episode")
    if not number(body.get("duration")) or not 0 < body["duration"] <= 86400:
        raise ValueError("Invalid episode duration")
    if not number(body.get("elapsed")) or body["elapsed"] < 0:
        raise ValueError("Invalid elapsed playback time")
    intervals = body.get("intervals")
    if not isinstance(intervals, list) or len(intervals) > MAX_INTERVALS:
        raise ValueError("Invalid watched intervals")
    end = -1
    for interval in intervals:
        if (not isinstance(interval, list) or len(interval) != 2 or not all(number(n) for n in interval)
                or interval[0] < 0 or not end < interval[0] < interval[1] <= body["duration"]):
            raise ValueError("Invalid watched interval")
        end = interval[1]
    return body


def coverage(body):
    duration = body.get("duration", 0)
    covered = sum(end-start for start, end in body.get("intervals", []))
    return min(1, covered/duration) if duration > 0 else 0


def segments(body, bookmarks=(), skips=()):
    """Build chronological rows without counting skips or bookmarks as watched."""
    rows, cursor = [], 0
    for start, end in body.get("intervals", []):
        if start > cursor:
            rows.append((cursor, start, "Unwatched"))
        rows.append((start, end, "Watched"))
        cursor = end
    duration = body.get("duration", 0)
    if cursor < duration:
        rows.append((cursor, duration, "Unwatched"))
    for saved in bookmarks:
        position = saved.get("timestamp")
        if number(position) and 0 <= position < duration:
            rows.append((position, position, "Scene bookmark"))
    for skip in skips:
        if (number(skip.get("duration")) and abs(skip["duration"]-duration) <= 2
                and number(skip.get("start")) and number(skip.get("end"))
                and 0 <= skip["start"] < skip["end"] <= duration):
            rows.append((skip["start"], skip["end"], "AniSkip · "+str(skip["category"])))
    return sorted(rows)


def validate_reaction(body, *, legacy=False):
    media = MediaKey.parse(body["media"])
    kinds = ("episode", "arc") if legacy else ("episode",)
    if body.get("kind") not in kinds or type(body.get("favorite")) is not bool:
        raise ValueError("Invalid rating or favorite")
    unit = unit_label(body["unit"])
    if not unit or unit != body["unit"]:
        raise ValueError("Choose an episode")
    rating = body.get("rating")
    if rating is not None and (not number(rating) or not 0 <= rating <= 10):
        raise ValueError("Rating must be between 0 and 10")
    return f"{media.key}:{body['kind']}:{unit}"


class Timeline:
    def __init__(self, store):
        self.store = store

    def cycles(self, media):
        record = self.store.get("viewing_cycles", media.key)
        return record["body"] if record else {"media": media.key, "current": "first",
                                              "cycles": [{"id": "first", "started": 0}]}

    def reaction(self, media, kind, unit):
        identity = validate_reaction(dict(media=media.key, kind=kind, unit=unit, favorite=False))
        return self.store.get("reactions", identity)

    def react(self, media, kind, unit, rating, favorite, expected):
        body = dict(media=media.key, kind=kind, unit=unit, rating=rating, favorite=favorite)
        identity = validate_reaction(body)
        return self.store.put("reactions", identity, body, expected=expected)

    @privacy_atomic
    def select_cycle(self, media, identity):
        record = self.store.get("viewing_cycles", media.key)
        if not record or identity not in {cycle["id"] for cycle in record["body"]["cycles"]}:
            raise ValueError("Viewing cycle no longer exists")
        return self.store.put("viewing_cycles", media.key, dict(record["body"], current=identity),
                              expected=record["revision"])

    @privacy_atomic
    def start_cycle(self, media):
        if not self.store.allowed("history"):
            raise ValueError("Incognito prevents saving a viewing cycle")
        record = self.store.get("viewing_cycles", media.key)
        body = self.cycles(media)
        if len(body["cycles"]) >= 500:
            raise ValueError("Viewing cycle limit reached")
        identity = uuid.uuid4().hex
        body["cycles"].append({"id": identity, "started": time.time()})
        body["current"] = identity
        self.store.put("viewing_cycles", media.key, body, expected=record["revision"] if record else 0)
        return identity

    @staticmethod
    def key(media, cycle, unit):
        return f"{media.key}:{cycle}:{unit_label(unit)}"

    def episode(self, media, unit, cycle=None):
        cycle = cycle or self.cycles(media)["current"]
        record = self.store.get("playback", self.key(media, cycle, unit))
        return record["body"] if record else None

    @privacy_atomic
    def record(self, media, unit, duration, span, *, cycle=None):
        if not self.store.allowed("history") or not self.store.allowed("statistics"):
            return None
        cycle = cycle or self.cycles(media)["current"]
        start, end, elapsed = span
        if not all(number(n) for n in (start, end, elapsed, duration)) or not 0 <= start < end <= duration <= 86400 or not 0 < elapsed <= 20:
            raise ValueError("Invalid measured playback span")
        identity = self.key(media, cycle, unit)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body,revision FROM documents WHERE owner=? AND collection='playback' AND identity=?",
                             (self.store.owner, identity)).fetchone()
            body = json.loads(row["body"]) if row else {
                "media": media.key, "unit": unit_label(unit), "cycle": cycle, "duration": duration,
                "intervals": [], "elapsed": 0, "provenance": "measured"}
            # Different cuts cannot inherit one another's coverage.
            if abs(body["duration"]-duration) > 2:
                body.update(intervals=[], elapsed=0)
            else:
                body["intervals"] = [[a, min(b, duration)] for a, b in body["intervals"] if a < duration]
            body["duration"] = duration
            merged = merge_intervals([*body["intervals"], [start, end]])
            body["truncated"] = body.get("truncated", False) or len(merged) > MAX_INTERVALS
            body["intervals"] = merged[:MAX_INTERVALS]
            body["elapsed"] += elapsed
            body["updated"] = time.time()
            validate_record(body)
            db.execute("INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?,?)",
                       (self.store.owner, "playback", identity, row["revision"]+1 if row else 1,
                        time.time(), self.store._encode(body)))
        return body
