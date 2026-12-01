"""Explainable cross-media queue, backlog and session planning over local snapshots.

Suggestions do not mutate a library. Missing release/position metadata is never
promoted to a factual release or an invented decimal chapter successor.
"""
import math
import time
from collections import defaultdict

from .media import MediaKey, ReadingPosition
from .media_identity import media_id, MediaIdentity
from .playback import playback_state, resume_entry

QUEUE_RULES = {"mode": "automatic", "continue": True, "planned": True, "neglected": True,
               "franchise": True, "rewatch": False, "inactive_days": 30, "reading_minutes": 10}


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def normalize(entry):
    kind = entry.get("media_type", "ANIME")
    key = MediaKey(kind, media_id(entry))
    progress = number(entry.get("progress"))
    total = number(entry.get("chapters" if kind == "MANGA" else "episodes"))
    duration = number(entry.get("duration_minutes") if "duration_minutes" in entry else
                      entry.get("duration") if kind == "ANIME" else None)
    # Library duration is minutes; playback snapshots are applied separately below.
    remaining = max(0, total-progress) if total and progress is not None else None
    activity = number(entry.get("last_activity") or entry.get("local_updated") or
                      entry.get("last_watched") or entry.get("updated_at") or entry.get("remote_updated"))
    tags = [tag.get("name", "") if isinstance(tag, dict) else str(tag) for tag in entry.get("tags") or []]
    status = entry.get("list_status") or entry.get("status") or "PLANNING"
    if status not in {"PLANNING", "CURRENT", "REPEATING", "PAUSED", "DROPPED", "COMPLETED"}:
        status = "PLANNING"
    return dict(entry, media_type=kind, media_key=key.key, anilist_id=key.anilist_id, status=status,
                total=total, progress=progress, duration_minutes=duration,
                completion=100*min(1, progress/total) if total and progress is not None else None,
                remaining_minutes=remaining*duration if remaining is not None and duration and kind == "ANIME" else None,
                last_activity=activity, tags=tags,
                creators=entry.get("creators") or [a["name"] for a in entry.get("authors") or [] if a.get("name")],
                season_year=entry.get("season_year") or (entry.get("start_date") or {}).get("year"))


def library_snapshot(anime, reading, metadata=None):
    metadata = metadata or {}
    rows = {}
    for raw in [*[dict(e, media_type="ANIME") for e in anime], *[dict(e, media_type="MANGA") for e in reading]]:
        try:
            row = normalize(raw)
        except (ValueError, TypeError):
            continue
        row.update(metadata.get(row["media_key"]) or {})
        rows[row["media_key"]] = row
    return list(rows.values())


def backlog(entries, now=None, inactive_days=30):
    now = time.time() if now is None else now
    result = []
    for entry in entries:
        if entry.get("excluded") or (number(entry.get("snoozed_until")) or 0) > now:
            continue
        if entry["status"] in {"COMPLETED", "DROPPED"}:
            continue
        reasons = []
        activity = entry.get("last_activity")
        inactive = activity is not None and now-activity >= inactive_days*86400
        if inactive:
            reasons.append("Forgotten planned title" if entry["status"] == "PLANNING" else "Long inactive")
        if entry["status"] == "PAUSED":
            reasons.append("Paused")
        if (entry.get("progress") or 0) > 0:
            reasons.append("Unfinished")
        if entry.get("completion") is not None and 80 <= entry["completion"] < 100:
            reasons.insert(0, "Close to completion")
        if (entry.get("priority") or 0) > 0:
            reasons.insert(0, "High priority")
        at, episode = number(entry.get("next_airing_at")), number(entry.get("next_airing_episode"))
        if at and episode and now-86400 <= at <= now and episode > (entry.get("progress") or 0):
            reasons.insert(0, "Scheduled episode has aired · streaming availability may differ")
        if reasons:
            result.append(dict(entry, backlog_reasons=reasons))
    return sorted(result, key=lambda e: (-(e.get("priority") or 0), e.get("last_activity") or now, e["media_key"]))


