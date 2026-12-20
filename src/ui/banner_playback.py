"""Playback estimates are display-only. Only the browser can confirm a seek."""
import math
import time
from datetime import datetime
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QTimer, QLocale, QTime, QLineF, QRectF, Signal, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QProgressBar, QHBoxLayout, QVBoxLayout, QPushButton, QWidget

from ..core.media_identity import media_id
from ..core.playback import episode_number
from ..discord.rpc import format_seconds
from ..urlnav import increment_episode_url, _EP_RE, _TRAILING_NUM
from .details import text
from .motion import duration
from .overview_rows import motion_enabled


def finite(n):
    return type(n) in (float, int) and math.isfinite(n)


def next_url(entry):
    """Only advance a known episode number, never a provider's opaque video ID."""
    number = episode_number(entry.get("episode"))
    total = episode_number(entry.get("episodes_total"))
    next_airing = episode_number(entry.get("next_airing_episode"))
    if not number or (total and number >= total) or (next_airing and number + 1 >= next_airing):
        return None
    url = entry.get("url") or ""
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password:
            return None
    except ValueError:
        return None
    matches = list(_EP_RE.finditer(url))
    match = matches[-1] if matches else _TRAILING_NUM.search(url)
    if (not match or episode_number(match[1]) != number
            or match.start(1) < len(parts.scheme) + 3 + len(parts.netloc)):
        return None
    return increment_episode_url(url)


def player_action(owner, entry, seconds=None):
    point = None
    if seconds is not None:
        point = {"media": f"anilist:ANIME:{entry['anilist_id']}", "unit": str(entry.get("episode")),
                 "url": entry["url"], "timestamp": max(0, min(seconds, entry["duration"]-.1)),
                 "duration": entry["duration"]}
    return owner.controller.request_player_action("seekTo" if point else "togglePause",
                                                 entry["_account_generation"], point, expected=entry)


class ResumeRequest:
    """A single explicit Watch action, valid only for the selected local recording."""
    def __init__(self, owner, entry, url):
        ctrl = owner.controller
        self.session = ctrl._account_generation, ctrl.privacy.epoch
        self.target = media_id(entry), str(entry.get("episode")), url
        self.position = entry["current_time"]
        self.length = entry["duration"]
        self.expires = time.monotonic() + 90
        self.previous = (owner._current_payload or {}).get("_player_target")

    @staticmethod
    def create(owner, entry, url):
        ctrl = owner.controller
        if (not owner.cfg.data.resume_position or ctrl.privacy.active() or owner.cfg.data.privacy_mode
                or not media_id(entry) or not entry.get("episode") or not entry.get("url")
                or entry.get("resume_kind") in ("next", "caught_up")):
            return None
        rows = ctrl.watchlog.history(ctrl.recent.items(), copy_result=False)
        for row in rows:
            if (row.get("history_source") == "Local" and media_id(row) == media_id(entry)
                    and str(row.get("episode")) == str(entry["episode"]) and row.get("url") == entry["url"]):
                pos, length = row.get("current_time"), row.get("duration")
                if finite(pos) and finite(length) and 0 < pos < length - .1:
                    return ResumeRequest(owner, dict(row, anilist_id=media_id(entry)), url)
                break
        return None

    def apply(self, owner, entry):
        ctrl = owner.controller
        if (time.monotonic() > self.expires or self.session != (ctrl._account_generation, ctrl.privacy.epoch)
                or ctrl.privacy.active() or owner.cfg.data.privacy_mode or not owner.cfg.data.resume_position):
            return True
        if (not entry.get("player_ready") or entry.get("seeking") or not entry.get("duration")
                or (self.previous and self.previous == entry.get("_player_target"))
                or self.target != (media_id(entry), str(entry.get("episode")), entry.get("url"))):
            return False
        # A different cut, a site that already restored the playhead, or a
        # viewer who has started watching elsewhere should never be rewound.
        current = entry.get("current_time")
        if (abs(entry["duration"] - self.length) <= 2 and finite(current)
                and current <= 15 and current < self.position < entry["duration"]):
            try:
                player_action(owner, entry, self.position)
            except ValueError:
                return False
        return True


