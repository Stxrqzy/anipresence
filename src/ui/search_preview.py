"""Non-activating anime preview, bound to the current search and hovered row."""
from collections import OrderedDict
import time

from PySide6.QtCore import Qt, QEvent, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QFrame, QVBoxLayout

from ..core.media_identity import media_id
from ..core.spoilers import SpoilerPolicy
from .details import text, excerpt
from .poster_preview import _load, _session
from .sidebar import colors
from .tasks import LatestTask


class SearchPreview(QFrame):
    def __init__(self, panel, owner):
        super().__init__(panel if panel.isWindow() else owner.centralWidget())
        self.panel = panel
        self.owner = owner
        self.setObjectName("searchPreview")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedSize(308, 194)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        self.title, self.facts, self.summary = text("", "previewTitle"), text(), text()
        for label in (self.title, self.facts, self.summary):
            layout.addWidget(label)
        layout.addStretch()
        self.task = LatestTask(self)
        self.task.completed.connect(self.receive)
        self.delay = QTimer(self, interval=420, singleShot=True)
        self.delay.timeout.connect(self.present)
        self.cache = OrderedDict()
        self.next_request = 0.
        self.target = None
        self.hide()
        panel.results.setMouseTracking(True)
        panel.results.entered.connect(self.hover)
        panel.results.viewportEntered.connect(self.dismiss)
        panel.results.viewport().installEventFilter(self)
        panel.results.verticalScrollBar().valueChanged.connect(self.dismiss)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Leave, QEvent.Hide, QEvent.Resize):
            self.dismiss()
        return False

    def reset(self):
        self.dismiss()
        self.cache.clear()

    def dismiss(self, *_):
        self.target = None
        self.row = {}
        self.delay.stop()
        self.task.cancel_pending()
        self.hide()
        for label in (self.title, self.facts, self.summary):
            label.clear()

    def hover(self, index):
        self.dismiss()
        row = index.data(Qt.UserRole) or {}
        if (not row.get("command") and not row.get("query") and not row.get("workspace_kind")
                and row.get("media_type", "ANIME") == "ANIME" and not self.panel.private()
                and not (self.owner.cfg.data.hide_adult_content and (row.get("is_adult") or row.get("isAdult")))):
            self.target = (self.panel.session, index.row(), media_id(row))
            self.delay.start()

    def present(self):
        if (not self.target or self.panel.private() or not self.panel.isVisible() or self.panel.closing
                or self.target[0] is not self.panel.session):
            return
        view = self.panel.results
        cursor = view.viewport().mapFromGlobal(QCursor.pos())
        index = view.indexAt(cursor)
        if index.row() != self.target[1]:
            return
        host = self.parentWidget()
        rect = view.visualRect(index)
        anchor = view.viewport().mapTo(host, rect.topLeft())
        right = anchor.x() + rect.width() + 16
        x = right if right+self.width() <= host.width()-8 else anchor.x()-self.width()-16
        y = anchor.y() + (rect.height()-self.height())//2
        if x < 8:
            pointer = view.viewport().mapTo(host, cursor)
            x = max(8, min(host.width()-self.width()-8, pointer.x()-self.width()//2))
            y = pointer.y()+12 if pointer.y() < host.height()/2 else pointer.y()-self.height()-12
        self.move(x, max(8, min(y, host.height()-self.height()-8)))
        c = colors(self.owner)
        self.setStyleSheet(f"""
            QFrame#searchPreview {{background:{c['surface'].name()};border:1px solid {c['edge'].name()};border-radius:16px;}}
            QLabel {{background:transparent;color:{c['muted'].name()};font-size:13px;}}
            QLabel#previewTitle {{font-weight:700;font-size:16px;color:{c['text'].name()};}}
        """)
        self.row = index.data(Qt.UserRole)
        identity = self.target[2]
        expiry, extra = self.cache.get(identity, (0, {}))
        cfg, ctrl = self.owner.cfg.data, self.owner.controller
        session = _session(ctrl, cfg)
        now = time.monotonic()
        if expiry < now:
            extra = {}
            if (session and identity and not self.row.get("description") and cfg.performance_profile != "low"
                    and now >= self.next_request and not SpoilerPolicy(cfg, session[0]).hides("description", self.row)):
                self.next_request = now + 2
                self.task.submit(self.target, lambda: _load(ctrl, cfg, session, identity))
        self.display(extra)
        self.show()
        self.raise_()

    def receive(self, token, result):
        if (token != self.target or not self.isVisible() or self.panel.private()
                or self.panel.account_generation != self.owner.controller._account_generation):
            return
        self.cache[token[2]] = (time.monotonic() + (60 if "error" in result else 600), result)
        while len(self.cache) > 24:
            self.cache.popitem(last=False)
        self.display(result)

    def display(self, extra):
        entry = {**self.row, **extra}
        self.title.setText(excerpt(self.title, entry.get("title") or "Anime", 2, 274))
        score = entry.get("mean_score")
        info = [f"★ {score/10:.1f}" if score else "", entry.get("format"), entry.get("season_year"),
                f"{entry['episodes']} episodes" if entry.get("episodes") else ""]
        self.facts.setText("  ·  ".join(str(item) for item in info if item))
        description = entry.get("description") or " · ".join(entry.get("genres") or []) or "Open for details"
        if SpoilerPolicy(self.owner.cfg.data, self.owner.controller.active_anilist_account).hides("description", entry):
            description = "Synopsis hidden by spoiler settings."
        self.summary.setText(excerpt(self.summary, description[:4096], 5, 274))
