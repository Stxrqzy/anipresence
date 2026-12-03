"""Inbox delivery on the existing airing timer, with one bounded storage worker."""
import time
from PySide6.QtCore import QObject
from .tasks import LatestTask
from ..core.private_store import PrivateStore
from ..core.notifications import NotificationCenter, preferences


class NotificationService(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.events = []
        self.last_poll = 0
        self.generation = None
        self.inflight = None
        self.task = LatestTask(self)
        self.task.completed.connect(self.loaded)
        owner.bridge.privacy_changed.connect(self.privacy_changed)

    def privacy_changed(self):
        self.events.clear(); self.inflight = None
        self.task.cancel_pending(); self.last_poll = 0

    def add(self, category, dedup, title, message="", action=""):
        if self.owner.controller.privacy.blocked("notifications"):
            return
        self.events.append((self.owner.controller._account_generation, (category, dedup, title, message, action)))
        self.events = self.events[-100:]
        self.refresh()

    def configure_airing(self, enabled):
        self.events.append((self.owner.controller._account_generation, {"airing_enabled": enabled}))
        self.last_poll = 0
        self.refresh()

    def refresh(self):
        owner = self.owner
        if owner.controller.privacy.blocked("notifications"):
            self.events.clear()
            return
        generation = owner.controller._account_generation
        privacy_epoch = owner.controller.privacy.epoch
        if generation != self.generation:
            self.generation = generation
            self.last_poll = 0
            owner.notifications_button.setText("Inbox")
        if self.task.running:
            return
        events, self.events = [value for token, value in self.events if token == generation], []
        poll = time.monotonic()-self.last_poll >= 30
        if not poll and not events:
            return
        if poll:
            self.last_poll = time.monotonic()
        account, path = owner.controller.active_anilist_account, owner.controller.reading_tracker.path
        airing = owner._airing_reminders
        entries, updated = [dict(e) for e in airing.entries], airing.updated_at
        settings = airing.preferences()
        log = owner.controller.watchlog
        def work():
            if privacy_epoch != owner.controller.privacy.epoch:
                return {"unread": 0, "desktop": []}
            center = NotificationCenter(PrivateStore(path, account))
            if center.store.get("workspace", "notifications") is None:
                center.store.put("workspace", "notifications", preferences({"desktop": settings["enabled"]}), expected=0)
            for event in events:
                if isinstance(event, dict):
                    prefs = center.preferences()
                    disabled = set(prefs["disabled"])
                    if event["airing_enabled"]:
                        disabled -= {"airing", "releases"}
                        prefs["desktop"] = True
                    else:
                        disabled |= {"airing", "releases"}
                    prefs["disabled"] = sorted(disabled)
                    center.store.put("workspace", "notifications", prefs)
                else:
                    center.add(*event)
            if poll:
                center.scheduled(entries, updated, settings["lead_minutes"])
                center.collect_local()
                center.recap(log.days())
            return {"unread": center.unread_count(), "desktop": center.desktop_due()}
        self.inflight = generation, events
        self.task.submit((generation, account, path, privacy_epoch), work)

    def loaded(self, token, result):
        owner = self.owner
        if len(token) > 3 and token[3] != owner.controller.privacy.epoch:
            self.inflight = None
            return
        if owner.controller.privacy.blocked("notifications"):
            self.events.clear()
            return
        if token[0] == owner.controller._account_generation and not owner._quitting:
            if result.get("error"):
                self.last_poll = 0
                owner.notifications_button.setToolTip("Inbox refresh failed. Open Notifications to retry.")
                if self.inflight and self.inflight[0] == token[0]:
                    self.events = [(token[0], event) for event in self.inflight[1]]+self.events
                    self.events = self.events[-100:]
                self.inflight = None
                return
            else:
                count = result["unread"]
                owner.notifications_button.setText(f"Inbox · {min(count, 999)}" if count else "Inbox")
                owner.notifications_button.setToolTip(f"Notifications · {count} unread")
                if owner._tray and owner._tray.isVisible() and not self.events:
                    rows = result["desktop"]
                    if rows:
                        owner._notify("AniPresence", "\n".join(row["body"]["title"]+"\n"+row["body"]["message"] for row in rows))
                        def acknowledge():
                            center = NotificationCenter(PrivateStore(token[2], token[1]))
                            for row in rows:
                                from ..core.private_store import RevisionConflict
                                try:
                                    center.change(row["identity"], row["revision"], desktop_sent=True)
                                except RevisionConflict:
                                    pass
                            return {"unread": center.unread_count(), "desktop": []}
                        self.inflight = None
                        self.task.submit(token, acknowledge)
        if self.events or token[0] != owner.controller._account_generation:
            self.refresh()
