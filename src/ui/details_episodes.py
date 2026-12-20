"""Compact episode rows and time-aware broadcast artwork."""
import time
from datetime import date, datetime

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QSizePolicy, QVBoxLayout

from ..core.airing import countdown
from .details import Artwork, excerpt, text
from .poster import draw_filled_pixmap


def local_time(stamp):
    return datetime.fromtimestamp(stamp).strftime("%b %d, %Y · %H:%M")


def broadcast(entry, schedule, number, air_date="", now=None):
    """Precise AniList times take precedence over date-only episode metadata."""
    now = time.time() if now is None else now
    stamp = schedule.get(number)
    if stamp:
        return stamp > now, local_time(stamp)
    try:
        day = date.fromisoformat(air_date)
    except (TypeError, ValueError):
        day = None
    label = day.strftime("%b %d, %Y") if day else ""
    if day and day > datetime.fromtimestamp(now).date():
        return True, label
    if schedule:
        # Episodes after the last announced broadcast may have no published date yet.
        return number > max(schedule) or any(n < number and t > now for n, t in schedule.items()), label
    status = entry.get("media_status") or entry.get("status")
    return status == "NOT_YET_RELEASED", label


class EpisodeStill(Artwork):
    def __init__(self, number):
        super().__init__()
        self.number = number
        self.upcoming = False
        self.clock = ""
        self.fraction = None
        self.setFixedSize(176, 100)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        area = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1b1d25"))
        p.drawRoundedRect(area, 12, 12)
        if not self.upcoming:
            pm = self.pixmap()
            if not pm.isNull():
                p.setOpacity(self.reveal.opacity(pm.cacheKey()))
                draw_filled_pixmap(p, area, pm, 12)
                p.setOpacity(1)
            if self.fraction and not self.watched:
                bar = QRectF(10, self.height() - 10, self.width() - 20, 4)
                p.fillRect(bar, QColor(0, 0, 0, 145))
                bar.setWidth(bar.width() * self.fraction)
                p.fillRect(bar, QColor(self.window().cfg.data.accent))
        else:
            font = p.font()
            font.setPixelSize(19 if self.width() >= 159 else 16)
            font.setBold(True)
            p.setFont(font)
            p.setPen(Qt.white)
            p.drawText(area.translated(0, 3), Qt.AlignCenter, self.clock)
            font.setBold(False)
            font.setPixelSize(12)
            p.setFont(font)
            p.setPen(QColor("#c1c3ce"))
            p.drawText(area.adjusted(0, 0, 0, -7), Qt.AlignBottom | Qt.AlignHCenter, "Unreleased")
        font = p.font()
        font.setPixelSize(12)
        font.setBold(True)
        p.setFont(font)
        label = f"Ep {self.number}"
        pill = QRectF(8, 8, p.fontMetrics().horizontalAdvance(label) + 16, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(8, 9, 13, 205))
        p.drawRoundedRect(pill, 11, 11)
        p.setPen(Qt.white)
        p.drawText(pill, Qt.AlignCenter, label)


class EpisodeCard(QAbstractButton):
    """The row plays an episode; the focused check edits progress independently."""
    def __init__(self, details, number):
        super().__init__()
        self.details, self.number = details, number
        self.clicked.connect(lambda: details.watch_episode(number))
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(116)
        row = QHBoxLayout(self)
        row.setContentsMargins(5, 8, 5, 8)
        row.setSpacing(14)
        self.art = EpisodeStill(number)
        row.addWidget(self.art)
        body = QVBoxLayout()
        body.setSpacing(4)
        body.setAlignment(Qt.AlignVCenter)
        self.title = text("", "cardHeading")
        self.date = text("", "cinemaMuted")
        self.description = text("", "cinemaMuted")
        for label in (self.title, self.date, self.description):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            body.addWidget(label)
        self.date.setStyleSheet("font-size:12px;")
        self.description.setStyleSheet("font-size:13px;")
        row.addLayout(body, 1)
        self.raw = None

    def set_metadata(self, row):
        self.art.url = row.get("episode_art") or ""
        if row.get("episode_title"):
            self.details._titles[self.number] = row["episode_title"]
        raw = (row.get("episode_title") or f"Episode {self.number}",
               row.get("episode_description") or "", row.get("episode_air_date") or "")
        if self.raw != raw:
            self.raw = raw
            self.refresh_time()

    def refresh_time(self):
        page = self.details
        art = self.art
        now = time.time()
        upcoming, when = broadcast(page.entry, page.schedule, self.number, self.raw[2], now)
        if upcoming:
            if hasattr(art, "episode_toggle"):
                art.episode_toggle.hide()
                art.episode_toggle.deleteLater()
                del art.episode_toggle
            art.watched = False
            stamp = page.schedule.get(self.number)
            art.clock = countdown(stamp, now).lower() if stamp else "TBA"
            detail = f"Airs {when}" if when else "Air date to be announced"
            status = "Unreleased · " + art.clock
        else:
            if not hasattr(art, "episode_toggle"):
                page.add_episode_toggle(art, self.number, page.progress_state)
            art.fraction = page.progress_state["episodes"].get(self.number, {}).get("fraction")
            status = "Watched" if art.watched else f"Resume · {art.fraction:.0%}" if art.fraction else "Not watched"
            detail = when
        self.setEnabled(not upcoming)
        self.setCursor(Qt.ArrowCursor if upcoming else Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus if upcoming else Qt.StrongFocus)
        art.upcoming = upcoming
        art.setAccessibleName(f"Episode {self.number} · {status}")
        self.setAccessibleName(f"{self.raw[0]} · {status} · {detail}")
        self.setToolTip("\n".join(filter(None, [self.raw[0], detail, status, self.raw[1]])))
        self.date.setText(detail)
        self.date.setVisible(bool(detail))
        self.fit_text()
        art.update()

    def fit_text(self):
        if not self.raw:
            return
        width = max(50, self.width() - self.art.width() - 24)
        self.title.setText(excerpt(self.title, self.raw[0], 2, width))
        desc = self.raw[1]
        if not desc and not self.art.upcoming:
            desc = "Description unavailable."
        self.description.setVisible(bool(desc))
        self.description.setText(excerpt(self.description, desc, 3 if self.date.isHidden() else 2, width))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.art.setFixedSize(min(178, max(130, int(self.width() * .42))), 100)
        self.fit_text()

    def paintEvent(self, event):
        if self.isEnabled() and (self.hasFocus() or self.underMouse()):
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(QColor(128, 128, 140, 32))
            p.setPen(QPen(QColor(self.window().cfg.data.accent)) if self.hasFocus() else Qt.NoPen)
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 14, 14)
