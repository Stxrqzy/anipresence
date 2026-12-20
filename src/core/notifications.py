"""Private notification inbox with durable deduplication and delivery preferences."""
import hashlib
import json
import math
import time
from datetime import datetime, timedelta

from .airing import GRACE, MAX_AGE
from .private_store import RevisionConflict, privacy_atomic
from .weekly_report import monday, weekly_report
from ..credentials import redact_credentials

CATEGORIES = ("airing", "releases", "seasons", "weekly", "queue", "sync", "account", "extension", "updates", "recaps")
ACTIONS = {"", "queue", "sync", "anime_sync", "diagnostics", "updates", "insights", "account", "media", "weekly"}


def preferences(value=None):
    value = value or {}
    disabled = value.get("disabled", [])
    if not isinstance(disabled, list) or any(key not in CATEGORIES for key in disabled):
        raise ValueError("Invalid notification categories")
    start, end = value.get("quiet_start", 22), value.get("quiet_end", 8)
    if type(start) is not int or type(end) is not int or not 0 <= start <= 23 or not 0 <= end <= 23:
        raise ValueError("Quiet hours must be hours from 0 to 23")
    season_days = value.get("season_days", 14)
    if type(season_days) is not int or season_days not in (1, 7, 14, 30):
        raise ValueError("Choose a premiere reminder of 1, 7, 14 or 30 days.")
    disabled = list(dict.fromkeys(disabled))
    if "season_days" not in value:  # Preserve opt-outs made before the category split.
        if "recaps" in disabled and "weekly" not in disabled:
            disabled.append("weekly")
        if "airing" in disabled and "releases" in disabled and "seasons" not in disabled:
            disabled.append("seasons")
    return {"disabled": disabled, "desktop": value.get("desktop") is True, "season_days": season_days,
            "hide_previews": value.get("hide_previews") is True,
            "quiet": value.get("quiet", True) is True, "quiet_start": start, "quiet_end": end}


def quiet_now(prefs, now=None):
    if not prefs["quiet"]:
        return False
    hour = datetime.fromtimestamp(time.time() if now is None else now).hour
    start, end = prefs["quiet_start"], prefs["quiet_end"]
    return (start <= hour < end if start < end else hour >= start or hour < end) if start != end else False


