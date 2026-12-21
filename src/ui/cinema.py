"""V3: full-width, artwork-first pages with compact, neutral chrome."""
import math
from datetime import datetime
from PySide6.QtCore import QEvent, Qt, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QLinearGradient, QPen
from PySide6.QtWidgets import (QAbstractButton, QFrame, QGridLayout, QHBoxLayout,
                              QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget, QComboBox)
from .details import text, ImageReveal, artwork_placeholder, watched_badge
from .featured import FeaturedHero, features
from .home_sections import HomeSections, allowed
from .overview_rows import RowControls
from .poster import draw_filled_pixmap


def action(caption, slot, name="cinemaPill"):
    button = QPushButton(caption); button.setObjectName(name)
    button.clicked.connect(slot)
    return button


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


class Page(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True); self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        host = QWidget(); host.setObjectName("surfaceContent")
        self.body = QVBoxLayout(host); self.body.setContentsMargins(24, 16, 24, 24); self.body.setSpacing(24)
        self.setWidget(host)


class PinnedPage(QWidget):
    """Place fixed controls next to the scroll area so screen readers can reach them."""
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.scroll = Page()
        self.body = self.scroll.body
        self.body.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.scroll, 1)

    def widget(self):
        return self.scroll.widget()

    def viewport(self):
        return self.scroll.viewport()

    def verticalScrollBar(self):
        return self.scroll.verticalScrollBar()


class LandscapeCard(QAbstractButton):
    removed = Signal(object)

    def __init__(self, entry, history=False):
        super().__init__()
        self.entry = dict(entry); self.history = history
        self.reveal=ImageReveal(self)
        self.setMinimumWidth(160); self.setFixedHeight(210)
        self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(f"{entry.get('title')} · Episode {entry.get('episode') or '—'}")
        from .library import RemoveCorner
        self.close = RemoveCorner(self)
        self.close.clicked.connect(lambda: self.removed.emit(self.entry))
        self.close.setAccessibleName("Remove history entry" if history else "Remove from Continue Watching")
        self.close.setToolTip(self.close.accessibleName())
        self.close.show()
        self.clicked.connect(lambda: self.window()._open_anime(self.entry))

    def resizeEvent(self, event):
        self.close.move(self.width()-46, 12)
        super().resizeEvent(event)

    def paintEvent(self, event):
        w = self.window()
        e = w._artwork.enrich(self.entry, episode=True, priority=2, images=("episode_art", "backdrop", "poster"))
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect().adjusted(1, 1, -1, -1))
        clip = QPainterPath(); clip.addRoundedRect(rect, 22, 22); p.setClipPath(clip)
        p.fillRect(rect, QColor("#191919"))
        artwork_placeholder(p,rect)
        for key in ("episode_art", "backdrop", "banner_url", "cover"):
            url = e.get(key)
            if not url:
                continue
            pm = w._images.get(w._cover_cache_path(url), 800, 450)
            if pm.isNull():
                w._request_library_poster(url)
            else:
                p.setOpacity(self.reveal.opacity((url,pm.cacheKey())))
                draw_filled_pixmap(p, rect, pm, 0);p.setOpacity(1);break
        shade = QLinearGradient(0, self.height()*.2, 0, self.height())
        shade.setColorAt(0, QColor(0, 0, 0, 0)); shade.setColorAt(1, QColor(0, 0, 0, 235))
        p.fillRect(rect, shade)
        font = QFont(self.font()); font.setPixelSize(20); font.setBold(True); p.setFont(font); p.setPen(Qt.white)
        p.drawText(QRectF(18, self.height()-67, self.width()-36, 30), Qt.AlignVCenter,
                   p.fontMetrics().elidedText(e.get("title") or "Unknown", Qt.ElideRight, self.width()-36))
        font.setPixelSize(13); font.setBold(False); p.setFont(font); p.setPen(QColor("#cccccc"))
        detail = f"Episode {e.get('episode') or '—'}"
        duration, current = e.get("duration") or 0, e.get("current_time") or 0
        if self.history:
            detail += " · " + (e.get("episode_title") or e.get("history_source") or "Local playback")
            if duration and current/duration>=.9:detail += " · Watched"
        elif e.get("resume_kind")=="caught_up":
            detail="All caught up · View details"
        elif e.get("resume_kind")=="next":
            detail=f"Up next · Episode {e.get('episode')}"
        elif duration:
            detail += f" · {min(100,round(current/duration*100))}% · {math.ceil(max(0, duration-current)/60)}m left"
        elif e.get("progress"):
            detail += f" · {e['progress']} watched"
        p.drawText(QRectF(18, self.height()-35, self.width()-36, 22), Qt.AlignVCenter,
                   p.fontMetrics().elidedText(detail, Qt.ElideRight, self.width()-36))
        if duration:
            p.fillRect(QRectF(0, self.height()-5, self.width(), 4), QColor(255,255,255,50))
            p.fillRect(QRectF(0, self.height()-5, self.width()*min(1,current/duration), 4), Qt.white)
        if self.history and ((duration and current/duration>=.9) or
                             (not duration and e.get("history_source")=="AniList feed" and e.get("episode"))):
            watched_badge(p,QRectF(12,12,32,32))
        if self.hasFocus() or self.underMouse():
            p.setClipping(False); p.setBrush(Qt.NoBrush); p.setPen(QPen(Qt.white, 2)); p.drawRoundedRect(rect,22,22)


