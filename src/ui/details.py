"""In-app details with bounded episode pages and asynchronous metadata/artwork."""
import time
from collections import OrderedDict
from PySide6.QtCore import Qt, QRectF, Signal, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter, QLinearGradient, QPixmap, QPen, QPainterPath, QTextLayout
from PySide6.QtWidgets import (QWidget, QScrollArea, QFrame, QHBoxLayout,
                              QLabel, QPushButton, QComboBox, QAbstractButton)
from ..anime.details import load_details
from ..core.media_identity import media_id
from ..core.playback import episode_number
from .motion import duration
from .tasks import LatestTask
from .poster import draw_filled_pixmap
from .theme_art import surface_color


class ImageReveal:
    """One short reveal per arriving image; respects the motion preference."""
    def __init__(self, widget):
        self.widget=widget;self.key=None
        self.animation=QVariantAnimation(widget);self.animation.setDuration(200)
        self.animation.setStartValue(0.0);self.animation.setEndValue(1.0)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        self.animation.valueChanged.connect(lambda _:widget.update())

    def opacity(self, key):
        window=self.widget.window()
        enabled=(hasattr(window,"cfg") and window.cfg.data.smooth_animations
                 and getattr(window.cfg.data, "performance_profile", "") != "low")
        if key!=self.key:
            self.key=key;self.animation.stop()
            if enabled:
                self.animation.setDuration(duration(window.cfg.data, 200))
                self.animation.start()
        return float(self.animation.currentValue() or 0) if enabled and self.animation.state()==QVariantAnimation.Running else 1.0


def artwork_placeholder(painter, rect, light=False, caption=""):
    painter.save();painter.setRenderHint(QPainter.Antialiasing)
    painter.setClipRect(rect,Qt.IntersectClip)
    gradient=QLinearGradient(rect.topLeft(),rect.bottomRight())
    gradient.setColorAt(0,QColor("#e7e7e7" if light else "#222222"))
    gradient.setColorAt(1,QColor("#f4f4f4" if light else "#101010"))
    painter.setPen(Qt.NoPen);painter.setBrush(gradient);painter.drawRoundedRect(rect,12,12)
    painter.setBrush(QColor("#d2d2d2" if light else "#303030"))
    cx,cy=rect.center().x(),rect.center().y()
    painter.drawRoundedRect(QRectF(cx-24,cy-24,48,32),8,8)
    painter.drawRoundedRect(QRectF(cx-36,cy+17,72,5),2,2)
    if caption:
        painter.setPen(QColor("#666666" if light else "#999999"))
        painter.drawText(rect.adjusted(8,rect.height()*.65,-8,-4),Qt.AlignCenter|Qt.TextWordWrap,caption)
    painter.restore()


def watched_badge(painter, rect):
    """Frosted completed check, shared by episode stills and history artwork."""
    from .library import draw_corner
    draw_corner(painter, rect, "COMPLETED")


class EpisodeToggle(QAbstractButton):
    """Keyboard-accessible artwork control with a font-independent check."""
    def __init__(self, art, watched, callback, number):
        super().__init__(art)
        self.setFixedSize(34,34);self.setCheckable(True);self.setChecked(watched)
        self.setFocusPolicy(Qt.StrongFocus);self.setCursor(Qt.PointingHandCursor)
        label=f"Mark episode {number} "+("unwatched" if watched else "watched")
        self.setAccessibleName(label)
        self.setToolTip(label+("\nAniList progress moves back to episode "+str(number-1) if watched else
                              "\nMarks this episode and earlier episodes watched on AniList."))
        self.clicked.connect(lambda _:callback())

    def nextCheckState(self):
        # The confirmed library edit, including failed/undone edits, drives the check.
        pass

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        rect=QRectF(self.rect().adjusted(1,1,-1,-1))
        from .library import draw_corner
        draw_corner(p, rect, "COMPLETED" if self.isChecked() else None)
        if self.hasFocus() or self.underMouse():
            p.setBrush(Qt.NoBrush);p.setPen(QPen(QColor(self.window().cfg.data.accent),2));p.drawRoundedRect(rect,11,11)
        if not self.isEnabled():p.fillRect(self.rect(),QColor(0,0,0,100))


