"""The Overview carousel consumes existing playback, library and visible row data."""
import math

from PySide6.QtCore import Qt, QRectF, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QHBoxLayout, QProgressBar, QPushButton, QVBoxLayout, QWidget

from ..core.media_identity import media_id, normalized_title
from ..core.spoilers import SpoilerPolicy
from ..discord.rpc import format_seconds
from .details import Artwork, Hero, ImageReveal, excerpt, text
from .home_sections import allowed
from .overview_rows import motion_enabled
from .poster import draw_filled_pixmap
from .theme_art import effects, surface_color, theme_art, theme_definition


def identity(entry):
    return media_id(entry) or normalized_title(entry.get("title"))


def features(playback, rows, library, hide_adult, limit=6):
    """Prefer live playback, then interleave sources so one shelf can't fill the banner."""
    sources = [(label, iter(entries)) for label, entries in rows if entries]
    sources.append(("FROM YOUR LIBRARY", (e for e in library
                   if e.get("status") not in {"DROPPED", "PAUSED"})))
    result, seen = [], set()

    def include(label, entry):
        if not entry.get("title") or not allowed(entry, hide_adult):
            return False
        key = identity(entry)
        if key in seen:
            return False
        seen.add(key)
        result.append((label, entry))
        return True

    if playback:
        include("PAUSED" if playback.get("paused") else "NOW WATCHING", playback)
    while len(result) < limit:
        count = len(result)
        for label, entries in sources:
            if len(result) >= limit:
                break
            for entry in entries:
                if include(label, entry):
                    break
        if len(result) == count:
            break
    return result


