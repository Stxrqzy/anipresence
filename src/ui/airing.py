"""Next-airing dashboard shared by all three layouts."""
import time
from datetime import datetime

from PySide6.QtCore import Qt, QSize, QRectF, Signal, QSignalBlocker
from PySide6.QtGui import QColor, QFont, QPen, QPainter
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QListWidget,
                              QListWidgetItem, QComboBox, QCheckBox, QPushButton, QSizePolicy,
                              QStyledItemDelegate, QStyle)

from ..core.airing import countdown, GRACE, MAX_AGE
from .theme_art import surface_color


class AiringDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        owner = option.widget.window()
        theme = getattr(owner, "_applied_theme", "dark")
        accent = getattr(getattr(owner, "cfg", None), "data", None)
        accent = QColor(accent.accent if accent else "#7c5cff")
        light = theme == "light"
        lines = (index.data(Qt.DisplayRole) or "").splitlines()
        if len(lines) < 3:
            return super().paint(painter, option, index)
        painter.save(); painter.setRenderHint(QPainter.Antialiasing)
        area = QRectF(option.rect).adjusted(2, 1, -2, -1)
        selected = bool(option.state & (QStyle.State_Selected | QStyle.State_HasFocus))
        painter.setPen(QPen(accent if selected else surface_color(theme, accent.name(), 3), 1))
        painter.setBrush(surface_color(theme, accent.name(), 2 if option.state & QStyle.State_MouseOver else 1))
        painter.drawRoundedRect(area, 12, 12)
        painter.setPen(Qt.NoPen); painter.setBrush(accent)
        painter.drawRoundedRect(QRectF(area.left()+1, area.top()+18, 3, area.height()-36), 1.5, 1.5)
        font = QFont(option.font); font.setWeight(QFont.DemiBold); font.setPointSizeF(11)
        painter.setFont(font); painter.setPen(QColor("#26232c" if light else "#f3f1f7"))
        width = max(1, int(area.width()-32)); x = area.left()+16
        painter.drawText(QRectF(x, area.top()+10, width, 24), Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(lines[0], Qt.ElideRight, width))
        font.setWeight(QFont.Normal); font.setPointSizeF(10); painter.setFont(font)
        painter.setPen(QColor("#625c6b" if light else "#bbb5c7"))
        for i, line in enumerate(lines[1:3]):
            painter.drawText(QRectF(x, area.top()+36+i*20, width, 20), Qt.AlignVCenter,
                             painter.fontMetrics().elidedText(line, Qt.ElideRight, width))
        painter.restore()


class AiringPanel(QWidget):
    activated = Signal(dict)
    refresh_requested = Signal()
    preferences_changed = Signal(bool, int)

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.entries = []
        self.account = ""
        self.updated_at = 0
        self.error = ""
        body = QVBoxLayout(self); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(12)
        title = QLabel("Next airing"); title.setObjectName("cardHeading"); body.addWidget(title)
        self.summary = QLabel(); self.summary.setObjectName("subLabel")
        self.summary.setWordWrap(True); self.summary.setTextFormat(Qt.PlainText); body.addWidget(self.summary)
        controls = QHBoxLayout()
        self.range = QComboBox()
        for label, days in (("Next 7 days", 7), ("Next 24 hours", 1), ("All scheduled", 0)):
            self.range.addItem(label, days)
        self.range.currentIndexChanged.connect(self.render)
        controls.addWidget(self.range); controls.addStretch()
        refresh = QPushButton("Refresh schedule"); refresh.clicked.connect(self.refresh_requested)
        controls.addWidget(refresh); body.addLayout(controls)
        self.list = QListWidget(); self.list.setObjectName("airingList")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setItemDelegate(AiringDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setSpacing(5); self.list.setMinimumHeight(150)
        self.list.itemActivated.connect(lambda item: self.activated.emit(item.data(Qt.UserRole)))
        body.addWidget(self.list, 1)
        self.enabled = QCheckBox("Desktop reminders for this account")
        body.addWidget(self.enabled)
        row = QHBoxLayout(); row.addWidget(QLabel("Notify me"))
        self.lead = QComboBox()
        for label, minutes in (("At airing time", 0), ("15 minutes before", 15), ("1 hour before", 60)):
            self.lead.addItem(label, minutes)
        row.addWidget(self.lead); row.addStretch(); body.addLayout(row)
        self.enabled.toggled.connect(self._preferences)
        self.lead.currentIndexChanged.connect(self._preferences)
        note = QLabel("AniList broadcast times · Your local timezone · Streaming availability may differ.\n"
                      "Reminders work while AniPresence is running, including in the tray.")
        note.setObjectName("subLabel"); note.setWordWrap(True); body.addWidget(note)

    def _preferences(self, *_):
        self.lead.setEnabled(self.enabled.isChecked() and bool(self.account))
        self.preferences_changed.emit(self.enabled.isChecked(), self.lead.currentData())

    def set_schedule(self, account, entries, preferences, updated_at=0, error=""):
        self.account, self.entries, self.updated_at, self.error = account, entries, updated_at, error
        with QSignalBlocker(self.enabled), QSignalBlocker(self.lead):
            self.enabled.setChecked(preferences["enabled"])
            self.lead.setCurrentIndex(self.lead.findData(preferences["lead_minutes"]))
        self.enabled.setEnabled(bool(account))
        self.lead.setEnabled(bool(account) and self.enabled.isChecked())
        self.render()

    def render(self, *_):
        now = time.time()
        days = self.range.currentData()
        selected = self.list.currentItem()
        selected = selected.data(Qt.UserRole) if selected else {}
        scroll = self.list.verticalScrollBar().value()
        self.list.clear()
        rows = [e for e in self.entries if e["next_airing_at"] >= now - GRACE
                and (not days or e["next_airing_at"] <= now + days * 86400)]
        for entry in rows:
            local = datetime.fromtimestamp(entry["next_airing_at"]).astimezone().strftime("%a %d %b · %H:%M %Z")
            text = (f'{entry.get("title") or "Unknown"}\n'
                    f'Episode {entry["next_airing_episode"]} · {countdown(entry["next_airing_at"], now)}\n{local}')
            item = QListWidgetItem(text); item.setData(Qt.UserRole, entry)
            item.setSizeHint(QSize(0, 86)); item.setToolTip(text); self.list.addItem(item)
            if (entry["anilist_id"], entry["next_airing_episode"]) == (
                    selected.get("anilist_id"), selected.get("next_airing_episode")):
                self.list.setCurrentItem(item)
        self.list.verticalScrollBar().setValue(scroll)
        if not self.account:
            text = "Add or select an AniList account to see upcoming episodes from its Watching list."
        elif not rows:
            text = f"{self.account} · No scheduled episodes in this range. Unannounced dates appear after AniList publishes them."
        else:
            text = f"{self.account} · {len(rows)} upcoming episode{'s' if len(rows) != 1 else ''} from your Watching list"
        if self.updated_at:
            text += " · Updated " + time.strftime("%H:%M", time.localtime(self.updated_at))
        if self.error:
            text += "\n" + self.error
        elif self.entries and (not self.updated_at or now - self.updated_at > MAX_AGE):
            text += "\nCached schedule · Refresh to enable timely reminders."
        self.summary.setText(text)
