"""Searchable account inbox and category/quiet-hour controls."""
import time
from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import QPainter, QPen, QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QSpinBox, QStyledItemDelegate, QStyle)
from .workspace_widgets import AccountDialog
from .tasks import LatestTask
from ..core.notifications import NotificationCenter, CATEGORIES, preferences
from ..core.private_store import PrivateStore
from ..core.media import MediaKey
from .sidebar import colors, font
from .modern import navigation_icon


class NotificationDelegate(QStyledItemDelegate):
    def __init__(self, dialog):
        super().__init__(dialog.results); self.dialog = dialog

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
        icon = navigation_icon({"airing":2, "recaps":4, "sync":5, "queue":3}.get(category,6), c["muted"].name())
        icon.paint(p, icon_rect.adjusted(10,10,-10,-10).toRect())
        x = icon_rect.right()+18; width = max(1,int(rect.right()-x-16))
        p.setPen(c["text"]); p.setFont(font(self.dialog,15,True))
        p.drawText(QRectF(x,rect.top()+14,width,24),Qt.AlignVCenter,
                   p.fontMetrics().elidedText(body.get("title",""),Qt.ElideRight,width))
        p.setFont(font(self.dialog,12)); p.setPen(c["muted"])
        p.drawText(QRectF(x,rect.top()+41,width,44),Qt.TextWordWrap,body.get("message",""))
        p.restore()


class NotificationDialog(AccountDialog):
    def __init__(self, owner):
        super().__init__(owner, "Notifications")
        self.path = owner.controller.reading_tracker.path; self.request = 0
        row = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search notifications")
        self.category = QComboBox(); self.category.addItem("All categories", "")
        for category in CATEGORIES:
            self.category.addItem(category.title(), category)
        self.unread = QCheckBox("Unread only")
        row.addWidget(self.search, 1); row.addWidget(self.category); row.addWidget(self.unread); self.body.addLayout(row)
        self.results = QListWidget(); self.results.setWordWrap(True); self.body.addWidget(self.results, 1)
        self.results.setItemDelegate(NotificationDelegate(self))
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.itemActivated.connect(self.activate)
        row = QHBoxLayout()
        row.addWidget(self.button("Open", self.activate))
        row.addWidget(self.menu_button("Selected", [("Mark read", lambda: self.change(read=True)),
            ("Mark unread", lambda: self.change(read=False)), ("Snooze 1 hour", lambda: self.change(snoozed_until=time.time()+3600)),
            ("Dismiss", lambda: self.change(dismissed=True))]))
        row.addWidget(self.button("Mark all read", self.mark_all))
        self.body.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(self.button("Preferences", self.settings)); row.addStretch()
        close = self.button("Close", self.accept); close.setObjectName("primaryAction")
        row.addWidget(close); self.body.addLayout(row)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.writer = LatestTask(self); self.writer.completed.connect(self.written)
        self.search.textChanged.connect(self.load); self.category.currentIndexChanged.connect(self.load)
        self.unread.toggled.connect(self.load); self.load()

    def center(self):
        return NotificationCenter(PrivateStore(self.path, self.account))

    def load(self, *_):
        if not self.current_account():
            return
        self.request += 1
        category, query, unread = self.category.currentData(), self.search.text(), self.unread.isChecked()
        self.task.submit(self.request, lambda: {"rows": self.center().records(category=category, query=query, unread=unread)})

    def loaded(self, request, result):
        if request != self.request or not self.current_account():
            return
        self.results.clear()
        rows = result.get("rows", [])
        self.notice.setText(result.get("error") or (f"{len(rows)} notifications · newest 200 shown" if rows else "You're all caught up."))
        for row in rows:
            body = row["body"]
            item = QListWidgetItem(("" if body["read"] else "● ")+body["title"]+"\n"+body["message"])
            item.setData(Qt.UserRole, row); self.results.addItem(item)

    def write(self, callback):
        if self.current_account() and not self.writer.running:
            self.writer.submit(self.generation, lambda: (callback() or {}))

    def written(self, token, result):
        if token == self.owner.controller._account_generation:
            if isinstance(result, dict) and result.get("error"):
                self.notice.setText(result["error"])
            else:
                self.load()

    def change(self, **values):
        item = self.results.currentItem()
        if item:
            row = item.data(Qt.UserRole)
            self.write(lambda: self.center().change(row["identity"], row["revision"], **values))

    def mark_all(self):
        self.write(self.center().mark_all_read)

    def activate(self, *_):
        item = self.results.currentItem()
        if not item or not self.current_account():
            return
        row = item.data(Qt.UserRole); body = row["body"]
        self.change(read=True)
        owner = self.owner
        if body["action"] == "media" and body.get("media"):
            key = MediaKey.parse(body["media"])
            self.accept(); owner._open_anime({"anilist_id": key.anilist_id, "media_type": key.kind.value, "title": body["title"]})
        elif body["action"] == "queue":
            owner._open_organization()
        elif body["action"] == "sync":
            from .library_pending import LibraryPendingDialog
            dialog = LibraryPendingDialog(owner); dialog.exec(); dialog.deleteLater()
        elif body["action"] == "anime_sync":
            from .sync_queue import open_sync_queue
            open_sync_queue(owner)
        elif body["action"] == "reading":
            self.accept(); owner._navigate(owner._reading_tab_index)
        elif body["action"] == "diagnostics":
            owner._open_detection_diagnostics()
        elif body["action"] == "insights":
            owner._open_insights()
        elif body["action"] in {"updates", "account"}:
            self.accept(); owner._navigate(owner._settings_tab_index)

    def settings(self):
        if not self.current_account():
            return
        values = self.center().preferences()
        dialog = QDialog(self); dialog.setWindowTitle("Notification preferences")
        form = QFormLayout(dialog)
        desktop = QCheckBox("Optional desktop notifications"); desktop.setChecked(values["desktop"]); form.addRow(desktop)
        quiet = QCheckBox("Quiet hours for desktop delivery"); quiet.setChecked(values["quiet"]); form.addRow(quiet)
        start, end = QSpinBox(), QSpinBox()
        for widget, key in ((start, "quiet_start"), (end, "quiet_end")):
            widget.setRange(0, 23); widget.setValue(values[key]); form.addRow(key.replace("_", " ").title(), widget)
        checks = {}
        for category in CATEGORIES:
            checkbox = QCheckBox(category.title()); checkbox.setChecked(category not in values["disabled"])
            form.addRow(checkbox); checks[category] = checkbox
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); form.addRow(buttons)
        if dialog.exec():
            value = preferences({"desktop": desktop.isChecked(), "quiet": quiet.isChecked(), "quiet_start": start.value(),
                                 "quiet_end": end.value(), "disabled": [key for key, widget in checks.items() if not widget.isChecked()]})
            self.write(lambda: self.center().store.put("workspace", "notifications", value))
        dialog.deleteLater()