class FeaturedHero(Hero):
    def __init__(self, overview):
        super().__init__()
        self.overview = overview
        self.slides = []
        self.index = 0
        self.playing = None
        self.paused = False
        self._background_key = None
        self._background = QPixmap()
        self.reveal = ImageReveal(self)
        self.rotation = QTimer(self, interval=9000)
        self.rotation.timeout.connect(self.advance)
        self.setAccessibleName("Featured anime")
        body = QVBoxLayout(self)
        body.setContentsMargins(36, 36, 36, 36)
        body.setSpacing(14)
        self.eyebrow = text("", "heroStatus")
        self.logo = Artwork(fit=True)
        self.logo.setFixedHeight(106)
        self.logo.setMaximumWidth(440)
        self.title = text("", "overviewTitle")
        self.subtitle = text("", "detailSynopsis")
        body.addStretch()
        for widget in (self.eyebrow, self.logo, self.title, self.subtitle):
            body.addWidget(widget)
        self.timeline = QWidget()
        self.timeline.setMaximumWidth(450)
        line = QHBoxLayout(self.timeline)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(12)
        self.progress = QProgressBar()
        self.progress.setObjectName("episodePosition")
        self.progress.setRange(0, 1000)
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Episode playback position")
        self.clock = text("", "episodeClock")
        self.clock.setWordWrap(False)
        line.addWidget(self.progress, 1)
        line.addWidget(self.clock)
        body.addWidget(self.timeline)
        self.timeline.hide()
        self.button = QPushButton("Discover anime")
        self.button.setObjectName("cinemaPrimary")
        self.button.clicked.connect(overview.activate)
        body.addWidget(self.button, 0, Qt.AlignLeft)
        body.addStretch()
        self.controls = QWidget()
        nav = QHBoxLayout(self.controls)
        nav.setSpacing(8)
        nav.setContentsMargins(0, 0, 0, 0)
        self.previous = QPushButton("‹")
        self.next = QPushButton("›")
        self.toggle = QPushButton("Pause")
        self.counter = text("", "heroStatus")
        self.counter.setWordWrap(False)
        for button, label, step in ((self.previous, "Previous", -1), (self.next, "Next", 1)):
            button.setObjectName("overviewArrow")
            button.setAccessibleName(label + " featured anime")
            button.setToolTip(button.accessibleName())
            button.setFixedSize(40, 40)
            button.clicked.connect(lambda _, delta=step: self.move_slide(delta))
        self.toggle.clicked.connect(self.toggle_rotation)
        for widget in (self.previous, self.counter, self.next, self.toggle):
            nav.addWidget(widget)
        body.addWidget(self.controls, 0, Qt.AlignLeft)
        self.controls.hide()

    @property
    def selected(self):
        return self.slides[self.index][1] if self.slides else {}

    def reset(self):
        self.rotation.stop()
        self.reveal.animation.stop()
        self.slides = []
        self.playing = None
        self.index = 0
        self.url = self.logo.url = ""
        self._background_key = None
        self._background = QPixmap()
        self.update_position({})
        for label in (self.title, self.subtitle, self.eyebrow, self.counter):
            label.clear()
            label.setAccessibleName("")
            label.setToolTip("")
        self.button.setAccessibleName("")
        self.logo.setAccessibleName("")

    def set_slides(self, slides, playback):
        playing = identity(playback) if playback else None
        current = identity(self.selected)
        self.slides = slides
        self.index = 0
        if playing == self.playing:
            self.index = next((i for i, (_, e) in enumerate(slides) if identity(e) == current), 0)
        self.playing = playing
        self.render_slide()

    def move_slide(self, step):
        if self.slides:
            self.index = (self.index + step) % len(self.slides)
            self.render_slide()

    def toggle_rotation(self):
        self.paused = not self.paused
        self.sync_rotation()

    def sync_rotation(self):
        multiple = len(self.slides) > 1
        self.controls.setVisible(multiple)
        auto = multiple and not self.playing and self.overview.tools.draft is None and motion_enabled(self)
        self.toggle.setVisible(auto)
        self.toggle.setText("Play" if self.paused else "Pause")
        self.toggle.setAccessibleName(self.toggle.text() + " featured anime rotation")
        if auto and not self.paused and self.isVisible() and not self.window().isMinimized():
            if not self.rotation.isActive():
                self.rotation.start()
        else:
            self.rotation.stop()

    def advance(self):
        self.sync_rotation()
        focus = QApplication.focusWidget()
        if (self.rotation.isActive() and self.window().isActiveWindow()
                and not self.underMouse() and not self.visibleRegion().isEmpty()
                and not (focus and self.isAncestorOf(focus))):
            self.move_slide(1)

    def hideEvent(self, event):
        self.rotation.stop()
        self.reveal.animation.stop()
        super().hideEvent(event)

    def update_position(self, entry):
        duration, position = entry.get("duration"), entry.get("current_time")
        timed = (isinstance(duration, (int, float)) and math.isfinite(duration) and duration > 0
                 and isinstance(position, (int, float)) and math.isfinite(position))
        self.timeline.setVisible(timed)
        if not timed:
            self.clock.clear()
            self.progress.reset()
            self.progress.setAccessibleDescription("")
            return
        position = max(0, min(position, duration))
        self.progress.setValue(round(position / duration * 1000))
        self.clock.setText(f"{format_seconds(position)} / {format_seconds(duration)}")
        self.progress.setAccessibleDescription(self.clock.text())

    def render_slide(self):
        w = self.window()
        entry = self.selected
        label = self.slides[self.index][0] if self.slides else "DISCOVER"
        live = label in {"NOW WATCHING", "PAUSED"}
        if entry and not live and not w.controller.privacy.active() and not w.cfg.data.privacy_mode:
            entry = w._artwork.enrich(entry, priority=2)
        self.url = (entry.get("backdrop") or entry.get("banner_url") or
                    entry.get("cover_url") or entry.get("cover") or "")
        self.logo.url = entry.get("title_logo") or ""
        show_logo = bool(w.cfg.data.overview_title_logo and self.logo.url and not self.logo.pixmap().isNull())
        self.logo.setVisible(show_logo)
        self.title.setVisible(not show_logo)
        title = entry.get("title_english") or entry.get("title") or "Find your next anime"
        self.logo.setAccessibleName(title)
        self.title.setAccessibleName(title)
        self.eyebrow.setText(label)
        if live:
            episode = f"Episode {entry['episode']}" if entry.get("episode") else ""
            name = entry.get("episode_title")
            if name and SpoilerPolicy(w.cfg.data, w.controller.active_anilist_account).hides("episode_title", entry):
                name = ""
            subtitle = " · ".join(filter(None, (episode, name or entry.get("website"))))
        elif label == "CONTINUE WATCHING":
            subtitle = "All caught up" if entry.get("resume_kind") == "caught_up" else f"Episode {entry.get('episode') or '—'}"
        elif entry:
            subtitle = entry.get("search_source") or "  ·  ".join(str(part) for part in (
                entry.get("season_year"), entry.get("format"), *(entry.get("genres") or [])[:2],
                f"{entry['episodes']} episodes" if entry.get("episodes") else None) if part)
        else:
            subtitle = "Play an episode in your browser or explore the catalogue to get started."
        self.subtitle.setVisible(bool(subtitle))
        self.subtitle.setAccessibleName(subtitle)
        self.update_position(entry if live else {})
        self.fit_text()
        self.button.setText("Continue watching" if live else "View details" if entry else "Discover anime")
        self.button.setAccessibleName(f"{self.button.text()} · {title}" if entry else self.button.text())
        self.counter.setText(f"{self.index+1} / {len(self.slides)}" if entry else "")
        self.counter.setAccessibleName(f"Featured anime {self.index+1} of {len(self.slides)} · {title}" if entry else "")
        self.sync_rotation()
        self.update()
        self.logo.update()

    def fit_text(self):
        margins = self.layout().contentsMargins()
        available = max(1, self.width() - margins.left() - margins.right())
        width = min(available, max(330, int(self.width() * .55)), 670)
        for label in (self.title, self.subtitle):
            label.setMaximumWidth(width)
            value = label.accessibleName()
            fitted = " ".join(label.fontMetrics().elidedText(word, Qt.ElideRight, width-2)
                              for word in value.split())
            label.setText(excerpt(label, fitted, 2, width))
            label.setToolTip(value if label.text() != value else "")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_text()

    def paintEvent(self, event):
        w = self.window()
        low = w.cfg.data.performance_profile == "low"
        size = (960, 540) if low else (1600, 800)
        pm = w._images.get(w._cover_cache_path(self.url), *size) if self.url else None
        if pm is not None and pm.isNull():
            w._request_library_poster(self.url)
        if pm is None or pm.isNull():
            pm = theme_art(w.cfg.data.artwork_theme, custom=theme_definition(w.cfg.data))
        rect = QRectF(self.rect())
        base = QColor("#f4f4f4") if w._applied_theme == "light" else surface_color(w._applied_theme, w.cfg.data.accent)
        dpr = self.devicePixelRatioF()
        key = (pm.cacheKey(), self.size(), dpr, base.rgba())
        if key != self._background_key:
            # Composite first: clipping each translucent layer separately leaves
            # bright artwork peeking through the antialiased edge of the veil.
            self._background = QPixmap(self.size() * dpr)
            self._background.setDevicePixelRatio(dpr)
            self._background.fill(base)
            self._compose(rect, pm, QColor(base))
            self._background_key = key
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        clip = QPainterPath()
        radius = effects(w.cfg.data)["radius"]
        clip.addRoundedRect(rect, radius, radius)
        p.setClipPath(clip)
        opacity = self.reveal.opacity((self.url, pm.cacheKey()))
        if opacity < 1:
            p.fillRect(rect, base)
            p.setOpacity(opacity)
        p.drawPixmap(0, 0, self._background)
        p.end()

    def _compose(self, rect, pm, base):
        p = QPainter(self._background)
        portrait = pm.width() < pm.height()
        if not pm.isNull():
            art = QRectF(rect)
            if portrait:
                art.setLeft(max(0, rect.width() - max(rect.width()*.55, rect.height()*.82)))
            draw_filled_pixmap(p, art, pm, 0)
        veil = QLinearGradient(rect.topLeft(), rect.topRight())
        for at, alpha in ((0, 252), (.46, 255 if portrait else 225), (.77, 110 if self.width() < 650 else 46), (1, 8)):
            base.setAlpha(alpha)
            veil.setColorAt(at, base)
        p.fillRect(rect, veil)
        fade = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        base.setAlpha(0)
        fade.setColorAt(.55, base)
        base.setAlpha(165)
        fade.setColorAt(1, base)
        p.fillRect(rect, fade)
        p.end()