class Artwork(QWidget):
    """Transparent fitted logos, or cropped artwork, using the shared decoded cache."""
    def __init__(self, fit=False):
        super().__init__()
        self.url = ""
        self.fallback_url = ""
        self.using_fallback = False
        self.watched = False
        self.fit = fit
        self.reveal=ImageReveal(self)
        self.setObjectName("surfaceContent")

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"episode_toggle"):self.episode_toggle.move(self.width()-self.episode_toggle.width()-10,10)

    def pixmap(self):
        window = self.window()
        self.using_fallback=False
        for url in (self.url,self.fallback_url):
            if not url:continue
            pm = window._images.get(window._cover_cache_path(url), 960, 540)
            if pm.isNull():window._request_library_poster(url)
            else:
                self.using_fallback=url!=self.url
                return pm
        return QPixmap()

    def paintEvent(self, event):
        pm = self.pixmap()
        in_app = hasattr(self.window(), "cfg")
        if pm.isNull():
            if not self.fit:
                p = QPainter(self)
                if in_app:
                    loading=self.url and self.url not in getattr(self.window(),"_poster_failed",set())
                    artwork_placeholder(p,QRectF(self.rect()),self.window()._applied_theme=="light",
                                        "Loading artwork…" if loading else "No image available")
                else:
                    p.setPen(QColor("#888888"))
                    p.drawText(self.rect(), Qt.AlignCenter, "Artwork unavailable")
                if self.watched and not hasattr(self,"episode_toggle"):watched_badge(p,QRectF(self.width()-42,10,32,32))
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if in_app and not self.fit:artwork_placeholder(p,QRectF(self.rect()),self.window()._applied_theme=="light")
        p.setOpacity(self.reveal.opacity((self.url,self.fallback_url,pm.cacheKey())))
        if self.fit:
            size = pm.size().scaled(self.size(), Qt.KeepAspectRatio)
            p.drawPixmap(QRectF(0, (self.height()-size.height())/2, size.width(), size.height()), pm, QRectF(pm.rect()))
        else:
            draw_filled_pixmap(p, QRectF(self.rect()), pm, 12)
        if self.using_fallback:
            p.setOpacity(1);p.fillRect(QRectF(0,self.height()-24,self.width(),24),QColor(0,0,0,150))
            p.setPen(Qt.white);p.drawText(QRectF(4,self.height()-24,self.width()-8,24),Qt.AlignCenter,"Series artwork")
        if self.watched and not hasattr(self,"episode_toggle"):watched_badge(p,QRectF(self.width()-42,10,32,32))


class Hero(QFrame):
    def __init__(self):
        super().__init__()
        self.url = ""
        self.setObjectName("detailHero")

    def paintEvent(self, event):
        p = QPainter(self)
        rect = QRectF(self.rect())
        clip=QPainterPath();clip.addRoundedRect(rect,16,16);p.setClipPath(clip)
        window = self.window()
        light = window._applied_theme == "light"
        base = QColor("#f4f4f4") if light else surface_color(window._applied_theme, window.cfg.data.accent)
        p.fillRect(rect, base)
        if self.url:
            pm = window._images.get(window._cover_cache_path(self.url), 1600, 800)
            if pm.isNull():
                window._request_library_poster(self.url)
            else:
                draw_filled_pixmap(p, rect, pm, 14)
        else:
            from .theme_art import theme_art, theme_definition
            theme = theme_definition(window.cfg.data)
            pm = theme_art(window.cfg.data.artwork_theme, custom=theme)
            if not pm.isNull():
                p.setOpacity(1 - theme.get("transparency", {}).get("top_banner", 0) / 100)
                draw_filled_pixmap(p, rect, pm, 14)
                p.setOpacity(1)
        veil = QLinearGradient(0, 0, self.width(), 0)
        base.setAlpha(240); veil.setColorAt(0, base)
        base.setAlpha(200); veil.setColorAt(.55, base)
        base.setAlpha(100 if self.url else 22); veil.setColorAt(1, base)
        p.fillRect(rect, veil)


def text(value="", name="subLabel"):
    label = QLabel(value)
    label.setObjectName(name)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    return label


def excerpt(label, value, lines, width):
    """Fit whole words to the actual font and available line width."""
    value = " ".join(value.split())
    layout = QTextLayout(value, label.font())
    layout.beginLayout()
    for _ in range(lines):
        line = layout.createLine()
        if not line.isValid():
            layout.endLayout()
            return value
        line.setLineWidth(max(1, width - 6))
    end = line.textStart() + line.textLength()
    layout.endLayout()
    # Qt offsets count UTF-16 units, including both halves of a surrogate pair.
    prefix = value.encode("utf-16-le")[:end*2].decode("utf-16-le", errors="ignore")
    return prefix.rstrip() + "…" if prefix != value else value


