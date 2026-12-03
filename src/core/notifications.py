"""Private notification inbox with durable deduplication and delivery preferences."""
import hashlib
import json
import time
from datetime import datetime

from .private_store import RevisionConflict
from ..credentials import redact_credentials

CATEGORIES = ("airing", "releases", "queue", "sync", "account", "extension", "updates", "recaps")
ACTIONS = {"", "queue", "sync", "anime_sync", "reading", "diagnostics", "updates", "insights", "account", "media"}


def preferences(value=None):
    value = value or {}
    disabled = value.get("disabled", [])
    if not isinstance(disabled, list) or any(key not in CATEGORIES for key in disabled):
        raise ValueError("Invalid notification categories")
    start, end = value.get("quiet_start", 22), value.get("quiet_end", 8)
    if type(start) is not int or type(end) is not int or not 0 <= start <= 23 or not 0 <= end <= 23:
        raise ValueError("Quiet hours must be hours from 0 to 23")
    return {"disabled": list(dict.fromkeys(disabled)), "desktop": value.get("desktop") is True,
            "quiet": value.get("quiet", True) is True, "quiet_start": start, "quiet_end": end}


def quiet_now(prefs, now=None):
    if not prefs["quiet"]:
        return False
    hour = datetime.fromtimestamp(time.time() if now is None else now).hour
    start, end = prefs["quiet_start"], prefs["quiet_end"]
    return (start <= hour < end if start < end else hour >= start or hour < end) if start != end else False