def queue_rules(values=None):
    if values and "guides" in values and "franchise" not in values:
        values = dict(values, franchise=values["guides"])
    result = dict(QUEUE_RULES, **{k: v for k, v in (values or {}).items() if k in QUEUE_RULES})
    if result["mode"] not in {"automatic", "manual"}:
        raise ValueError("Invalid queue mode")
    for field in ("continue", "planned", "neglected", "franchise", "rewatch"):
        if type(result[field]) is not bool:
            raise ValueError("Invalid queue rule")
    for field, low, high in (("inactive_days", 1, 3650), ("reading_minutes", 1, 180)):
        if type(result[field]) is not int or not low <= result[field] <= high:
            raise ValueError("Invalid queue interval")
    return result


def generate_queue(entries, history=(), manual=(), rules=None, controls=None, now=None, corrections=None,
                   franchise=()):
    rules = queue_rules(rules)
    now = time.time() if now is None else now
    controls = controls or {}
    corrections = corrections or {}
    rows, histories = {}, defaultdict(list)
    resolver = MediaIdentity([*entries, *history])
    for item in history:
        histories[resolver.key(item)].append(item)
    neglected = {e["media_key"] for e in backlog(entries, now, rules["inactive_days"])}
    references = {entry["media_key"]: entry for entry in entries}
    if rules["mode"] == "automatic":
        for entry in entries:
            status, key = entry["status"], entry["media_key"]
            if status == "DROPPED" or status == "COMPLETED" and not rules["rewatch"]:
                continue
            reasons = []
            if rules["continue"] and status in {"CURRENT", "REPEATING"}:
                reasons.append("Continue your reading" if entry["media_type"] == "MANGA" else "Next unwatched episode")
            if rules["planned"] and status == "PLANNING":
                reasons.append("From your planned library")
            if rules["neglected"] and key in neglected:
                reasons.append("Return to a neglected title")
            if status == "COMPLETED" and rules["rewatch"]:
                reasons.append("Revisit a completed favorite · repeats enabled")
            if not reasons:
                continue
            item = dict(entry)
            minutes, estimate = None, False
            if entry["media_type"] == "ANIME":
                state = playback_state(entry, histories[resolver.key(entry)], [entry], corrections.get(entry["anilist_id"]))
                if status == "COMPLETED":
                    unit = "1"
                else:
                    resumed = resume_entry(entry, state)
                    if resumed.get("resume_kind") == "caught_up":
                        continue
                    unit = str(resumed.get("episode") or int(entry.get("progress") or 0)+1)
                    current, duration = number(resumed.get("current_time")), number(resumed.get("duration"))
                    if duration and current is not None and 0 < current < duration*.9:
                        reasons.insert(0, "Resume a partially watched episode")
                        item.update(url=resumed.get("url"), current_time=current)
                        minutes = max(0, duration-current)/60
                if minutes is None:
                    minutes = entry.get("duration_minutes")
                if entry.get("total") and int(unit) > entry["total"]:
                    continue
                airing, next_ep = number(entry.get("next_airing_at")), number(entry.get("next_airing_episode"))
                if next_ep and airing and airing > now and int(unit) >= next_ep:
                    continue
                if next_ep and airing and now-86400 <= airing <= now and int(unit) == next_ep:
                    reasons.insert(0, "Scheduled episode has aired · availability may differ")
            else:
                # chapter is the user's current position, not evidence of completion.
                unit = entry.get("chapter") or str(int(entry.get("progress") or 0)+1)
                if status == "COMPLETED":
                    unit = "1"
                if entry.get("chapter"):
                    reasons.insert(0, "Resume your saved reading position")
                    if entry.get("chapter_completed") and status != "COMPLETED":
                        integer = ReadingPosition.integer_progress(unit)
                        if integer is None:
                            continue
                        unit = str(integer+1)
                        reasons[0] = "Next unread chapter number · release availability unverified"
                if entry.get("total") and number(unit) is not None and float(unit) > entry["total"]:
                    continue
                minutes, estimate = rules["reading_minutes"], True
            identity = key+":"+unit
            rows[identity] = dict(item, queue_id=identity, unit=unit, reasons=reasons,
                                  minutes=minutes, time_estimated=estimate, automatic=True)
        if rules["franchise"]:
            for route in franchise:
                completed = False
                for candidate in route:
                    if candidate is None:  # unresolved older saved IDs cannot establish an order
                        break
                    entry = references.get(candidate["media_key"], candidate)
                    if entry["status"] == "COMPLETED":
                        completed = True
                        continue
                    if completed:
                        unit = str(int(entry.get("progress") or 0)+1)
                        identity = entry["media_key"]+":"+unit
                        if identity not in rows:
                            rows[identity] = dict(entry, queue_id=identity, unit=unit,
                                minutes=entry.get("duration_minutes"), automatic=True, time_estimated=False, reasons=[])
                        rows[identity]["reasons"].append("Next in your saved franchise watch order")
                    break
    for item in manual:
        row = dict(item)
        row.update(automatic=False, reasons=["Manually added"])
        rows[row["queue_id"]] = row
    result = []
    for identity, item in rows.items():
        control = controls.get(identity) or {}
        entry = references.get(item["media_key"], item)
        if (control.get("done") or control.get("removed") or control.get("snoozed_until", 0) > now
                or entry.get("excluded") or (entry.get("snoozed_until") or 0) > now
                or entry.get("status") == "COMPLETED" and not rules["rewatch"]):
            continue
        result.append(dict(item, **control))
    return sorted(result, key=lambda e: (not e.get("pinned"), e.get("order", 10**9),
                  -(e.get("priority") or 0), not any("Resume" in r for r in e["reasons"]), e["queue_id"]))