class DetailsPage(QScrollArea):
    result_ready = Signal(int, object)

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.entry = {}
        self.generation = 0
        self.history = []
        self._metadata_cache = OrderedDict()
        self.request_key = None
        self.cards = []
        self.setObjectName("scroller")
        self.notice = text()
        self.retry = QPushButton("Retry"); self.retry.clicked.connect(lambda: self.open(self.entry, remember=False))
        self.music = QPushButton("Music"); self.music.clicked.connect(self.open_music)
        self.queue = QPushButton("Queue")
        self.queue.clicked.connect(lambda: self.window()._open_organization(entry=self.entry) if self.entry else None)
        self.poster = Artwork()
        self.logo = Artwork(fit=True)
        self.title = text("", "titleLabel")
        self.synopsis = text("", "detailSynopsis")
        self.synopsis.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.expand = QPushButton("More"); self.expand.setObjectName("ghost")
        self.expand.clicked.connect(self.toggle_synopsis)
        self.expanded = False
        self.watch = QPushButton("Watch")
        self.ranges = QComboBox()
        self.ranges.setMinimumContentsLength(10)
        self.ranges.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.episode_note = text()
        self.result_ready.connect(self.receive)
        self.task = LatestTask(self)
        self.task.completed.connect(self.receive)
        self.edit_feedback=QFrame();self.edit_feedback.setObjectName("card")
        feedback=QHBoxLayout(self.edit_feedback);feedback.setContentsMargins(12,10,12,10)
        self.edit_message=text();feedback.addWidget(self.edit_message,1)
        self.undo_button=QPushButton("Undo");feedback.addWidget(self.undo_button)
        self.undo_button.clicked.connect(self.undo_episode)
        self.edit_feedback.hide()
        self._episode_undo=None

    def metadata_key(self, entry):
        owner = self.window()
        ctrl, cfg = owner.controller, owner.cfg.data
        return (ctrl._account_generation, getattr(getattr(ctrl, "privacy", None), "epoch", None),
                getattr(cfg, "privacy_mode", False), cfg.hide_adult_content, media_id(entry))

    def cached(self, key):
        if key in self._metadata_cache:
            expiry, result = self._metadata_cache[key]
            if expiry > time.monotonic():
                self._metadata_cache.move_to_end(key)
                return result
            del self._metadata_cache[key]
        return {}

    def episode_name(self, entry):
        """Use explicitly numbered AniList streams from recently opened details."""
        data = self.cached(self.metadata_key(entry))
        stills = data.get("streaming_stills") or {}
        return stills.get(episode_number(entry.get("episode")), {}).get("episode_title")

    def open(self, entry, remember=True):
        if entry.get("media_type", "ANIME") != "ANIME":
            return
        if remember and self.entry:
            self.history.append(dict(self.entry))
            self.history = self.history[-20:]
        self.entry = dict(entry)
        self.edit_feedback.hide();self._episode_undo=None
        self.generation += 1
        generation = self.generation
        self.request_key = self.metadata_key(entry)
        self.expanded = False
        self.notice.setText("Loading anime details…"); self.retry.hide()
        self.verticalScrollBar().setValue(0)
        cached = self.cached(self.request_key)
        if cached:
            self.entry.update(cached)
            self.notice.clear()
            self.render()
            return
        self.render()
        hide_adult = self.window().cfg.data.hide_adult_content
        self.task.submit(generation, lambda: load_details(dict(entry), hide_adult))

    def open_music(self):
        from ..core.media_identity import media_id
        if not media_id(self.entry):
            self.notice.setText("Match this title with AniList to load music metadata."); return
        from .music import MusicDialog
        dialog = MusicDialog(self.window(), self.entry)
        dialog.exec(); dialog.deleteLater()

    def receive(self, generation, result):
        if generation != self.generation:
            return
        if self.request_key and self.request_key != self.metadata_key(self.entry):
            return
        if result.get("error"):
            self.notice.setText(result["error"]); self.retry.show()
            return
        if self.request_key and self.request_key[-1] and self.request_key[-1] == media_id(result):
            self._metadata_cache[self.request_key] = (time.monotonic()+300, dict(result))
            while len(self._metadata_cache) > 20:
                self._metadata_cache.popitem(last=False)
        self.entry.update(result)
        self.notice.clear()
        self.render()

    def render_synopsis(self):
        description = self.entry.get("description") or "Synopsis unavailable."
        short = excerpt(self.synopsis, description, 3, min(self.synopsis.maximumWidth(), self.content_width))
        self.synopsis.setText(description if self.expanded else short)
        self.expand.setVisible(short != " ".join(description.split()))
        self.expand.setText("Less" if self.expanded else "More")

    def toggle_synopsis(self):
        self.expanded = not self.expanded
        self.render_synopsis()

    def episode_state(self):
        from .playback import playback_state
        from ..core.media_identity import media_id
        w=self.window()
        return playback_state(self.entry,w.controller.watchlog.history(w.controller.recent.items(),copy_result=False),
                              w._library_modern.entries,w.controller.watchlog.progress_edit(media_id(self.entry)))

    def add_episode_toggle(self,art,number,state=None):
        from ..core.media_identity import media_id
        state=state or self.episode_state()
        row=state["episodes"].get(number,{})
        watched=bool(row.get("watched") or (number<=state["progress"] and row.get("fraction") is None))
        art.watched=watched
        art.episode_toggle=EpisodeToggle(art,watched,lambda:self.change_episode(number,not watched),number)
        art.episode_toggle.move(art.width()-42,10)
        art.episode_toggle.setEnabled(media_id(self.entry) not in self.window()._library_modern.pending_edits)
        art.episode_toggle.show()

    def change_episode(self,number,watched):
        self.window().controller.change_episode_progress(dict(self.entry),number,watched)

    def undo_episode(self):
        if not self._episode_undo:return
        account,entry,edit,restore=self._episode_undo
        if account!=self.window().controller.active_anilist_account:
            self.edit_feedback.hide();self._episode_undo=None;return
        self.window().controller.change_episode_progress(entry,edit["episode"],edit["watched"],restore)

    def episode_changed(self,payload):
        from ..core.media_identity import media_id
        if not self.entry or payload.get("media_id")!=media_id(self.entry):return
        loading=bool(payload.get("loading"))
        self.library_action.setEnabled(not loading)
        for _,art,_,_,_ in self.cards:
            if hasattr(art,"episode_toggle"):art.episode_toggle.setEnabled(not loading)
        if not payload.get("episode_edit"):
            if loading or payload.get("error"):
                self.notice.setText(payload.get("error") or "Updating AniList…")
                return
            self.notice.setText("Library updated")
            self._episode_undo = None
            self.edit_feedback.hide()
            result = payload["result"]
            self.entry.update(status=result.get("status", ""), progress=result.get("progress", 0))
            self.entry.pop("library_section", None)
            self.render()
            return
        self.edit_feedback.show()
        self.undo_button.setEnabled(not loading)
        if loading:
            self.edit_message.setText("Saving episode progress to AniList…")
            self.undo_button.setVisible(bool(self._episode_undo));return
        if payload.get("error"):
            self.edit_message.setText(payload["error"])
            self.undo_button.setVisible(bool(self._episode_undo));return
        result=payload["result"]
        self.entry.update(progress=result.get("progress",0),status=result.get("status",""))
        scroll=self.verticalScrollBar().value()
        self.render()
        self.verticalScrollBar().setValue(scroll)
        restore=payload.get("undo")
        self._episode_undo=(payload["account"],dict(self.entry),payload["episode_edit"],restore) if restore else None
        self.undo_button.setVisible(bool(restore))
        self.edit_message.setText(f"Saved to AniList · {result.get('progress',0)} episodes watched." if restore else "Episode change undone.")

    def watch_episode(self, number):
        entry = dict(self.entry, episode=number)
        # Only resume a saved URL when it belongs to this exact episode.
        if str(number) != str(self.entry.get("episode")):
            entry["url"] = ""
        self.window()._watch_anime(entry)

    def refresh_artwork(self):
        if not self.entry:
            return
        e = self.window()._artwork.enrich(self.entry, priority=0)
        self.poster.url = e.get("cover") or e.get("cover_url") or e.get("anilist_cover") or ""
        self.hero.url = e.get("backdrop") or e.get("banner_url") or self.poster.url
        self.logo.url = e.get("title_logo") or ""
        has_logo = bool(self.logo.url) and not self.logo.pixmap().isNull()
        self.logo.setVisible(has_logo); self.title.setVisible(not has_logo)
        from .playback import episode_number
        base = dict(self.entry)
        for key in ("episode_title", "episode_art", "episode_description", "episode_air_date"):
            base.pop(key, None)
        for number, art, title, description, card in self.cards:
            request=self.isVisible() and not art.visibleRegion().isEmpty()
            source = self.entry if episode_number(self.entry.get("episode")) == number else base
            row = self.window()._artwork.enrich(dict(source, episode=number), episode=True, priority=1,
                                                request=request, images=("episode_art",))
            for key, value in (base.get("streaming_stills") or {}).get(number, {}).items():
                if not row.get(key):
                    row[key] = value
            art.fallback_url = self.hero.url
            card.set_metadata(row)
        self.hero.update()
        for image in self.findChildren(Artwork):
            image.update()

    def go_back(self):
        if self.history:
            self.open(self.history.pop(), remember=False)
        else:
            self.generation += 1
            self.window()._on_tab_changed(self.window().tabbar.currentIndex())