def live_countdown(at, now=None):
    left = math.ceil(at - (time.time() if now is None else now))
    if left <= 0:
        return "Broadcast time reached"
    days, seconds = divmod(left, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return "In " + (f"{days}d " if days else "") + f"{hours:02}:{minutes:02}:{seconds:02}"


def upcoming(entries, planning=(), *, hide_adult=True, now=None):
    """Watching episodes and dated series premieres from Planning, ordered by local broadcast."""
    now = time.time() if now is None else now
    rows = {}
    for source, planned in ((entries, False), (planning, True)):
        for entry in source:
            if not isinstance(entry, dict) or hide_adult and entry.get("is_adult"):
                continue
            try:
                identity = int(entry.get("anilist_id") or 0)
                at = int(entry.get("next_airing_at") or 0)
                episode = int(entry.get("next_airing_episode") or 0)
                progress = int(entry.get("progress") or 0)
            except (ValueError, TypeError, OverflowError):
                continue
            if not (0 < identity < 2**31 and 0 <= progress < episode and
                    0 < at < 32503680000 and at >= now - GRACE):
                continue
            premiere = episode == 1 and entry.get("format") in {"TV", "TV_SHORT", "ONA"} and entry.get("episodes") != 1
            if planned and not premiere:
                continue
            rows.setdefault((identity, episode, at), {
                "anilist_id": identity, "title": redact_credentials(entry.get("title") or "Scheduled episode")[:200],
                "next_airing_at": at, "next_airing_episode": episode, "premiere": premiere,
                "planned": planned, "is_adult": bool(entry.get("is_adult"))})
    return sorted(rows.values(), key=lambda row: (row["next_airing_at"], row["title"].casefold()))


def broadcast_time(at):
    return datetime.fromtimestamp(at).strftime("%a %d %b %Y · %H:%M")


class NotificationCenter:
    def __init__(self, store, *, hide_adult=True):
        self.store = store
        self.hide_adult = hide_adult

    def preferences(self):
        return preferences((self.store.get("workspace", "notifications") or {}).get("body"))

    def add(self, category, dedup, title, message="", action="", media=None, now=None, *,
            airing_at=None, adult=False, week_start=None):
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
        if airing_at is not None:
            body.update(airing_at=airing_at, adult=adult)
        if week_start is not None:
            body["week_start"] = week_start.isoformat()
        try:
            self.store.put("notifications", identity, body, expected=0)
        except RevisionConflict:
            return None
        return dict(body, identity=identity, revision=1)

    def records(self, *, category="", query="", unread=False, now=None, limit=200):
        if not self.store.allowed("notifications"):
            return []
        now = time.time() if now is None else now
        clauses = ["owner=?", "collection='notifications'", "json_extract(body,'$.dismissed')=0",
                   "json_extract(body,'$.snoozed_until')<=?"]
        params = [self.store.owner, now]
        if self.hide_adult:
            clauses.append("coalesce(json_extract(body,'$.adult'),0)=0")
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

    @privacy_atomic
    def mark_all_read(self):
        if not self.store.allowed("notifications"):
            return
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
                if not row["body"].get("desktop_sent") and 0 <= now-row["body"]["created"] < 3600
                and (row["body"]["category"] not in ("airing", "seasons") or row["body"].get("airing_at", 0) > now)
                and row["body"]["category"] not in prefs["disabled"]][:3]

    def scheduled(self, entries, updated_at, lead_minutes=15, now=None, *, planning=()):
        """Consume the existing airing service snapshot; this creates no scheduler."""
        now = time.time() if now is None else now
        if not updated_at or not 0 <= now-updated_at <= MAX_AGE or not self.store.allowed("notifications"):
            return
        prefs = self.preferences()
        candidates = {}
        for entry in upcoming(entries, planning, hide_adult=self.hide_adult, now=now):
            at, episode = entry["next_airing_at"], entry["next_airing_episode"]
            identity = entry["anilist_id"]
            if entry["premiere"] and 0 < at-now <= prefs["season_days"] * 86400:
                candidates["seasons", str(identity)] = (entry, "Season premiere · " + broadcast_time(at))
            if not entry["planned"] and at-lead_minutes*60 <= now <= at+GRACE:
                category = "releases" if at <= now else "airing"
                candidates[category, f"{identity}:{episode}:{at}"] = (
                    entry, f"Episode {episode} · " + ("Scheduled broadcast reached." if at <= now else broadcast_time(at)))
        # Most reminders are already persisted. Avoid a transaction per title per tick.
        pending = {hashlib.sha256((category+":"+dedup).encode()).hexdigest(): (category, dedup, row, message)
                   for (category, dedup), (row, message) in candidates.items() if category not in prefs["disabled"]}
        if pending:
            with self.store.connect() as db:
                keys = list(pending)
                for i in range(0, len(keys), 500):
                    batch = keys[i:i+500]
                    placeholders = ",".join("?" for _ in batch)
                    for row in db.execute("SELECT identity FROM documents WHERE owner=? AND collection='notifications'"
                                          f" AND identity IN ({placeholders})", (self.store.owner, *batch)):
                        pending.pop(row["identity"])
        for category, dedup, entry, message in pending.values():
            self.add(category, dedup, entry["title"], message, action="media",
                     media=f"anilist:ANIME:{entry['anilist_id']}", now=now,
                     airing_at=entry["next_airing_at"], adult=entry["is_adult"])

    def collect_local(self, now=None):
        """Observe persisted events only; no catalogue fetches or library mutations."""
        now = time.time() if now is None else now
        with self.store.connect() as db:
            anime = db.execute("SELECT identity,revision,body,state,error FROM anime_sync WHERE owner=? AND error<>'' LIMIT 100",
                               (self.store.owner,)).fetchall()
            pending = db.execute("SELECT identity,revision,error FROM outbox WHERE owner=? AND error<>'' AND identity LIKE 'library:anilist:ANIME:%' LIMIT 100",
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
                     row["error"], "sync", now=now)
        for row in snoozes:
            until = json.loads(row["body"])["snoozed_until"]
            self.add("queue", f"{row['identity']}:{until}", "A queue snooze has ended",
                     "Review your Smart Queue when you're ready.", "queue", now=now)

    def unread_count(self, now=None):
        if not self.store.allowed("notifications"):
            return 0
        with self.store.connect() as db:
            return db.execute("""SELECT count(*) FROM documents WHERE owner=? AND collection='notifications'
                AND json_extract(body,'$.read')=0 AND json_extract(body,'$.dismissed')=0
                AND json_extract(body,'$.snoozed_until')<=?
                AND (?=0 OR coalesce(json_extract(body,'$.adult'),0)=0)""",
                              (self.store.owner, time.time() if now is None else now, self.hide_adult)).fetchone()[0]

    def weekly(self, measured_days, now=None):
        """Persist a link only. Opening it recomputes details, respecting later history deletions."""
        if not self.store.allowed("statistics") or not self.store.allowed("notifications"):
            return
        today = datetime.fromtimestamp(time.time() if now is None else now).date()
        start = monday(today) - timedelta(days=7)
        report = weekly_report(measured_days, start, today=today)
        if report["seconds"]:
            self.add("weekly", start.isoformat(), "Your weekly watching report",
                     f"{start:%d %b} – {report['end']:%d %b %Y} · View measured time, daily activity and top shows.",
                     "weekly", week_start=start, now=now)

    def recap(self, measured_days, now=None):
        today = datetime.fromtimestamp(time.time() if now is None else now)
        end = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        start = (end-timedelta(days=1)).replace(day=1)
        month = start.strftime("%Y-%m")
        anime = sum(seconds for day, seconds in measured_days.items() if day.startswith(month))
        if anime > 0:
            self.add("recaps", month, f"Your {start.strftime('%B')} activity is ready",
                     "Explore your recorded anime activity. Missing history is not estimated.",
                     "insights", now=now)