class NotificationCenter:
    def __init__(self, store):
        self.store = store

    def preferences(self):
        return preferences((self.store.get("workspace", "notifications") or {}).get("body"))

    def add(self, category, dedup, title, message="", action="", media=None, now=None):
        if not self.store.allowed("notifications"):
            return None
        if category not in CATEGORIES or action not in ACTIONS or not isinstance(dedup, str) or len(dedup) > 300:
            raise ValueError("Invalid notification")
        if category in self.preferences()["disabled"]:
            return None
        identity = hashlib.sha256((category+":"+dedup).encode()).hexdigest()
        body = {"category": category, "title": redact_credentials(title)[:200],
                "message": redact_credentials(message)[:2000], "action": action,
                "created": time.time() if now is None else now, "read": False, "dismissed": False,
                "snoozed_until": 0, "desktop_sent": False}
        if media is not None:
            from .media import MediaKey
            body["media"] = MediaKey.parse(media).key
        try:
            self.store.put("notifications", identity, body, expected=0)
        except RevisionConflict:
            return None
        return dict(body, identity=identity, revision=1)

    def records(self, *, category="", query="", unread=False, now=None, limit=200):
        now = time.time() if now is None else now
        clauses = ["owner=?", "collection='notifications'", "json_extract(body,'$.dismissed')=0",
                   "json_extract(body,'$.snoozed_until')<=?"]
        params = [self.store.owner, now]
        if category:
            if category not in CATEGORIES:
                raise ValueError("Invalid category")
            clauses.append("json_extract(body,'$.category')=?"); params.append(category)
        if unread:
            clauses.append("json_extract(body,'$.read')=0")
        if query:
            clauses.append("instr(casefold(json_extract(body,'$.title')||' '||json_extract(body,'$.message')),?)>0")
            params.append(query.casefold())
        with self.store.connect() as db:
            db.create_function("casefold", 1, lambda text: text.casefold() if isinstance(text, str) else "")
            rows = db.execute("SELECT identity,revision,body FROM documents WHERE "+" AND ".join(clauses)+
                              " ORDER BY json_extract(body,'$.created') DESC,identity LIMIT ?",
                              (*params, max(1, min(int(limit), 1000)))).fetchall()
            return [dict(row, body=json.loads(row["body"])) for row in rows]

    def change(self, identity, expected, **changes):
        if set(changes)-{"read", "dismissed", "snoozed_until", "desktop_sent"}:
            raise ValueError("Invalid inbox action")
        import math
        for key, value in changes.items():
            if key == "snoozed_until":
                if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                    raise ValueError("Invalid snooze time")
            elif type(value) is not bool:
                raise ValueError("Invalid notification flag")
        row = self.store.get("notifications", identity)
        if not row:
            raise RevisionConflict("Notification is no longer available")
        self.store.put("notifications", identity, dict(row["body"], **changes), expected=expected)

    def mark_all_read(self):
        with self.store.connect() as db:
            db.execute("""UPDATE documents SET body=json_set(body,'$.read',json('true')),
                revision=revision+1 WHERE owner=? AND collection='notifications'
                AND json_extract(body,'$.read')=0""", (self.store.owner,))

    def desktop_due(self, now=None):
        prefs = self.preferences()
        if not prefs["desktop"] or quiet_now(prefs, now):
            return []
        now = time.time() if now is None else now
        return [row for row in self.records(unread=True, now=now)
                if not row["body"].get("desktop_sent") and now-row["body"]["created"] < 3600
                and row["body"]["category"] not in prefs["disabled"]][:3]

    def scheduled(self, entries, updated_at, lead_minutes=15, now=None):
        """Consume the existing airing service snapshot; this creates no scheduler."""
        from .airing import MAX_AGE, GRACE
        now = time.time() if now is None else now
        if not updated_at or now-updated_at > MAX_AGE:
            return
        for entry in entries:
            at, episode = entry["next_airing_at"], entry["next_airing_episode"]
            if not at-lead_minutes*60 <= now <= at+GRACE:
                continue
            category = "releases" if at <= now else "airing"
            self.add(category, f"{entry['anilist_id']}:{episode}:{at}", entry.get("title") or "Scheduled episode",
                     f"Episode {episode} · "+("Broadcast time has passed; streaming availability may differ."
                                               if at <= now else "Upcoming AniList broadcast."),
                     action="media", media=f"anilist:ANIME:{entry['anilist_id']}", now=now)

    def collect_local(self, now=None):
        """Observe persisted events only; no catalogue fetches or library mutations."""
        now = time.time() if now is None else now
        with self.store.connect() as db:
            anime = db.execute("SELECT identity,revision,body,state,error FROM anime_sync WHERE owner=? AND error<>'' LIMIT 100",
                               (self.store.owner,)).fetchall()
            pending = db.execute("SELECT identity,revision,error FROM outbox WHERE owner=? AND error<>'' LIMIT 100",
                                 (self.store.owner,)).fetchall()
            snoozes = db.execute("""SELECT identity,body FROM documents WHERE owner=? AND collection='queue_controls'
                AND json_extract(body,'$.snoozed_until') BETWEEN ? AND ?
                AND coalesce(json_extract(body,'$.done'),0)=0
                AND coalesce(json_extract(body,'$.removed'),0)=0 LIMIT 100""",
                                (self.store.owner, now-86400, now)).fetchall()
        for row in anime:
            self.add("sync", f"anime:{row['identity']}:{row['revision']}:{row['state']}",
                     "Anime update needs attention", row["error"], "anime_sync", now=now)
        for row in pending:
            self.add("sync", f"outbox:{row['identity']}:{row['revision']}", "Library update needs attention",
                     row["error"], "sync" if row["identity"].startswith("library:") else "reading", now=now)
        for row in snoozes:
            until = json.loads(row["body"])["snoozed_until"]
            self.add("queue", f"{row['identity']}:{until}", "A queue snooze has ended",
                     "Review your Smart Queue when you're ready.", "queue", now=now)

    def unread_count(self, now=None):
        with self.store.connect() as db:
            return db.execute("""SELECT count(*) FROM documents WHERE owner=? AND collection='notifications'
                AND json_extract(body,'$.read')=0 AND json_extract(body,'$.dismissed')=0
                AND json_extract(body,'$.snoozed_until')<=?""",
                              (self.store.owner, time.time() if now is None else now)).fetchone()[0]

    def recap(self, measured_days, now=None):
        from datetime import timedelta
        today = datetime.fromtimestamp(time.time() if now is None else now)
        end = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        start = (end-timedelta(days=1)).replace(day=1)
        month = start.strftime("%Y-%m")
        anime = sum(seconds for day, seconds in measured_days.items() if day.startswith(month))
        with self.store.connect() as db:
            reading = db.execute("""SELECT coalesce(sum(seconds),0) FROM reading_sessions
                WHERE owner=? AND started>=? AND started<?""",
                                 (self.store.owner, start.timestamp(), end.timestamp())).fetchone()[0]
        if anime > 0 or reading > 0:
            self.add("recaps", month, f"Your {start.strftime('%B')} activity is ready",
                     "Explore your recorded watching and reading activity. Missing history is not estimated.",
                     "insights", now=now)
