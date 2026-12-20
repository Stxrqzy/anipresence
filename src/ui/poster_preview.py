"""One non-activating, keyboard-accessible preview shared by a window's poster grids."""
import time
from collections import OrderedDict

from PySide6.QtCore import QEvent, QPersistentModelIndex, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..anime.browse import poster_metadata
from ..core.media_identity import media_id
from ..core.privacy import outbound_context
from .details import excerpt, text
from .sidebar import colors
from .tasks import LatestTask
from .trailer import embed_url


def _session(controller, cfg):
    if not hasattr(controller, "privacy") or cfg.privacy_mode or controller.privacy.active():
        return None
    return (controller.active_anilist_account, controller._account_generation,
            controller.privacy.epoch, cfg.hide_adult_content, cfg.performance_profile)


def _load(controller, cfg, session, identity):
    if _session(controller, cfg) != session:
        return {}
    with outbound_context(controller.privacy, session[2], "sync"):
        return poster_metadata(identity, cfg.hide_adult_content)


class PosterPreview(QFrame):
    def __init__(self, owner):
        super().__init__(owner)
        self.hide()
        self.setObjectName("posterPreview")
        self.grid = None
        self.session = None
        self.delay = QTimer(self, singleShot=True, interval=480)
        self.delay.timeout.connect(self.present)
        self.grace = QTimer(self, singleShot=True, interval=210)
        self.grace.timeout.connect(self.dismiss)
        self.request = QTimer(self, singleShot=True)
        self.request.timeout.connect(self._fetch)
        self.task = LatestTask(self)
        self.task.completed.connect(self._receive)
        self.cache = OrderedDict()
        self.next_request = 0.
        owner.bridge.privacy_changed.connect(self._check_session)
        owner.bridge.recent.connect(self._check_session)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(7)
        header = QHBoxLayout()
        self.title = text("", "previewTitle")
        header.addWidget(self.title, 1)
        close = QPushButton("×")
        close.setObjectName("previewClose")
        close.setAccessibleName("Close preview (Escape)")
        close.setFixedSize(28, 28)
        close.clicked.connect(self.dismiss)
        header.addWidget(close, 0, Qt.AlignTop)
        layout.addLayout(header)
        meta = QHBoxLayout()
        meta.setSpacing(10)
        self.rating = text("", "previewRating")
        self.rating.setWordWrap(False)
        meta.addWidget(self.rating)
        self.facts = text("", "previewFacts")
        meta.addWidget(self.facts, 1, Qt.AlignVCenter)
        layout.addLayout(meta)
        self.genres = text("", "previewGenres")
        self.synopsis = text("", "previewSynopsis")
        for label in (self.title, self.facts, self.genres, self.synopsis):
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        layout.addWidget(self.genres)
        layout.addWidget(self.synopsis, 1)
        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.details = QPushButton("Details")
        self.details.setObjectName("previewDetails")
        self.trailer = QPushButton("Trailer")
        self.library = QPushButton("Library…")
        self.queue = QPushButton("Queue")
        self.queue.setAccessibleName("Add to Smart Queue")
        for button in (self.details, self.trailer, self.library, self.queue):
            actions.addWidget(button, 1)
            button.clicked.connect(self._action)
        for button in self.findChildren(QPushButton):
            button.setCursor(Qt.PointingHandCursor)
        layout.addLayout(actions)

    def _check_session(self):
        owner = self.window()
        session = _session(owner.controller, owner.cfg.data)
        if session != self.session:
            self.dismiss()
            self.cache.clear()
            self.session = session
        return session

    def target(self, grid, index, keyboard=False):
        if self.grid is grid and self.index == index and not keyboard:
            self.grace.stop()
            return
        self.dismiss()
        bar = getattr(self.window(), "_topbar", None)
        if (not self._check_session() or QApplication.activePopupWidget()
                or bar and bar.search.panel.isVisible()):
            return
        self.grid = grid
        self.index = QPersistentModelIndex(index)
        self.keyboard = keyboard
        QApplication.instance().installEventFilter(self)
        if keyboard:
            self.present()
        else:
            self.delay.start()

    def leave_poster(self):
        if not self.grid or self.keyboard or self.underMouse():
            return
        if self.delay.isActive():
            self.dismiss()
        elif not self.grace.isActive():
            self.grace.start()

    def enterEvent(self, event):
        self.grace.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self.grid and not self.keyboard:
            self.grace.start()
        super().leaveEvent(event)

    def dismiss(self):
        if self.grid is None:
            return
        grid, self.grid = self.grid, None
        self.index = QPersistentModelIndex()
        QApplication.instance().removeEventFilter(self)
        self.delay.stop()
        self.grace.stop()
        self.request.stop()
        self.task.cancel_pending()
        if self.isAncestorOf(QApplication.focusWidget()) and grid.isVisible():
            grid.setFocus(Qt.OtherFocusReason)
        self.hide()
        self.url = ""
        for label in (self.title, self.facts, self.genres, self.synopsis):
            label.clear()
        self.setAccessibleName("")
        self.details.setAccessibleDescription("")

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (QEvent.Wheel, QEvent.ApplicationDeactivate) or (
                kind in (QEvent.WindowDeactivate, QEvent.Resize) and obj is self.window()):
            self.dismiss()
        elif kind == QEvent.MouseButtonPress or (kind == QEvent.FocusIn and self.keyboard):
            if isinstance(obj, QWidget) and obj is not self and not self.isAncestorOf(obj):
                self.dismiss()
        elif kind == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self.dismiss()
                return True
            if isinstance(obj, QPushButton) and obj.parent() is self and event.key() in (Qt.Key_Return, Qt.Key_Enter):
                obj.click()
                return True
        return False

    def _entry(self):
        self._check_session()
        if self.grid is not None and self.grid.isVisible() and self.index.isValid():
            row = self.index.data(Qt.UserRole)
            if row and row.get("media_type", "ANIME") == "ANIME" and not (
                    self.window().cfg.data.hide_adult_content and (row.get("is_adult") or row.get("isAdult"))):
                return row
        self.dismiss()
        return None

    def present(self):
        row = self._entry()
        if not row or QApplication.activePopupWidget():
            self.dismiss()
            return
        owner, view = self.window(), self.grid.viewport()
        area = self.grid.poster_rect(self.grid.visualRect(self.index)).toRect()
        area = area.intersected(view.visibleRegion().boundingRect())
        if area.isEmpty() or (not self.keyboard and not area.contains(view.mapFromGlobal(QCursor.pos()))):
            self.dismiss()
            return
        anchor = QRect(view.mapTo(owner, area.topLeft()), area.size())
        bounds = owner.rect().adjusted(8, 8, -8, -8)
        self.setFixedSize(min(372, bounds.width()), min(278, bounds.height()))
        x = anchor.right() + 5
        y = anchor.center().y() - self.height()//2
        if x + self.width() > bounds.right():
            x = anchor.left() - self.width() - 4
            if x < bounds.left():
                # Compact windows: put the card above or below the pointer.
                mid = anchor.center() if self.keyboard else owner.mapFromGlobal(QCursor.pos())
                x = mid.x() - self.width()//2
                y = mid.y() - self.height() - 8 if mid.y() > bounds.center().y() else mid.y() + 8
        self.move(max(bounds.left(), min(x, bounds.right()-self.width()+1)),
                  max(bounds.top(), min(y, bounds.bottom()-self.height()+1)))
        self._apply_theme(owner)
        self.identity = media_id(row)
        expiry, extra = self.cache.get(self.identity, (0, None))
        if expiry <= time.monotonic():
            extra = None
        missing = not row.get("description") or "trailer_url" not in row
        self.loading = bool(missing and self.identity and extra is None and owner.cfg.data.performance_profile != "low")
        self._render(row, extra or {})
        self.show()
        self.raise_()
        if self.keyboard:
            self.details.setFocus(Qt.ShortcutFocusReason)
        self._schedule_request()

    def _apply_theme(self, owner):
        from .theme_art import effects
        c = {k: v.name() for k, v in colors(owner).items()}
        c["radius"] = effects(owner.cfg.data)["radius"]
        if getattr(self, "_colors", None) == c:
            return
        self._colors = c
        light = owner._applied_theme == "light"
        self.setStyleSheet(f"""
            QFrame#posterPreview {{background:{c['surface']}; border:1px solid {c['edge']}; border-radius:{min(c['radius'], 16)}px;}}
            QLabel {{background:transparent; border:0; padding:0; color:{c['text']}; font-size:14px;}}
            QLabel#previewTitle {{font-size:18px; font-weight:700;}}
            QLabel#previewRating {{background:rgba(236,175,40,35); border-radius:7px; padding:3px 7px;
                                 font-weight:700; font-size:13px; color:{'#744100' if light else '#ffda76'};}}
            QLabel#previewFacts {{font-size:13px; font-weight:600;}}
            QLabel#previewGenres {{color:{c['muted']}; font-size:13px;}}
            QPushButton {{font-size:13px; padding:6px 0; min-height:18px; border-radius:{min(c['radius'], 15)}px;}}
            QPushButton#previewClose {{padding:0; min-height:26px; font-size:18px; border-radius:{min(c['radius'], 13)}px;}}
        """)
        self.ensurePolished()

    def _render(self, row, extra):
        width = self.width() - 36
        title = row.get("title_english") or row.get("title") or "Unknown"
        self.setAccessibleName(f"Preview: {title}")
        self.title.setText(excerpt(self.title, title, 2, width-36))
        score = row.get("mean_score") or extra.get("mean_score")
        self.rating.setText(f"Rating  {score/10:.1f}/10" if score else "Not rated")
        episodes = row.get("episodes")
        facts = [row.get("season_year"), row.get("format"), f"{episodes} eps" if episodes else ""]
        self.facts.setText("  ·  ".join(str(s) for s in facts if s))
        genres = " · ".join(row.get("genres") or extra.get("genres") or [])
        self.genres.setText(self.genres.fontMetrics().elidedText(genres, Qt.ElideRight, width))
        description = row.get("description") or extra.get("description")
        if not description:
            description = "Loading synopsis…" if self.loading else "No synopsis available."
        self.synopsis.setText(excerpt(self.synopsis, description[:4096], 5, width))
        self.details.setAccessibleDescription(" ".join((title, self.rating.text(), self.facts.text(), genres,
                                                        self.synopsis.text())))
        url = row.get("trailer_url") or extra.get("trailer_url") or ""
        self.url = url if embed_url(url) else ""
        self.trailer.setEnabled(bool(self.url))
        self.library.setEnabled(bool(self.identity))
        self.queue.setEnabled(bool(self.identity))

    def _schedule_request(self):
        # Only the currently visible card can request work. Wait for an older
        # lookup to finish before applying the cooldown to the newest target.
        if self.isVisible() and self.loading and not self.task.running:
            self.request.start(max(0, round((self.next_request-time.monotonic())*1000)))

    def _fetch(self):
        if not self._entry():
            return
        controller, cfg = self.window().controller, self.window().cfg.data
        token = self.session, self.identity
        self.next_request = time.monotonic() + 2.5
        self.task.submit(token, lambda: _load(controller, cfg, *token))

    def _receive(self, token, result):
        session, identity = token
        if session != self._check_session():
            self._schedule_request()
            return
        if "error" in result:
            self.next_request = time.monotonic() + 15
            result = {}
        self.cache[identity] = (time.monotonic() + (600 if result else 60), result)
        while len(self.cache) > 64:
            self.cache.popitem(last=False)
        if self.isVisible() and self.identity == identity:
            row = self._entry()
            if row:
                self.loading = False
                self._render(row, result)
        else:
            self._schedule_request()

    def _action(self):
        row = self._entry()
        if not row:
            return
        grid, button, url = self.grid, self.sender(), self.url
        pos = self.library.mapToGlobal(QPoint(0, self.library.height()))
        item = grid.item(self.index.row())
        self.dismiss()
        if button is self.details:
            grid.itemActivated.emit(item)
        elif button is self.library:
            grid.status_requested.emit(row, pos)
        elif button is self.queue:
            self.window()._open_organization(entry=row)
        elif button is self.trailer and url:
            from .trailer import show_trailer
            show_trailer(self.window(), url)
