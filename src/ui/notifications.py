"""Searchable account inbox, live schedule and weekly playback reports."""
import time
from datetime import date
from PySide6.QtCore import Qt, QSize, QRectF, QTimer
from PySide6.QtGui import QPainter, QPen, QColor
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGridLayout, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QSpinBox,
                               QStackedWidget, QStyledItemDelegate, QStyle, QVBoxLayout, QWidget)
from .workspace_widgets import AccountDialog
from .tasks import LatestTask
from ..core.airing import MAX_AGE
from ..core.notifications import (NotificationCenter, CATEGORIES, broadcast_time, live_countdown,
                                  preferences, upcoming)
from ..core.private_store import PrivateStore
from ..core.media import MediaKey
from .notification_service import schedule_snapshot
from .notification_report import WeeklyReportPage
from .sidebar import colors, font
from .modern import navigation_icon


LABELS = {"airing": "Upcoming episodes", "releases": "Just aired", "seasons": "Season premieres",
          "weekly": "Weekly reports", "recaps": "Monthly recaps"}


class NotificationDelegate(QStyledItemDelegate):
    def __init__(self, dialog, view):
        super().__init__(view); self.dialog = dialog

    def sizeHint(self, option, index):
        return QSize(300, 104)

    def paint(self, p, option, index):
        row = index.data(Qt.UserRole) or {}
        body = row.get("body", {})
        c = colors(self.dialog.owner); p.save(); p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect).adjusted(1,4,-1,-4)
        p.setBrush(c["surface"])
        selected = bool(option.state & (QStyle.State_Selected | QStyle.State_HasFocus))
        p.setPen(QPen(c["accent"] if selected else c["edge"],1))
        p.drawRoundedRect(rect,15,15)
        if not body.get("read"):
            p.setPen(Qt.NoPen); p.setBrush(c["accent"].lighter(135))
            p.drawEllipse(QRectF(rect.left()+16,rect.center().y()-4,8,8))
        icon_rect = QRectF(rect.left()+40,rect.center().y()-23,46,46)
        tint = QColor(c["accent"]); tint.setAlpha(35)
        p.setBrush(tint); p.setPen(QPen(c["edge"],1)); p.drawRoundedRect(icon_rect,10,10)
        category = body.get("category")
        icon = navigation_icon({"airing":2, "seasons":2, "weekly":4, "recaps":4,
                                "sync":5, "queue":3}.get(category,6), c["muted"].name())
        icon.paint(p, icon_rect.adjusted(10,10,-10,-10).toRect())
        x = icon_rect.right()+18; width = max(1,int(rect.right()-x-16))
        p.setPen(c["text"]); p.setFont(font(self.dialog,15,True))
        p.drawText(QRectF(x,rect.top()+14,width,24),Qt.AlignVCenter,
                   p.fontMetrics().elidedText(body.get("title",""),Qt.ElideRight,width))
        p.setFont(font(self.dialog,12)); p.setPen(c["muted"])
        if row.get("live"):
            p.drawText(QRectF(x,rect.top()+39,width,20), Qt.AlignVCenter,
                       p.fontMetrics().elidedText(body["message"], Qt.ElideRight, width))
            p.setFont(font(self.dialog,13,True)); p.setPen(c["text"])
            p.drawText(QRectF(x,rect.top()+62,width,22), Qt.AlignVCenter, live_countdown(body["airing_at"]))
        else:
            p.drawText(QRectF(x,rect.top()+41,width,44),Qt.TextWordWrap,body.get("message",""))
        p.restore()