def plan_session(entries, minutes):
    budget = number(minutes)
    if budget is None or not 1 <= budget <= 1440:
        raise ValueError("Choose between 1 and 1440 minutes")
    selected, used, unknown = [], 0, 0
    for entry in entries:
        duration = number(entry.get("minutes"))
        if not duration or duration < 0:
            unknown += 1
        elif used+duration <= budget:
            selected.append(entry)
            used += duration
    return {"entries": selected, "minutes": used, "unused": budget-used, "unknown": unknown,
            "estimated": any(e.get("time_estimated") for e in selected)}


class Organization:
    def __init__(self, store):
        self.store = store

    def documents(self, collection):
        # One consistent cursor; callers use this off the UI thread.
        import json
        with self.store.connect() as db:
            cursor = db.execute("SELECT identity,revision,body FROM documents WHERE owner=? AND collection=?",
                                (self.store.owner, collection))
            return [dict(row, body=json.loads(row["body"])) for row in cursor]

    def mapping(self, collection):
        return {row["identity"]: row["body"] for row in self.documents(collection)}

    def rules(self):
        row = self.store.get("workspace", "queue")
        return queue_rules(row["body"] if row else {})

    def add(self, entry, unit=""):
        normalized = normalize(entry)
        unit = ReadingPosition(str(unit or entry.get("chapter") or int(entry.get("progress") or 0)+1)).chapter
        if normalized["media_type"] == "ANIME" and (not unit.isdigit() or int(unit) < 1):
            raise ValueError("Choose a positive episode number")
        identity = normalized["media_key"]+":"+unit
        reading = normalized["media_type"] == "MANGA"
        body = dict(normalized, unit=unit, queue_id=identity,
                    minutes=self.rules()["reading_minutes"] if reading else normalized.get("duration_minutes"),
                    time_estimated=reading)
        self.store.put("queue", identity, body)
        old = self.store.get("queue_controls", identity)
        self.store.put("queue_controls", identity, {}, expected=old["revision"] if old else 0)
        return identity

    def control(self, identity, **changes):
        if set(changes)-{"pinned", "priority", "snoozed_until", "removed", "done", "order"}:
            raise ValueError("Invalid queue action")
        for key, value in changes.items():
            if key in {"pinned", "removed", "done"}:
                if type(value) is not bool:
                    raise ValueError("Invalid queue flag")
            elif type(value) not in (int, float) or number(value) is None or value < 0:
                raise ValueError("Invalid queue position or interval")
        old = self.store.get("queue_controls", identity)
        self.store.put("queue_controls", identity, dict(old["body"] if old else {}, **changes),
                       expected=old["revision"] if old else 0)

    def reorder(self, identities):
        with self.store.connect() as db:
            import json
            db.execute("BEGIN IMMEDIATE")
            for position, identity in enumerate(dict.fromkeys(identities)):
                row = db.execute("SELECT body,revision FROM documents WHERE owner=? AND collection='queue_controls' AND identity=?",
                                 (self.store.owner, identity)).fetchone()
                body = dict(json.loads(row["body"]) if row else {}, order=position)
                db.execute("INSERT OR REPLACE INTO documents VALUES(?, 'queue_controls', ?, ?, ?, ?)",
                           (self.store.owner, identity, row["revision"]+1 if row else 1, time.time(), self.store._encode(body)))
