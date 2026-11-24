"""Account-scoped airing reminders, independent of the UI and wall-clock timers."""
import math
import time

from .media_identity import media_id

GRACE = 10 * 60
MAX_AGE = 2 * 60 * 60


def scheduled_entries(sections):
    """Only Watching/repeating entries with a usable, unwatched next episode."""
    rows = {}
    for entry in sections.get("Watching") or []:
        identity = media_id(entry)
        try:
            at = int(entry.get("next_airing_at") or 0)
            episode = int(entry.get("next_airing_episode") or 0)
            progress = int(entry.get("progress") or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        if identity and at > 0 and episode > progress:
            rows[identity] = dict(entry, anilist_id=identity, next_airing_at=at,
                                  next_airing_episode=episode)
    return sorted(rows.values(), key=lambda e: (e["next_airing_at"], str(e.get("title") or "").casefold()))


def countdown(at, now=None):
    seconds = at - (time.time() if now is None else now)
    if seconds <= 0:
        return "Just aired" if seconds >= -GRACE else "Aired"
    minutes = max(1, math.ceil(seconds / 60))
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    return (f"In {days}d {hours}h" if days else
            f"In {hours}h {minutes}m" if hours else f"In {minutes}m")


class AiringReminders:
    def __init__(self, cfg):
        self.cfg = cfg
        self.account = ""
        self.entries = []
        self.updated_at = 0

    def switch(self, account):
        key = (account or "").strip().casefold()
        if key != self.account:
            self.account = key
            self.entries = []
            self.updated_at = 0

    def preferences(self):
        saved = (self.cfg.data.airing_preferences or {}).get(self.account) or {}
        lead = saved.get("lead_minutes", 15)
        return {"enabled": bool(saved.get("enabled", False)),
                "lead_minutes": lead if lead in (0, 15, 60) else 15}

    def configure(self, enabled, lead_minutes):
        if not self.account:
            return
        saved = dict(self.cfg.data.airing_preferences or {})
        saved[self.account] = {"enabled": bool(enabled), "lead_minutes": lead_minutes}
        self.cfg.set(airing_preferences=saved)

    def ingest(self, account, sections, updated_at=0, now=None):
        if (account or "").casefold() != self.account:
            return
        now = time.time() if now is None else now
        rows = scheduled_entries(sections)
        # AniList can advance nextAiringEpisode just before our timer fires.
        # Retain that just-aired episode only while the show is still Watching.
        watching = {media_id(e): e for e in sections.get("Watching") or []}
        keys = {(e["anilist_id"], e["next_airing_episode"], e["next_airing_at"]) for e in rows}
        for entry in self.entries:
            current = watching.get(entry["anilist_id"])
            key = (entry["anilist_id"], entry["next_airing_episode"], entry["next_airing_at"])
            if (current and now - GRACE <= entry["next_airing_at"] <= now and key not in keys
                    and int(current.get("progress") or 0) < entry["next_airing_episode"]):
                rows.append(entry)
        self.entries = sorted(rows, key=lambda e: e["next_airing_at"])
        if updated_at:
            self.updated_at = updated_at

    def due(self, now=None):
        """Return unsent episodes; delivery must be acknowledged explicitly."""
        now = time.time() if now is None else now
        prefs = self.preferences()
        if (not self.account or not prefs["enabled"] or not self.updated_at
                or now - self.updated_at > MAX_AGE):
            return []
        sent = (self.cfg.data.airing_notified or {}).get(self.account) or {}
        return [e for e in self.entries
                if e["next_airing_at"] - prefs["lead_minutes"] * 60 <= now <= e["next_airing_at"] + GRACE
                and self.key(e) not in sent]

    @staticmethod
    def key(entry):
        return f'{entry["anilist_id"]}:{entry["next_airing_episode"]}:{entry["next_airing_at"]}'

    def acknowledge(self, entries, now=None):
        now = time.time() if now is None else now
        all_sent = dict(self.cfg.data.airing_notified or {})
        sent = {k: v for k, v in (all_sent.get(self.account) or {}).items()
                if isinstance(v, (float, int)) and now - v < 90 * 86400}
        sent.update({self.key(e): now for e in entries})
        all_sent[self.account] = dict(sorted(sent.items(), key=lambda pair: pair[1])[-1000:])
        self.cfg.set(airing_notified=all_sent)