class NotificationDialog(AccountDialog):
    def __init__(self, owner):
        super().__init__(owner, "Notifications")
        self.path = owner.controller.private_path; self.request = 0
        self.epoch = owner.controller.privacy.epoch
        self.hide_adult = owner.cfg.data.hide_adult_content
        self.values = None
        self.pref_dialog = None
        self.pages = QStackedWidget()
        self.tabs = QButtonGroup(self)
        nav = QHBoxLayout()
        for i, label in enumerate(("Inbox", "Upcoming", "Weekly report")):
            button = self.button(label, lambda checked=False, index=i: self.switch(index))
            button.setCheckable(True)
            self.tabs.addButton(button, i); nav.addWidget(button, 1)
        self.tabs.button(0).setChecked(True)
        self.body.addLayout(nav)
        self.body.addWidget(self.pages, 1)
        self.inbox = QWidget()
        self.pages.addWidget(self.inbox)
        inbox = QVBoxLayout(self.inbox)
        inbox.setContentsMargins(0,0,0,0)
        row = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search notifications")
        self.category = QComboBox(); self.category.addItem("All categories", "")
        for category in CATEGORIES:
            self.category.addItem(LABELS.get(category, category.title()), category)
        self.unread = QCheckBox("Unread only")
        row.addWidget(self.search, 1); row.addWidget(self.category); row.addWidget(self.unread); inbox.addLayout(row)
        self.results = QListWidget(); self.results.setWordWrap(True); inbox.addWidget(self.results, 1)
        self.results.setItemDelegate(NotificationDelegate(self, self.results))
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.itemActivated.connect(self.activate)
        row = QHBoxLayout()
        row.addWidget(self.button("Open", self.activate))
        row.addWidget(self.menu_button("Selected", [("Mark read", lambda: self.change(read=True)),
            ("Mark unread", lambda: self.change(read=False)), ("Snooze 1 hour", lambda: self.change(snoozed_until=time.time()+3600)),
            ("Dismiss", lambda: self.change(dismissed=True))]))
        row.addWidget(self.button("Mark all read", self.mark_all))
        inbox.addLayout(row)
        self.schedule = QWidget()
        self.pages.addWidget(self.schedule)
        schedule = QVBoxLayout(self.schedule); schedule.setContentsMargins(0,0,0,0)
        self.broadcasts = QListWidget()
        self.broadcasts.setItemDelegate(NotificationDelegate(self, self.broadcasts))
        self.broadcasts.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.broadcasts.itemActivated.connect(self.open_broadcast)
        schedule.addWidget(self.broadcasts, 1)
        row = QHBoxLayout()
        row.addWidget(self.button("Open anime", self.open_broadcast))
        row.addWidget(self.button("Refresh schedule", self.refresh_schedule))
        schedule.addLayout(row)
        self.clock = QTimer(self); self.clock.setInterval(1000)
        self.clock.timeout.connect(self.broadcasts.viewport().update)
        self.report = WeeklyReportPage(self)
        self.pages.addWidget(self.report)
        row = QHBoxLayout()
        self.settings_button = self.button("Preferences", self.settings)
        self.settings_button.setEnabled(False)
        row.addWidget(self.settings_button); row.addStretch()
        close = self.button("Close", self.accept); close.setObjectName("primaryAction")
        row.addWidget(close); self.body.addLayout(row)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.writer = LatestTask(self); self.writer.completed.connect(self.written)
        owner.bridge.privacy_changed.connect(self._account_event)
        owner.bridge.library_loaded.connect(self.schedule_changed)
        owner._notifications.changed.connect(self.refresh_inbox)
        self.search.textChanged.connect(self.load); self.category.currentIndexChanged.connect(self.load)
        self.unread.toggled.connect(self.load)
        if self.current_account():
            self.load()
        else:
            self.pages.setEnabled(False)
            for button in self.tabs.buttons():
                button.setEnabled(False)

    def current_account(self):
        controller = self.owner.controller
        if not super().current_account() or self.account != controller.active_anilist_account:
            return False
        if controller.privacy.blocked("notifications") or self.epoch != controller.privacy.epoch:
            self.notice.setText("Notifications paused by Incognito. Reopen after changing privacy settings.")
            return False
        return True

    def _account_event(self, *_):
        if not self.current_account():
            if self.pref_dialog:
                self.pref_dialog.reject()
            self.results.clear(); self.broadcasts.clear(); self.report.content.hide()
            self.reject()

    def hideEvent(self, event):
        self.clock.stop()
        super().hideEvent(event)

    def on_page(self, page):
        return self.pages.currentWidget() is page

    def switch(self, index, week=None):
        if not self.current_account():
            return
        self.tabs.button(index).setChecked(True)
        self.pages.setCurrentIndex(index)
        self.clock.stop()
        if self.on_page(self.inbox):
            self.load()
        elif self.on_page(self.schedule):
            self.schedule_changed()
        else:
            self.report.load(week)

    def refresh_inbox(self):
        if self.isVisible() and self.on_page(self.inbox):
            self.load()

    def refresh_schedule(self):
        if self.current_account() and self.account:
            self.notice.setText("Refreshing AniList schedule…")
            self.owner._refresh_airing()

    def schedule_changed(self, *_):
        if not self.on_page(self.schedule) or not self.current_account():
            return
        self.clock.stop()
        entries, planning, updated = schedule_snapshot(self.owner)
        rows = upcoming(entries, planning, hide_adult=self.hide_adult)
        selected = self.broadcasts.currentItem()
        selected = selected.data(Qt.UserRole)["body"]["media"] if selected else None
        self.broadcasts.clear()
        for entry in rows[:200]:
            at = entry["next_airing_at"]
            label = "Season premiere" if entry["premiere"] else f"Episode {entry['next_airing_episode']}"
            message = f"{label} · {broadcast_time(at)}"
            key = f"anilist:ANIME:{entry['anilist_id']}"
            body = {"category": "seasons" if entry["premiere"] else "airing", "title": entry["title"],
                    "message": message, "read": True, "airing_at": at, "media": key}
            item = QListWidgetItem(f"{entry['title']}\n{message}")
            item.setData(Qt.UserRole, {"body": body, "live": True})
            self.broadcasts.addItem(item)
            if key == selected:
                self.broadcasts.setCurrentItem(item)
        if rows:
            self.clock.start()
            text = "AniList broadcasts · Local time · Streaming availability may differ."
            if not updated or time.time()-updated > MAX_AGE:
                text += " Cached schedule. Refresh to enable reminders."
        elif self.account:
            text = "No scheduled episodes in Watching or season premieres in Planning."
        else:
            text = "Select an AniList account to follow upcoming broadcasts."
        self.notice.setText(text + (" " + self.owner._airing_error if self.owner._airing_error else ""))

    def open_broadcast(self, *_):
        item = self.broadcasts.currentItem()
        if item and self.current_account():
            self.open_media(item.data(Qt.UserRole)["body"])

    def open_media(self, body):
        key = MediaKey.parse(body["media"])
        self.accept()
        self.owner._open_anime({"anilist_id": key.anilist_id, "media_type": key.kind.value, "title": body["title"]})

    def center(self):
        return NotificationCenter(PrivateStore(self.path, self.account), hide_adult=self.hide_adult)

    def load(self, *_):
        if not self.current_account():
            return
        self.request += 1
        category, query, unread = self.category.currentData(), self.search.text(), self.unread.isChecked()
        def read():
            center = self.center()
            return {"rows": center.records(category=category, query=query, unread=unread), "prefs": center.preferences()}
        self.task.submit(self.request, read)

    def loaded(self, request, result):
        if request != self.request or not self.current_account():
            return
        self.values = result.get("prefs")
        self.settings_button.setEnabled(bool(self.values) and not self.writer.running)
        if not self.on_page(self.inbox):
            return
        selected = self.results.currentItem()
        selected = selected.data(Qt.UserRole)["identity"] if selected else None
        scroll = self.results.verticalScrollBar().value()
        self.results.clear()
        rows = result.get("rows", [])
        self.notice.setText(result.get("error") or (f"{len(rows)} notifications · newest 200 shown" if rows else "You're all caught up."))
        for row in rows:
            body = row["body"]
            item = QListWidgetItem(("" if body["read"] else "● ")+body["title"]+"\n"+body["message"])
            item.setData(Qt.UserRole, row); self.results.addItem(item)
            if row["identity"] == selected:
                self.results.setCurrentItem(item)
        self.results.verticalScrollBar().setValue(scroll)

    def write(self, callback):
        if self.current_account() and not self.writer.running:
            self.settings_button.setEnabled(False)
            controller = self.owner.controller
            def work():
                if self.generation == controller._account_generation and self.epoch == controller.privacy.epoch:
                    return callback() or {}
                return {}
            self.writer.submit(self.generation, work)

    def written(self, token, result):
        if token == self.owner.controller._account_generation and self.current_account():
            self.settings_button.setEnabled(bool(self.values))
            if isinstance(result, dict) and result.get("error"):
                self.notice.setText(result["error"])
            else:
                if isinstance(result, dict) and "lead" in result:
                    airing = self.owner._airing_reminders
                    if airing.account == self.account.casefold():
                        airing.configure(result["enabled"], result["lead"])
                        self.owner._render_airing()
                    self.owner._notifications.reports_checked = None
                self.owner._notifications.last_poll = 0
                self.owner._notifications.refresh()
                self.load()

    def change(self, **values):
        item = self.results.currentItem()
        if item:
            row = item.data(Qt.UserRole)
            self.write(lambda: self.center().change(row["identity"], row["revision"], **values))

    def mark_all(self):
        self.write(lambda: self.center().mark_all_read())

    def activate(self, *_):
        item = self.results.currentItem()
        if not item or not self.current_account():
            return
        row = item.data(Qt.UserRole); body = row["body"]
        self.change(read=True)
        owner = self.owner
        if body["action"] == "media" and body.get("media"):
            self.open_media(body)
        elif body["action"] == "weekly":
            try:
                start = date.fromisoformat(body["week_start"])
            except (KeyError, ValueError, TypeError):
                start = None
            self.switch(2, start)
        elif body["action"] == "queue":
            owner._open_organization()
        elif body["action"] == "sync":
            from .library_pending import LibraryPendingDialog
            dialog = LibraryPendingDialog(owner); dialog.exec(); dialog.deleteLater()
        elif body["action"] == "anime_sync":
            from .sync_queue import open_sync_queue
            open_sync_queue(owner)
        elif body["action"] == "diagnostics":
            owner._open_detection_diagnostics()
        elif body["action"] == "insights":
            owner._open_insights()
        elif body["action"] in {"updates", "account"}:
            self.accept(); owner._navigate(owner._settings_tab_index)

    def settings(self):
        if not self.current_account() or not self.values or self.writer.running:
            return
        values = self.values
        dialog = self.pref_dialog = QDialog(self); dialog.setWindowTitle("Notification preferences")
        dialog.setStyleSheet(f"QDialog {{background:{colors(self.owner)['background'].name()};}}")
        form = QFormLayout(dialog)
        desktop = QCheckBox("Desktop notifications for this account"); desktop.setChecked(values["desktop"]); form.addRow(desktop)
        hide = QCheckBox("Hide details on desktop"); hide.setChecked(values["hide_previews"]); form.addRow(hide)
        desktop.toggled.connect(hide.setEnabled); hide.setEnabled(desktop.isChecked())
        quiet = QCheckBox("Quiet hours for desktop delivery"); quiet.setChecked(values["quiet"]); form.addRow(quiet)
        start, end = QSpinBox(), QSpinBox()
        hours = QHBoxLayout()
        for widget, key in ((start, "quiet_start"), (end, "quiet_end")):
            widget.setRange(0, 23); widget.setValue(values[key]); widget.setSuffix(":00")
            widget.setAccessibleName(key.replace("_", " ").title())
            quiet.toggled.connect(widget.setEnabled); widget.setEnabled(quiet.isChecked())
            hours.addWidget(widget)
        form.addRow("Start / end (local)", hours)
        lead = QComboBox()
        for label, minutes in (("At airing time", 0), ("15 minutes before", 15), ("1 hour before", 60)):
            lead.addItem(label, minutes)
        airing = self.owner._airing_reminders
        lead.setEnabled(bool(self.account) and airing.account == self.account.casefold())
        lead.setCurrentIndex(lead.findData(airing.preferences()["lead_minutes"]) if lead.isEnabled() else 1)
        form.addRow("Episode reminders", lead)
        season = QComboBox()
        for days in (1, 7, 14, 30):
            season.addItem(f"{days} day{'s' if days > 1 else ''} before", days)
        season.setCurrentIndex(season.findData(values["season_days"]))
        form.addRow("Season premieres", season)
        checks = {}
        grid = QGridLayout()
        for i, category in enumerate(CATEGORIES):
            checkbox = QCheckBox(LABELS.get(category, category.title())); checkbox.setChecked(category not in values["disabled"])
            grid.addWidget(checkbox, i//2, i%2); checks[category] = checkbox
        form.addRow("Inbox categories", grid)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); form.addRow(buttons)
        if dialog.exec() and self.current_account():
            value = preferences({"desktop": desktop.isChecked(), "quiet": quiet.isChecked(), "quiet_start": start.value(),
                                 "season_days": season.currentData(), "hide_previews": hide.isChecked(),
                                 "quiet_end": end.value(), "disabled": [key for key, widget in checks.items() if not widget.isChecked()]})
            minutes = lead.currentData()
            enabled = value["desktop"] and not {"airing", "releases"}.issubset(value["disabled"])
            def save():
                self.center().store.put("workspace", "notifications", value)
                return {"lead": minutes, "enabled": enabled}
            self.write(save)
        self.pref_dialog = None
        dialog.deleteLater()
