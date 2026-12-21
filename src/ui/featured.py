"""The Overview carousel consumes existing playback, library and visible row data."""
from PySide6.QtCore import Qt, QRectF, QTimer, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget,
                               QGraphicsOpacityEffect, QAbstractButton)

from ..core.media_identity import media_id, normalized_title
from ..core.spoilers import SpoilerPolicy
from .banner_playback import BannerPlayback
from .banner_settings import BannerSettings, preferences, bounded, artwork_key
from .motion import duration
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


class SlideTabs(QWidget):
    """Clickable position markers with one sliding, expanding indicator."""
    def __init__(self, hero):
        super().__init__()
        self.hero = hero
        self.indicator = 0.
        self.buttons = []
        self.setFixedHeight(32)
        self.motion = QVariantAnimation(self)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.valueChanged.connect(self.place)

    def place(self, value):
        self.indicator = value
        self.update()

    def sync(self, animate):
        slides = self.hero.slides
        while len(self.buttons) < len(slides):
            index = len(self.buttons)
            button = Marker(self)
            button.setGeometry(24*index, 0, 24, 32)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _, i=index: self.hero.move_slide(i-self.hero.index))
            self.buttons.append(button)
        self.setFixedWidth(24*len(slides))
        for i, button in enumerate(self.buttons):
            visible = i < len(slides)
            button.setVisible(visible)
            button.setChecked(i == self.hero.index)
            title = slides[i][1]["title"] if visible else ""
            button.setToolTip(title)
            button.setAccessibleName(f"Slide {i+1}: {title}" if visible else "")
        if animate:
            self.motion.stop()
            self.motion.setDuration(duration(self.window().cfg.data, 300))
            self.motion.setStartValue(self.indicator)
            self.motion.setEndValue(float(self.hero.index))
            self.motion.start()
        elif self.motion.state() != QVariantAnimation.Running or self.motion.endValue() != self.hero.index:
            self.motion.stop()
            self.place(float(self.hero.index))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(40,36,60,100) if self.window()._applied_theme == "light" else QColor(255,255,255,96))
        for i in range(len(self.hero.slides)):
            p.drawEllipse(QRectF(i*24+9, 13, 6, 6))
        p.setBrush(QColor(self.window().cfg.data.accent))
        p.drawRoundedRect(QRectF(self.indicator*24+2, 12, 20, 8), 4, 4)
        p.end()


class Marker(QAbstractButton):
    def paintEvent(self, event):
        if self.hasFocus():
            p = QPainter(self)
            p.setPen(QColor(self.window().cfg.data.accent))
            p.drawRoundedRect(self.rect().adjusted(0,4,-1,-5), 8, 8)
            p.end()