class Overview(PinnedPage):
    def __init__(self):
        super().__init__()
        self.hero = FeaturedHero(self)
        self.logo, self.title = self.hero.logo, self.hero.title
        self.eyebrow, self.subtitle, self.button = self.hero.eyebrow, self.hero.subtitle, self.hero.button
        self.sections = {"hero": self.hero}
        watching = QWidget(); watch_body = QVBoxLayout(watching); watch_body.setContentsMargins(0, 0, 0, 0)
        self.sections["watching"] = watching
        row = QHBoxLayout(); row.addWidget(text("Continue Watching", "cinemaSection"), 1)
        row.addWidget(action("View all ›", lambda: self.window()._navigate(self.window()._history_tab_index), "ghost"))
        watch_body.addLayout(row)
        self.watching = QScrollArea()
        self.watching.setFrameShape(QFrame.NoFrame)
        self.watching.setWidgetResizable(True)
        host = QWidget()
        self.grid = QHBoxLayout(host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(14)
        self.grid.setAlignment(Qt.AlignLeft)
        self.watching.setWidget(host)
        self.watch_controls = RowControls(self.watching, "Continue Watching")
        row.addWidget(self.watch_controls)
        watch_body.addWidget(self.watching)
        self.watching.hide()
        self.empty = text("Your next episode will be waiting here.", "cinemaMuted"); watch_body.addWidget(self.empty)
        shortcuts = QWidget(); shortcut_body = QVBoxLayout(shortcuts); shortcut_body.setContentsMargins(0, 0, 0, 0)
        self.sections["shortcuts"] = shortcuts
        shortcut_body.addWidget(text("Your space", "pageTitle"))
        links = QGridLayout()
        for position, (caption, index) in enumerate((("Browse anime", 1), ("Watchlist", 3))):
            links.addWidget(action(caption, lambda checked=False, i=index: self.window()._navigate(i)), position//2, position%2)
        links.addWidget(action("Smart Queue", lambda: self.window()._open_organization()), 2, 0)
        links.addWidget(action("Collections && backlog", lambda: self.window()._open_organization("Collections")), 2, 1)
        links.addWidget(action("Rewind", lambda: self.window()._open_rewind()), 3, 0)
        links.addWidget(action("Mini-player", lambda: self.window()._open_mini_companion()), 3, 1)
        shortcut_body.addLayout(links)
        for section in self.sections.values():
            self.body.addWidget(section)
        self.body.addStretch()
        self.cards = []
        self._continue_state = None
        self.payload = {}
        self.dashboard_profile = {"hidden": [], "sizes": {}, "densities": {}}
        self.workspace = HomeSections(self)
        from .dashboard import DashboardTools
        self.tools = DashboardTools(self)
        self.layout().insertWidget(0, self.tools)
        self.empty_layout = text("Your dashboard is empty. Choose Edit widgets to add a section.", "cinemaMuted")
        self.body.insertWidget(self.body.count()-1, self.empty_layout)
        self.empty_layout.hide()
        self.viewport().installEventFilter(self)

    def customize(self):
        from .dashboard import DashboardEditor
        if self.tools.draft is not None:
            self.window()._navigate(0)
            self.tools.save.setFocus()
            return
        dialog = DashboardEditor(self.window())
        if dialog.exec():
            self.refresh()
        dialog.deleteLater()

    def apply_sections(self):
        from .banner_settings import preferences, bounded
        height = bounded(preferences(self.window()), "height", 0, 0, 850)
        profile = self.tools.profile()
        editing = self.tools.draft is not None
        signature = (editing, repr(profile), height)
        if signature == getattr(self, "_layout_signature", None):
            return
        self._layout_signature = signature
        self.dashboard_profile = profile
        order = [key for key in profile["order"] if key in profile["pinned"]]+[
            key for key in profile["order"] if key not in profile["pinned"]]
        if editing:
            self.tools.prepare(order)
        index = 0
        for key in order:
            section = self.sections[key]
            if key in profile["hidden"]:
                section.hide()
                continue
            if editing:
                strip = self.tools.tools[key]
                self.body.insertWidget(index, strip)
                strip.show()
                index += 1
            self.body.insertWidget(index, section)
            section.show()
            index += 1
        self.empty_layout.setVisible(index == 0)
        if index == 0:
            self.empty_layout.setText("Choose Add widget to restore a section." if editing else
                                      "Your dashboard is empty. Choose Edit widgets to add a section.")
        self.hero.setMinimumHeight(height or {"small": 240, "medium": 370, "large": 460}[profile["sizes"].get("hero", "medium")])
        self.reflow()

    def activate(self):
        if self.workspace.current() != self.workspace.session:
            self.refresh()
            return
        if self.hero.selected:
            self.window()._open_anime(self.hero.selected)
        else:
            self.window()._navigate(self.window()._browse_tab_index)

    def library_entries(self):
        w = self.window()
        generation = w.controller._account_generation
        if getattr(w, "_library_account_generation", generation) != generation:
            return ()
        return w._library_modern.entries

    def refresh_features(self):
        if self.hero.isHidden() or not self.isVisible() or self.window().isMinimized():
            return
        hidden = self.dashboard_profile["hidden"]
        rows = []
        for key, label in (("recommendations", "FOR YOU"), ("trending", "TRENDING"), ("upcoming", "UPCOMING")):
            if key not in hidden:
                rows.append((label, self.workspace.sections[key].rows))
        if "watching" not in hidden:
            rows.append(("CONTINUE WATCHING", [c.entry for c in self.cards]))
        slides = features(self.payload, rows, self.library_entries(), self.window().cfg.data.hide_adult_content)
        self.hero.set_slides(slides, self.payload)

    def update_playback(self, entry):
        """A clock tick only changes the timeline, even with a large dashboard."""
        if (not self.payload or not self.hero.slides or self.hero.slides[0][1] is not self.payload
                or self.workspace.session != self.workspace.current()
                or dict(self.payload, **{k: entry[k] for k in ("current_time", "_observed_at") if k in entry}) != entry):
            self.refresh()
            return
        self.payload = entry
        self.hero.slides[0] = (self.hero.slides[0][0], entry)
        if self.hero.index == 0:
            self.hero.update_position(entry)

    def refresh(self, refresh_cards=True):
        w = self.window()
        session = self.workspace.current()
        if session != self.workspace.session:
            self.hero.reset()
            self._continue_state = None
            clear(self.grid)
            self.cards = []
        self.apply_sections()
        e = w._current_payload or {}
        self.payload = e if (not w.controller.privacy.active() and not self.hero.isHidden()
                             and e.get("_account_generation", session[0]) == session[0]
                             and e.get("_privacy_epoch", session[2]) == session[2]
                             and allowed(e, w.cfg.data.hide_adult_content)) else {}
        self.workspace.refresh()
        if not self.isVisible() or w.isMinimized():
            return
        if "watching" not in self.dashboard_profile["hidden"]:
            if refresh_cards or self._continue_state is None:
                self.refresh_continue()
            for card in self.cards:
                card.update()
        self.refresh_features()
        if not refresh_cards:
            for section in self.workspace.sections.values():
                if section.results.isVisible():
                    section.results.viewport().update()

    def refresh_continue(self):
        w = self.window()
        library = self.library_entries()
        state = (id(w.controller.watchlog), w.controller.watchlog.revision, w._continue_frame.entries, id(library))
        if state == self._continue_state:
            return
        self._continue_state = state
        from .playback import playback_state, resume_entry
        history=w.controller.watchlog.history(w.controller.recent.items(),copy_result=False)
        from ..core.media_identity import media_id
        entries=[resume_entry(e,playback_state(e,history,library,w.controller.watchlog.progress_edit(media_id(e))))
                 for e in w._continue_frame.entries if allowed(e, w.cfg.data.hide_adult_content)]
        if entries != [c.entry for c in self.cards]:
            clear(self.grid); self.cards = []
            for entry in entries:
                card = LandscapeCard(entry); card.removed.connect(w._remove_continue); self.cards.append(card)
                self.grid.addWidget(card)
            self.reflow()
        self.watching.setVisible(bool(entries))
        self.watch_controls.sync()
        self.empty.setVisible(not entries)

    def reflow(self):
        compact = self.viewport().width() < 650
        small = self.dashboard_profile["sizes"].get("hero") == "small"
        padding = 18 if small else 22 if compact else 36
        self.hero.layout().setContentsMargins(padding, padding, padding, padding)
        self.hero.layout().setSpacing(8 if small else 11 if compact else 14)
        self.hero.info.setSpacing(7 if small else 9 if compact else 12)
        self.logo.setFixedHeight(74 if small else 106)
        if self.title.property("compact") != compact:
            self.title.setProperty("compact", compact)
            self.title.style().unpolish(self.title)
            self.title.style().polish(self.title)
            self.title.updateGeometry()
        self.hero.fit_text()
        size = self.dashboard_profile["sizes"].get("watching", "medium")
        width = min(max(200, self.viewport().width()-8), {"small": 264, "medium": 332, "large": 396}[size])
        height = round(width * (.5 if self.dashboard_profile["densities"].get("watching") == "compact" else .6))
        self.watching.setFixedHeight(height)
        for card in self.cards:
            card.setFixedSize(width, height)

    def eventFilter(self, watched, event):
        # The scroll viewport receives its final width after its parent resizes.
        if event.type() == QEvent.Resize and watched is self.viewport():
            self.reflow()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "tools"):
            self.tools.arrange()

    def showEvent(self, event):
        super().showEvent(event)
        self.tools.arrange()
        self.refresh()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.workspace.suspend()
        self.tools.cancel_drag()


class History(Page):
    def __init__(self):
        super().__init__()
        self.entries = []; self.limit = 48; self.cards = []; self.groups = []
        self.heading_row = QHBoxLayout()
        self.heading_row.addWidget(text("Watch history", "pageTitle"), 1)
        self.body.addLayout(self.heading_row)
        toolbar = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search watch history…")
        self.order = QComboBox(); self.order.addItems(["Newest first", "Oldest first"])
        toolbar.addWidget(self.search,1); toolbar.addWidget(self.order)
        toolbar.addWidget(action("Clear history", lambda: self.window()._on_clear_history()))
        self.body.addLayout(toolbar)
        self.note = text("Local playback + AniList feed · Feed dates are list-update dates.", "cinemaMuted")
        self.body.addWidget(self.note)
        self.content = QVBoxLayout(); self.content.setSpacing(22); self.body.addLayout(self.content)
        self.more = action("Load more", self.load_more); self.body.addWidget(self.more); self.body.addStretch()
        self.search.textChanged.connect(self.reset); self.order.currentIndexChanged.connect(self.reset)

    def reset(self):
        self.limit = 48; self.refresh()

    def load_more(self):
        self.limit += 48; self.refresh()

    def refresh(self):
        from ..core.history import sorted_history
        w = self.window()
        entries = w.controller.watchlog.history(w.controller.recent.items(), copy_result=False)
        query = self.search.text().casefold()
        rows = sorted_history([e for e in entries if query in (e.get("title","")+" "+e.get("episode_title","")).casefold()],
                              newest_first=self.order.currentIndex()==0)
        clear(self.content); self.cards = []; self.groups = []
        day = None; grid = None
        for e in rows[:self.limit]:
            stamp = e.get("last_watched") or 0
            key = datetime.fromtimestamp(stamp).strftime("%B %d, %Y") if stamp else "Earlier history"
            if key != day:
                self.content.addWidget(text(key, "cinemaSection"))
                grid = QGridLayout(); grid.setSpacing(14); self.content.addLayout(grid)
                self.groups.append((grid, [])); day = key
            card = LandscapeCard(e, history=True)
            card.removed.connect(self.remove)
            self.groups[-1][1].append(card); self.cards.append(card)
        if not rows: self.content.addWidget(text("No matching episodes. Play an anime to start your history.", "cinemaMuted"))
        self.more.setVisible(len(rows)>self.limit)
        self.reflow()

    def remove(self, entry):
        self.window().controller.remove_recent_entry(entry)
        self.refresh()

    def reflow(self):
        columns = max(1, min(4, self.viewport().width()//330))
        for grid, cards in self.groups:
            for i, card in enumerate(cards): grid.addWidget(card,i//columns,i%columns)
            for i in range(4): grid.setColumnStretch(i, 1 if i<columns else 0)
            for card in cards: card.setMaximumWidth(max(260, (self.viewport().width()-48)//columns-12))

    def resizeEvent(self, event):
        super().resizeEvent(event); self.reflow()


def stylesheet(theme):
    light = theme == "light"
    base, panel, ink, muted = ("#fafafa","#eeeeee","#141414","#626262") if light else ("#000000","#101010","#f2f2f2","#aaaaaa")
    return f"""
    QWidget#cinemaRoot {{ background:{base};color:{ink}; }}
    QWidget#cinemaRoot QWidget {{ background:transparent;font-size:14px; }}
    QWidget#cinemaRoot QWidget#surfaceContent, QWidget#cinemaRoot QLabel,
    QWidget#cinemaRoot QScrollArea, QWidget#cinemaRoot QScrollArea > QWidget > QWidget {{ background:transparent; }}
    QWidget#cinemaRoot QFrame#card {{background:{panel};border:0;border-radius:22px;}}
    QWidget#cinemaRoot QLabel#cinemaHeading {{font-size:32px;font-weight:750;color:{ink};}}
    QWidget#cinemaRoot QLabel#cinemaHeroTitle {{font-size:44px;font-weight:750;color:{ink};}}
    QWidget#cinemaRoot QLabel#overviewTitle {{font-size:40px;font-weight:750;color:{ink};}}
    QWidget#cinemaRoot QLabel#overviewTitle[compact="true"] {{font-size:30px;}}
    QWidget#cinemaRoot QLabel#heroStatus {{font-size:12px;letter-spacing:2px;font-weight:700;color:{ink};}}
    QWidget#cinemaRoot QLabel#cinemaSection {{font-size:22px;font-weight:700;color:{ink};}}
    QWidget#cinemaRoot QLabel#cardHeading {{font-size:16px;font-weight:700;color:{ink};}}
    QWidget#cinemaRoot QLabel#cinemaMeta {{font-size:14px;color:{ink};background:rgba(100,100,100,45);border:1px solid rgba(150,150,150,35);border-radius:16px;padding:9px 14px;}}
    QWidget#cinemaRoot QLabel#cinemaMuted {{color:{muted};font-size:14px;}}
    QWidget#cinemaRoot QLabel#detailSynopsis {{font-size:16px;color:{ink};}}
    QWidget#cinemaRoot QPushButton#overviewArrow {{padding:0;font-size:24px;min-height:38px;}}
    QWidget#cinemaRoot QFrame#widgetTools {{background:{panel};border:1px solid {muted};border-radius:14px;}}
    QWidget#cinemaRoot QPushButton#winMin, QWidget#cinemaRoot QPushButton#winMax,
    QWidget#cinemaRoot QPushButton#winClose {{padding:0;min-height:0;border-radius:4px;background:transparent;}}
    QWidget#cinemaRoot QFrame#detailHero {{background:transparent;}}
    QWidget#cinemaRoot QLabel#pageDescription {{font-size:14px;color:{muted};}}
    QWidget#cinemaRoot QFrame#sidebar {{background:{panel};border:0;border-radius:18px;}}
    QWidget#cinemaRoot QPushButton#navButton {{background:transparent;color:{muted};text-align:left;padding:14px 12px;border-radius:12px;}}
    QWidget#cinemaRoot QPushButton#navButton:checked {{background:#383838;color:white;}}
    QWidget#cinemaRoot QPushButton#profileButton {{background:transparent;text-align:left;padding:10px 4px;border-radius:12px;}}
    """