class SeekBar(QProgressBar):
    seek = Signal(float)
    preview = Signal(float)

    def __init__(self):
        super().__init__()
        self.setObjectName("episodePosition")
        self.setAccessibleName("Episode playback position")
        self.setRange(0, 1000)
        self.setFixedHeight(22)
        self.setTextVisible(False)
        self.length = self.position = self.display = 0.
        self.drag = None
        self.animation = QVariantAnimation(self)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        self.animation.valueChanged.connect(self._draw_at)
        self.interactive(False)

    def interactive(self, enabled):
        self.available = enabled
        self.setCursor(Qt.PointingHandCursor if enabled else Qt.ArrowCursor)
        self.setFocusPolicy(Qt.StrongFocus if enabled else Qt.NoFocus)
        self.setToolTip("Click or drag to seek · ← / → 10 seconds" if enabled else "")
        if not enabled:
            self.drag = None

    def _draw_at(self, ratio):
        self.display = ratio
        self.update()

    def sync(self, position, length, animate):
        ratio = position / length
        self.position, self.length = position, length
        self.setValue(round(1000 * ratio))
        self.animation.stop()
        if animate and self.isVisible() and motion_enabled(self) and abs(ratio-self.display) > .0001:
            self.animation.setDuration(duration(self.window().cfg.data, 230))
            self.animation.setStartValue(self.display)
            self.animation.setEndValue(ratio)
            self.animation.start()
        else:
            self._draw_at(ratio)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        light = self.window()._applied_theme == "light"
        ink = QColor("#181627" if light else "#ffffff")
        ink.setAlpha(62)
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        y = self.height()/2
        bar = QRectF(5, y-3, self.width()-10, 6)
        p.drawRoundedRect(bar, 3, 3)
        fraction = self.drag/self.length if self.drag is not None and self.length else self.display
        bar.setWidth(bar.width() * fraction)
        p.setBrush(QColor(self.window().cfg.data.accent))
        p.drawRoundedRect(bar, 3, 3)
        if self.available:
            r = 5 if self.underMouse() or self.hasFocus() or self.drag is not None else 3.5
            p.setBrush(QColor("#272339" if light else "#ffffff"))
            p.drawEllipse(QRectF(bar.right()-r, y-r, r*2, r*2))
        p.end()

    def point(self, event):
        return self.length * max(0, min(1, (event.position().x()-5)/max(1, self.width()-10)))

    def mousePressEvent(self, event):
        if self.available and event.button() == Qt.LeftButton:
            self.drag = self.point(event)
            self.preview.emit(self.drag)
            self.update()
        else:
            event.ignore()

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.drag = self.point(event)
            self.preview.emit(self.drag)
            self.update()

    def mouseReleaseEvent(self, event):
        if self.drag is not None and event.button() == Qt.LeftButton:
            self.drag = None
            self.seek.emit(self.point(event))
            self.update()

    def keyPressEvent(self, event):
        if self.available and event.key() in (Qt.Key_Left, Qt.Key_Right):
            self.seek.emit(self.position + (10 if event.key() == Qt.Key_Right else -10))
        else:
            super().keyPressEvent(event)


class FinishStamp(QWidget):
    """A small clock and end time, paired with actual wall time remaining."""
    def __init__(self):
        super().__init__()
        line = QHBoxLayout(self)
        line.setContentsMargins(21, 0, 0, 0)
        line.setSpacing(10)
        self.ends = text("", "episodeClock")
        self.left = text("", "cinemaMuted")
        for label in (self.ends, self.left):
            label.setWordWrap(False)
            line.addWidget(label)
        line.addStretch()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(self.ends.palette().windowText().color(), 1.4, Qt.SolidLine, Qt.RoundCap))
        p.translate(8, self.height()/2)
        p.drawEllipse(QRectF(-6, -6, 12, 12))
        p.drawLine(QLineF(0, -3.3, 0, 0))
        p.drawLine(QLineF(0, 0, 2.4, 1.5))
        p.end()

    def render_time(self, remaining, paused, now):
        if remaining <= 0:
            self.ends.setText("Finished")
            self.left.clear()
            return
        end = datetime.fromtimestamp(now + remaining)
        stamp = QLocale().toString(QTime(end.hour, end.minute), QLocale.ShortFormat)
        if end.date() != datetime.fromtimestamp(now).date():
            stamp = f"{end:%a} {stamp}"
        self.ends.setText("Paused" if paused else f"Ends at {stamp}")
        self.left.setText(f"·  {format_seconds(math.ceil(remaining))} left")