class BannerLogo(Artwork):
    local_path = ""

    def pixmap(self):
        if self.local_path:
            image = self.window()._images.get(self.local_path, 960, 540)
            if not image.isNull():
                return image
        return super().pixmap()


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
        self.previous_art = QPixmap()
        self.settings = {}
        self.local_image = ""
        self.transition = QVariantAnimation(self)
        self.transition.setEasingCurve(QEasingCurve.OutCubic)
        self.transition.setStartValue(0.)
        self.transition.setEndValue(1.)
        self.transition.valueChanged.connect(self.animate)
        self.transition.finished.connect(self.stop_transition)
        self.preload = QTimer(self, interval=360, singleShot=True)
        self.preload.timeout.connect(self.preload_next)
        self.reveal = ImageReveal(self)
        self.rotation = QTimer(self, interval=9000)
        self.rotation.timeout.connect(self.advance)
        self.setAccessibleName("Featured anime")
        body = QVBoxLayout(self)
        body.setContentsMargins(36, 36, 36, 36)
        body.setSpacing(14)
        self.eyebrow = text("", "heroStatus")
        self.logo = BannerLogo(fit=True)
        self.logo.setFixedHeight(106)
        self.logo.setMaximumWidth(440)
        self.logo.hide()
        self.title = text("", "overviewTitle")
        self.subtitle = text("", "detailSynopsis")
        body.addStretch()
        self.content = QWidget()
        self.info = QVBoxLayout(self.content)
        self.info.setContentsMargins(0,0,0,0)
        self.fade = QGraphicsOpacityEffect(self.content)
        self.fade.setEnabled(False)
        self.content.setGraphicsEffect(self.fade)
        body.addWidget(self.content)
        for widget in (self.eyebrow, self.logo, self.title, self.subtitle):
            self.info.addWidget(widget)
        self.timeline = BannerPlayback(self)
        self.progress, self.clock = self.timeline.bar, self.timeline.clock
        self.info.addWidget(self.timeline)
        self.button = QPushButton("Discover anime")
        self.button.setObjectName("bannerControl")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(overview.activate)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(self.timeline.remote)
        actions.addWidget(self.button)
        actions.addStretch()
        self.info.addLayout(actions)
        self.customize = QPushButton("•••", self)
        self.customize.setObjectName("overviewArrow")
        self.customize.setToolTip("Banner settings")
        self.customize.setAccessibleName("Banner settings")
        self.customize.setFixedSize(40,40)
        self.customize.clicked.connect(self.edit_banner)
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
        self.tabs = SlideTabs(self)
        self.counter.hide()
        for widget in (self.previous, self.tabs, self.next, self.toggle):
            nav.addWidget(widget)
        body.addWidget(self.controls, 0, Qt.AlignLeft)
        self.controls.hide()

    @property
    def selected(self):
        return self.slides[self.index][1] if self.slides else {}

    def reset(self):
        self.rotation.stop()
        self.preload.stop()
        self.stop_transition()
        self.reveal.animation.stop()
        self.slides = []
        self.playing = None
        self.index = 0
        self.tabs.motion.stop()
        self.tabs.sync(False)
        self.local_image = ""
        self.settings = {}
        self.url = self.logo.url = self.logo.local_path = ""
        self.logo.hide()
        self.logo.setToolTip("")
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
        self.render_slide(animate=bool(current and self.selected and current != identity(self.selected)))

    def move_slide(self, step):
        if self.slides and step:
            self.index = (self.index + step) % len(self.slides)
            self.render_slide(animate=True)

    def edit_banner(self):
        self.rotation.stop()
        dialog = BannerSettings(self.window(), self.selected)
        if dialog.exec():
            self.overview.refresh()
        dialog.deleteLater()
        self.sync_rotation()

    def animate(self, value):
        self.fade.setOpacity(.12 + .88*value)
        self.info.setContentsMargins(round(16*(1-value)), 0, 0, 0)
        self.update()

    def stop_transition(self):
        self.transition.stop()
        self.fade.setEnabled(False)
        self.info.setContentsMargins(0,0,0,0)
        self.previous_art = QPixmap()
        self.update()

    def preload_next(self):
        w = self.window()
        if (not self.isVisible() or w.isMinimized() or len(self.slides) < 2
                or w.cfg.data.performance_profile == "low" or w.cfg.data.privacy_mode
                or w.controller.privacy.active() or not hasattr(w, "_images")
                or self.overview.workspace.current() != self.overview.workspace.session):
            return
        item = self.slides[(self.index+1) % len(self.slides)][1]
        path = self.settings.get("images", {}).get(artwork_key(item))
        url = item.get("backdrop") or item.get("banner_url") or item.get("cover_url") or item.get("cover")
        if path:
            w._images.get(path, 1600, 800)
        elif url and url.startswith("https://"):
            if w._images.get(w._cover_cache_path(url), 1600, 800).isNull():
                w._request_library_poster(url)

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
        self.preload.stop()
        self.stop_transition()
        self.tabs.motion.stop()
        self.tabs.place(float(self.index))
        self.reveal.animation.stop()
        self._background_key = None
        self._background = QPixmap()
        super().hideEvent(event)

    def update_position(self, entry):
        self.timeline.sync(entry)

    def render_slide(self, animate=False):
        w = self.window()
        animate = animate and self.isVisible() and motion_enabled(self) and not w.controller.privacy.active()
        if animate:
            self.stop_transition()
            self.previous_art = self._background
            self.fade.setEnabled(True)
            self.transition.setDuration(duration(w.cfg.data, 320))
            self.animate(0.)
            self.transition.start()
        self.tabs.sync(animate)
        entry = self.selected
        self.settings = preferences(w)
        key = artwork_key(entry) if not w.controller.privacy.active() else ""
        self.local_image = self.settings.get("images", {}).get(key, "") if key else ""
        if len(self.slides) > 1 and (animate or not self.preload.isActive()):
            self.preload.start()
        label = self.slides[self.index][0] if self.slides else "DISCOVER"
        live = label in {"NOW WATCHING", "PAUSED"}
        if entry and not live and not w.controller.privacy.active() and not w.cfg.data.privacy_mode:
            entry = w._artwork.enrich(entry, priority=2)
        self.url = (entry.get("backdrop") or entry.get("banner_url") or
                    entry.get("cover_url") or entry.get("cover") or "")
        use_logo = key and w.cfg.data.banner_title_logo
        self.logo.local_path = self.settings.get("logos", {}).get(key, "") if use_logo else ""
        self.logo.url = (entry.get("title_logo") or "") if use_logo else ""
        show_logo = bool(use_logo and not self.logo.pixmap().isNull())
        self.logo.setVisible(show_logo)
        self.title.setVisible(not show_logo)
        title = entry.get("title_english") or entry.get("title") or "Find your next anime"
        self.logo.setAccessibleName(title)
        self.logo.setToolTip(title)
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
        self.button.setText("Details" if live else "View details" if entry else "Discover anime")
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
        self.logo.setMaximumWidth(min(width, 440))
        for label in (self.title, self.subtitle):
            label.setMaximumWidth(width)
            value = label.accessibleName()
            fitted = " ".join(label.fontMetrics().elidedText(word, Qt.ElideRight, width-2)
                              for word in value.split())
            label.setText(excerpt(label, fitted, 2, width))
            label.setToolTip(value if label.text() != value else "")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.customize.move(self.width()-56, 14)
        self.fit_text()

    def paintEvent(self, event):
        w = self.window()
        low = w.cfg.data.performance_profile == "low"
        size = (960, 540) if low else (1600, 800)
        pm = w._images.get(self.local_image, *size) if self.local_image else None
        if self.url and (pm is None or pm.isNull()):
            pm = w._images.get(w._cover_cache_path(self.url), *size)
            if pm.isNull():
                w._request_library_poster(self.url)
        if pm is None or pm.isNull():
            pm = theme_art(w.cfg.data.artwork_theme, custom=theme_definition(w.cfg.data))
        rect = QRectF(self.rect())
        base = QColor("#f4f4f4") if w._applied_theme == "light" else surface_color(w._applied_theme, w.cfg.data.accent)
        dpr = self.devicePixelRatioF()
        brightness = bounded(self.settings, "brightness", 100, 25, 150)
        gradient = bounded(self.settings, "gradient", 100, 40, 150)
        ambient = self.settings.get("ambient", True) and w._applied_theme != "oled" and not low
        key = (pm.cacheKey(), self.size(), dpr, base.rgba(), brightness, gradient, ambient)
        # Stretch the current composite during a live resize. Never reuse it
        # across an artwork, playback, theme or display-scale change.
        cached = self._background_key
        resizing = (cached and cached[1] != key[1] and cached[0] == key[0] and cached[2:] == key[2:]
                    and hasattr(w, "_resize_timer") and w._resize_timer.isActive())
        if key != cached and not resizing:
            # Composite first: clipping each translucent layer separately leaves
            # bright artwork peeking through the antialiased edge of the veil.
            self._background = QPixmap(self.size() * dpr)
            self._background.setDevicePixelRatio(dpr)
            if ambient and not pm.isNull():
                sample = pm.scaled(1,1,Qt.IgnoreAspectRatio,Qt.SmoothTransformation).toImage().pixelColor(0,0)
                if sample.hsvSaturation() > 22:
                    base = QColor.fromHsv(sample.hsvHue(), 20 if w._applied_theme == "light" else 108,
                                          247 if w._applied_theme == "light" else 29)
            self._background.fill(base)
            self._compose(rect, pm, QColor(base), brightness, gradient)
            self._background_key = key
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        clip = QPainterPath()
        radius = effects(w.cfg.data)["radius"]
        clip.addRoundedRect(rect, radius, radius)
        p.setClipPath(clip)
        if not self.previous_art.isNull():
            self.reveal.key = (self.url, pm.cacheKey())
            self.reveal.animation.stop()
            p.drawPixmap(0, 0, self.previous_art)
            p.setOpacity(self.transition.currentValue())
        elif (opacity := self.reveal.opacity((self.url, pm.cacheKey()))) < 1:
            p.fillRect(rect, base)
            p.setOpacity(opacity)
        if resizing:
            p.drawPixmap(self.rect(), self._background)
        else:
            p.drawPixmap(0, 0, self._background)
        p.end()

    def _compose(self, rect, pm, base, brightness, gradient):
        p = QPainter(self._background)
        portrait = pm.width() < pm.height()
        if not pm.isNull():
            art = QRectF(rect)
            if portrait:
                art.setLeft(max(0, rect.width() - max(rect.width()*.55, rect.height()*.82)))
            draw_filled_pixmap(p, art, pm, 0)
            if brightness != 100:
                tone = QColor(Qt.white if brightness > 100 else Qt.black)
                tone.setAlphaF(abs(brightness-100)/100)
                p.fillRect(art, tone)
        veil = QLinearGradient(rect.topLeft(), rect.topRight())
        # Keep the clock readable where it extends over the art on small windows.
        compact = min(1., max(0., (950-self.width())/400))
        for at, alpha in ((0, 252), (.46, 255 if portrait else 225),
                          (.77, 46+142*compact), (1, 8+155*compact)):
            floor = 205 if at <= .46 else round(150*compact)
            base.setAlpha(min(255, max(floor, round(alpha * gradient / 100))))
            veil.setColorAt(at, base)
        p.fillRect(rect, veil)
        fade = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        base.setAlpha(0)
        fade.setColorAt(.55, base)
        base.setAlpha(round(165 * gradient / 100))
        fade.setColorAt(1, base)
        p.fillRect(rect, fade)
        p.end()
