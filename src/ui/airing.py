"""Next-airing dashboard shared by all three layouts."""
import time
from datetime import datetime

from PySide6.QtCore import Qt, QSize, QRectF, Signal, QSignalBlocker, QTimer
from PySide6.QtGui import QColor, QFont, QPen, QPainter
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QListWidget,
                              QListWidgetItem, QComboBox, QCheckBox, QPushButton, QSizePolicy,
                              QStyledItemDelegate, QStyle)

from ..core.airing import countdown, GRACE, MAX_AGE
from .theme_art import surface_color
from .sidebar import colors, font
from .poster import draw_filled_pixmap
from .details import artwork_placeholder


class AiringDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        owner = option.widget.window()
        c = colors(owner); entry = index.data(Qt.UserRole) or {}
        painter.save(); painter.setRenderHint(QPainter.Antialiasing)
        area = QRectF(option.rect).adjusted(2, 5, -2, -5)
        selected = bool(option.state & (QStyle.State_Selected | QStyle.State_HasFocus))
        painter.setPen(QPen(c["accent"] if selected else c["edge"],1)); painter.setBrush(c["surface"])
        painter.drawRoundedRect(area,16,16)
        art = QRectF(area.left()+14,area.top()+10,76,114)
        artwork_placeholder(painter,art,owner._applied_theme=="light")
        url = entry.get("cover") or entry.get("cover_url") or entry.get("anilist_cover")
        if url:
            image = owner._images.get(owner._cover_cache_path(url),152,228)
            if image.isNull(): owner._request_library_poster(url)
            else: draw_filled_pixmap(painter,art,image,10)
        x = art.right()+28; wide = area.width() >= 740
        width = max(1,int(area.right()-x-(295 if wide else 16)))
        painter.setPen(Qt.NoPen); painter.setBrush(c["accent"])
        painter.drawRoundedRect(QRectF(x-14,area.top()+30,3,56),1.5,1.5)
        painter.setFont(font(owner,20 if wide else 16,True)); painter.setPen(c["text"])
        painter.drawText(QRectF(x,area.top()+22,width,32),Qt.AlignVCenter,
            painter.fontMetrics().elidedText(entry.get("title") or "Unknown",Qt.ElideRight,width))
        local = datetime.fromtimestamp(entry["next_airing_at"]).astimezone().strftime("%a %d %b · %H:%M %Z")
        subtitle = f'Episode {entry["next_airing_episode"]}  ·  {local}'
        painter.setFont(font(owner,12)); painter.setPen(c["muted"])
        painter.drawText(QRectF(x,area.top()+60,width,24),Qt.AlignVCenter,
            painter.fontMetrics().elidedText(subtitle,Qt.ElideRight,width))
        remaining = max(0,int(entry["next_airing_at"]-time.time()))
        days, seconds = divmod(remaining,86400); hours, seconds = divmod(seconds,3600); minutes, seconds = divmod(seconds,60)
        clock = f"{days:02}d   {hours:02}h   {minutes:02}m   {seconds:02}s"
        if wide:
            start = area.right()-275
            painter.setPen(c["edge"]); painter.drawLine(int(start-20),int(area.top()+30),int(start-20),int(area.bottom()-30))
            painter.setPen(c["muted"]); painter.drawText(QRectF(start,area.top()+24,260,24),Qt.AlignVCenter,
                                                        "Airs in" if remaining else "Scheduled broadcast reached")
            painter.setFont(font(owner,24,True)); painter.setPen(c["text"])
            painter.drawText(QRectF(start,area.top()+57,260,40),Qt.AlignVCenter,clock if remaining else "Aired")
        else:
            painter.setFont(font(owner,13,True)); painter.setPen(c["accent"].lighter(125))
            painter.drawText(QRectF(x,area.top()+93,width,24),Qt.AlignVCenter,
                             clock if remaining else "Scheduled broadcast reached")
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
        title.setStyleSheet("font-size:26px;font-weight:700;")
        self.summary = QLabel(); self.summary.setObjectName("subLabel")
        self.summary.setWordWrap(True); self.summary.setTextFormat(Qt.PlainText); body.addWidget(self.summary)
        controls = QHBoxLayout()
        self.range = QComboBox()
        for label, days in (("Next 7 days", 7), ("Next 24 hours", 1), ("All scheduled", 0)):
            self.range.addItem(label, days)
        self.range.setCurrentIndex(2)
        self.range.currentIndexChanged.connect(self.render)
        controls.addWidget(self.range); controls.addStretch()
        refresh = QPushButton("Refresh schedule"); refresh.clicked.connect(self.refresh_requested)
        controls.addWidget(refresh); body.addLayout(controls)
        self.list = QListWidget(); self.list.setObjectName("airingList")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setItemDelegate(AiringDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setSpacing(4); self.list.setMinimumHeight(150)
        self.list.setStyleSheet("QListWidget {background:transparent;border:0;outline:0;} QListWidget::item {padding:0;}")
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
        self.clock = QTimer(self); self.clock.setInterval(1000)
        self.clock.timeout.connect(self.list.viewport().update)

    def showEvent(self, event):
        self.clock.start(); super().showEvent(event)

    def hideEvent(self, event):
        self.clock.stop(); super().hideEvent(event)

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
            item.setSizeHint(QSize(0, 144)); item.setToolTip(text); self.list.addItem(item)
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