class BannerPlayback(QWidget):
    def __init__(self, hero):
        super().__init__()
        self.hero = hero
        self.entry = {}
        self.command = None
        self.setMaximumWidth(476)
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(4)
        line = QHBoxLayout()
        line.setSpacing(12)
        self.bar = SeekBar()
        self.bar.seek.connect(self.send)
        self.bar.preview.connect(self.preview)
        self.clock = text("", "episodeClock")
        self.clock.setWordWrap(False)
        line.addWidget(self.bar, 1)
        line.addWidget(self.clock)
        body.addLayout(line)
        self.stamp = FinishStamp()
        body.addWidget(self.stamp)
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self.tick)
        self.remote = QWidget()
        buttons = QHBoxLayout(self.remote)
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        self.back = QPushButton("−10")
        self.play = QPushButton("Pause")
        self.forward = QPushButton("+10")
        self.next = QPushButton("Next episode")
        for b, label in ((self.back,"Rewind 10 seconds"), (self.play,"Play or pause"),
                         (self.forward,"Forward 10 seconds"), (self.next,"Open next episode")):
            b.setObjectName("bannerControl")
            b.setAccessibleName(label)
            b.setToolTip(label)
            b.setCursor(Qt.PointingHandCursor)
            buttons.addWidget(b)
        self.play.setObjectName("bannerPlay")
        self.play.setMinimumWidth(82)
        self.play.clicked.connect(lambda: self.send())
        self.back.clicked.connect(lambda: self.send(self.bar.position-10))
        self.forward.clicked.connect(lambda: self.send(self.bar.position+10))
        self.next.clicked.connect(self.open_next)
        self.remote.hide()
        self.hide()

    def open_next(self):
        owner = self.window()
        if (self.entry and self.entry is owner._current_payload and next_url(self.entry)
                and self.hero.overview.workspace.session == self.hero.overview.workspace.current()
                and not owner.controller.privacy.active()):
            owner._next_episode()

    def send(self, seconds=None):
        if self.command or not self.entry.get("player_ready"):
            return
        try:
            self.command = player_action(self.window(), self.entry, seconds)
            self.ready(False)
            self.timer.start(350)
        except ValueError as exc:
            self.stamp.ends.setText(str(exc))
        self.preview(self.bar.position)

    def ready(self, enabled):
        self.bar.interactive(enabled)
        for button in (self.back, self.forward, self.play):
            button.setEnabled(enabled)

    def sync(self, entry):
        length, position = entry.get("duration"), entry.get("current_time")
        valid = finite(length) and finite(position) and 0 < length <= 864000
        same = bool(self.entry) and all(self.entry.get(k) == entry.get(k)
                for k in ("anilist_id","episode","url","session_start","_account_generation","_privacy_epoch","_player_target"))
        if not same:
            self.command = self.bar.drag = None
        if not same or entry is not self.entry:
            self.observed = entry.get("_observed_at", time.monotonic())
        self.entry = entry
        self.setVisible(valid)
        remote = bool(valid and entry.get("player_ready"))
        for b in (self.back, self.play, self.forward):
            b.setVisible(remote)
        self.play.setText("Play" if entry.get("paused") else "Pause")
        self.ready(remote and not self.command)
        self.link = next_url(entry)
        self.next.setVisible(bool(self.link))
        if not valid:
            self.set_prompt(False)
        self.remote.setVisible(remote or bool(self.link))
        self.timer.stop()
        if not valid:
            self.clock.clear()
            self.stamp.ends.clear()
            self.stamp.left.clear()
            self.bar.animation.stop()
            self.bar.reset()
            self.bar.setAccessibleDescription("")
            return
        self.tick(same)

    def set_prompt(self, prompt):
        number = episode_number(self.entry.get("episode")) + 1
        self.next.setText(f"Up next · Ep {number}  ›" if prompt else "Next episode")
        if bool(self.next.property("upNext")) != prompt:
            self.next.setProperty("upNext", prompt)
            self.next.style().unpolish(self.next)
            self.next.style().polish(self.next)
        self.next.setAccessibleName(f"Open episode {number}" if self.link else "Open next episode")

    def preview(self, seconds):
        stamp = f"{format_seconds(seconds)} / {format_seconds(self.entry['duration'])}"
        self.clock.setText(stamp)
        self.bar.setAccessibleDescription(stamp)

    def tick(self, animate=True):
        e = self.entry
        if not e or self.isHidden():
            self.timer.stop()
            return
        owner = self.window()
        rate = e.get("playback_rate")
        rate = rate if finite(rate) and .1 <= rate <= 16 else 1
        elapsed = time.monotonic() - self.observed
        stopped = e.get("paused") or e.get("seeking")
        stale = elapsed > max(12, owner.cfg.data.poll_interval_seconds*3)
        seconds = e["current_time"] + (0 if stopped or stale else max(0, elapsed)*rate)
        position = max(0, min(seconds, e["duration"]))
        remaining = (e["duration"] - position) / rate
        self.bar.sync(position, e["duration"], animate)
        if self.bar.drag is None:
            self.preview(position)
        self.stamp.render_time(remaining, stopped, time.time())
        if e.get("seeking"):
            self.stamp.ends.setText("Seeking…")
        if stale and not stopped:
            self.stamp.ends.setText("Waiting for player")
        if self.link:
            self.set_prompt(owner.cfg.data.next_episode_prompt and remaining <= 60 and not stale)
        if self.command:
            result = owner.controller.player_commands.result(self.command)
            if result["status"] in ("done", "error"):
                self.command = None
                if result["status"] == "error":
                    owner._notify("Player", result["error"] or "The player did not confirm the command.")
        enabled = bool(e.get("player_ready") and not self.command and not stale)
        if self.bar.available != enabled:
            self.ready(enabled)
        if self.isVisible() and not owner.isMinimized() and (self.command or not (stopped or stale or remaining <= 0)):
            interval = 350 if self.command else 1000
            if not self.timer.isActive() or self.timer.interval() != interval:
                self.timer.start(interval)
        else:
            self.timer.stop()

    def hideEvent(self, event):
        self.timer.stop()
        self.bar.animation.stop()
        self.bar.drag = None
        super().hideEvent(event)
