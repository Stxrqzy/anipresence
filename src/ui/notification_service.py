"""Inbox delivery on the existing airing timer, with one bounded storage worker."""
import time
from datetime import date
from PySide6.QtCore import QObject, Signal
from .tasks import LatestTask
from ..core.private_store import PrivateStore, RevisionConflict
from ..core.notifications import NotificationCenter, preferences


def schedule_snapshot(owner):
    """Only combine a Planning list with its own account's current airing snapshot."""
    controller = owner.controller
    account = controller.active_anilist_account
    airing = owner._airing_reminders
    if not account or airing.account != account.casefold():
        return (), (), 0
    payload = getattr(owner, "_last_library_payload", None) or {}
    planning = ()
    if (payload.get("username") == account and payload.get("fetched_at") == airing.updated_at
            and getattr(owner, "_library_account_generation", None) == controller._account_generation
            and payload.get("generation", controller._account_generation) == controller._account_generation):
        planning = (payload.get("sections") or {}).get("Planning") or ()
    return tuple(airing.entries), tuple(planning), airing.updated_at


class NotificationService(QObject):
    changed = Signal()

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.events = []
        self.last_poll = 0
        self.generation = None
        self.inflight = None
        self.schedule_updated = 0
        self.reports_checked = None
        self.task = LatestTask(self)
        self.task.completed.connect(self.loaded)
        owner.bridge.privacy_changed.connect(self.privacy_changed)

    def privacy_changed(self):
        self.events.clear(); self.inflight = None
        self.task.cancel_pending(); self.last_poll = 0
        self.reports_checked = None
        self.owner.notifications_button.setText("Inbox")
        self.owner.notifications_button.setToolTip("Notifications")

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
        controller = owner.controller
        if controller.privacy.blocked("notifications"):
            self.events.clear()
            owner.notifications_button.setText("Inbox")
            owner.notifications_button.setToolTip("Notifications paused by Incognito")
            return
        generation = controller._account_generation
        privacy_epoch = controller.privacy.epoch
        if generation != self.generation:
            self.generation = generation
            self.reports_checked = None
            self.last_poll = 0
            owner.notifications_button.setText("Inbox")
            owner.notifications_button.setToolTip("Notifications")
        if owner._airing_reminders.updated_at != self.schedule_updated:
            self.last_poll = 0
        if self.task.running:
            return
        events, self.events = [value for token, value in self.events if token == generation], []
        poll = not self.last_poll or time.monotonic()-self.last_poll >= 30
        if not poll and not events:
            return
        if poll:
            self.last_poll = time.monotonic()
        account, path = controller.active_anilist_account, controller.private_path
        entries, planning, updated = schedule_snapshot(owner)
        self.schedule_updated = updated
        settings = owner._airing_reminders.preferences()
        hide_adult = owner.cfg.data.hide_adult_content
        log = controller.watchlog
        today = date.today()
        check_reports = self.reports_checked != today

        def work():
            center = NotificationCenter(PrivateStore(path, account), hide_adult=hide_adult)
            if (privacy_epoch != controller.privacy.epoch or generation != controller._account_generation
                    or account != controller.active_anilist_account or not center.store.allowed("notifications")):
                return {"unread": 0, "desktop": []}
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
                center.scheduled(entries, updated, settings["lead_minutes"], planning=planning)
                center.collect_local()
                if check_reports and log.account == account and center.store.allowed("statistics"):
                    days = log.days()
                    center.weekly(days)
                    center.recap(days)
            return {"unread": center.unread_count(), "desktop": center.desktop_due(),
                    "hide_previews": center.preferences()["hide_previews"], "checked": today if poll else None}
        self.inflight = generation, events
        self.task.submit((generation, account, path, privacy_epoch), work)

    def loaded(self, token, result):
        owner = self.owner
        if len(token) > 3 and token[3] != owner.controller.privacy.epoch:
            self.inflight = None
            if not owner._quitting and (self.events or not self.last_poll):
                self.refresh()
            return
        if owner.controller.privacy.blocked("notifications"):
            self.events.clear()
            return
        if (token[0] == owner.controller._account_generation and token[1] == owner.controller.active_anilist_account
                and not owner._quitting):
            if result.get("error"):
                self.last_poll = 0
                owner.notifications_button.setToolTip("Inbox refresh failed. Open Notifications to retry.")
                if self.inflight and self.inflight[0] == token[0]:
                    self.events = [(token[0], event) for event in self.inflight[1]]+self.events
                    self.events = self.events[-100:]
                self.inflight = None
                return
            else:
                if result.get("checked"):
                    self.reports_checked = result["checked"]
                count = result["unread"]
                owner.notifications_button.setText(f"Inbox · {min(count, 999)}" if count else "Inbox")
                owner.notifications_button.setToolTip(f"Notifications · {count} unread")
                self.changed.emit()
                if owner._tray and owner._tray.isVisible() and not self.events and self.last_poll:
                    rows = result["desktop"]
                    if rows:
                        private = owner.cfg.data.privacy_mode or result.get("hide_previews") or owner.controller.privacy.active()
                        message = "Open your inbox to view new notifications." if private else "\n".join(
                            row["body"]["title"]+"\n"+row["body"]["message"] for row in rows)
                        owner._notify("AniPresence", message)
                        def acknowledge():
                            center = NotificationCenter(PrivateStore(token[2], token[1]))
                            if token[3] != owner.controller.privacy.epoch or token[0] != owner.controller._account_generation:
                                return {"unread": 0, "desktop": []}
                            for row in rows:
                                try:
                                    center.change(row["identity"], row["revision"], desktop_sent=True)
                                except RevisionConflict:
                                    pass
                            return {"unread": center.unread_count(), "desktop": []}
                        self.inflight = None
                        self.task.submit(token, acknowledge)
        if not owner._quitting and (self.events or not self.last_poll or token[0] != owner.controller._account_generation):
            self.refresh()
