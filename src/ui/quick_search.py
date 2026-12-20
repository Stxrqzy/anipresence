"""Keyboard-first local search with debounced, bounded catalogue requests."""
import re
import time
from collections import OrderedDict
from PySide6.QtCore import (Qt, QEvent, QTimer, QPoint, QRectF, QSize, QSignalBlocker,
                            QVariantAnimation, QEasingCurve)
from PySide6.QtGui import QColor, QPen, QTextCharFormat, QTextLayout
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame, QVBoxLayout, QHBoxLayout, QLineEdit,
                               QLabel, QListWidgetItem, QPushButton, QStyledItemDelegate,
                               QGraphicsOpacityEffect, QStyle, QWidget)
from ..anime.browse import catalogue
from ..core.media_identity import MediaIdentity, media_id, normalized_title
from .tasks import LatestTask
from .anime_list import OwnedList
from .details import artwork_placeholder
from .poster import draw_filled_pixmap
from ..core.palette import SCOPES, parse_query
from .dialogs import ReferenceDialog
from .sidebar import colors
from .motion import duration


class SearchResultDelegate(QStyledItemDelegate):
    def __init__(self,dialog):
        super().__init__(dialog.results);self.dialog=dialog

    def sizeHint(self,option,index):
        return QSize(260,getattr(self.dialog, "row_height", 96))

    def paint(self,p,option,index):
        entry=index.data(Qt.UserRole) or {};w=self.dialog.owner
        light=w._applied_theme=="light";selected=bool(option.state & QStyle.State_Selected)
        p.save();p.setRenderHint(p.RenderHint.Antialiasing)
        rect=QRectF(option.rect).adjusted(2,3,-2,-3)
        c = colors(w); fill = QColor(c["accent"]); fill.setAlpha(45 if selected else 0)
        p.setPen(QPen(c["accent"] if selected else c["edge"],1) if selected else Qt.NoPen);p.setBrush(fill)
        p.drawRoundedRect(rect,12,12)
        height = min(72, max(40, rect.height()-16))
        art=QRectF(rect.left()+10,rect.top()+8,height*2/3,height)
        url=entry.get("cover") or entry.get("cover_url") or entry.get("anilist_cover") or ""
        artwork_placeholder(p,art,light)
        if url:
            image=w._images.get(w._cover_cache_path(url),96,144)
            if not image.isNull():
                draw_filled_pixmap(p,art,image,7)
            elif not w.cfg.data.privacy_mode and not w.controller.privacy.active():
                w._request_library_poster(url)
        badge = selected and rect.width() > 450
        x=art.right()+14;width=max(0,int(rect.right()-x-(72 if badge else 12)))
        p.setPen(c["text"])
        font=p.font();font.setBold(True);p.setFont(font)
        title = p.fontMetrics().elidedText(entry.get("title") or "Unknown", Qt.ElideRight, width)
        layout = QTextLayout(title, font)
        highlights = []
        field = getattr(self.dialog, "search", None)
        term = parse_query(field.text())[1].lstrip(">").strip() if isinstance(field, QLineEdit) else ""
        words = term[:160].split()[:12]
        if words:
            style = QTextCharFormat()
            tint = QColor(c["accent"])
            tint.setAlpha(88)
            style.setBackground(tint)
            for match in re.finditer("|".join(map(re.escape, words)), title, re.I):
                start = len(title[:match.start()].encode("utf-16-le"))//2
                length = len(match[0].encode("utf-16-le"))//2
                span = QTextLayout.FormatRange()
                span.start, span.length, span.format = start, length, style
                highlights.append(span)
        layout.setFormats(highlights)
        layout.beginLayout()
        line = layout.createLine()
        if line.isValid():
            line.setLineWidth(width)
            line.draw(p, QRectF(x,rect.top()+20,width,25).topLeft())
        layout.endLayout()
        font.setBold(False);p.setFont(font)
        p.setPen(c["muted"])
        subtitle=" · ".join(str(v) for v in (entry.get("search_source"),entry.get("format"),entry.get("season_year")) if v)
        p.drawText(QRectF(x,rect.top()+46,width,24),Qt.AlignVCenter,p.fontMetrics().elidedText(subtitle,Qt.ElideRight,width))
        if badge:
            chip = QRectF(rect.right()-62,rect.center().y()-14,50,28)
            p.setPen(Qt.NoPen);p.setBrush(c["surface"]);p.drawRoundedRect(chip,8,8)
            p.setPen(c["muted"]);p.drawText(chip,Qt.AlignCenter,"Enter")
        if not selected:
            p.setPen(c["edge"]);p.drawLine(int(x),int(rect.bottom()),int(rect.right()-10),int(rect.bottom()))
        if option.state & QStyle.State_HasFocus:
            p.setPen(QPen(QColor("#ffffff" if selected else w.cfg.data.accent),2));p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rect.adjusted(1,1,-1,-1),11,11)
        p.restore()


def search_index(library,history):
    # Only title-only legacy rows need the full alias/signature map.
    entries = [*library, *history]
    key_for = media_id if all(media_id(e) for e in entries) else MediaIdentity(entries).key
    rows={}
    for entry in library:
        key=key_for(entry)
        rows[key]=dict(entry,search_source="Library")
    seen=set()
    for entry in history:
        key=key_for(entry)
        if key in seen:continue
        seen.add(key)
        base=rows.get(key,{})
        rows[key]={**base,**entry,"search_source":"Library · History" if base else "History"}
        rows[key]["aliases"]=list(dict.fromkeys([*(base.get("aliases") or []),*(entry.get("aliases") or [])]))
    return [(normalized_title(" ".join([e.get("title") or "",e.get("title_english") or "",*(e.get("aliases") or [])])),e)
            for e in rows.values()]


def local_matches(index,query,limit=20):
    query=normalized_title(query)
    if not query:
        return [e for _, e in index[:limit]]
    words=query.split()
    matched=[e for text,e in index if all(word in text for word in words)]
    def rank(entry):
        title = normalized_title(entry.get("title"))
        return not title.startswith(query), title
    matched.sort(key=rank)
    return matched[:limit]


class _Search:
    """Shared catalogue, workspace and command handling for both search surfaces."""

    def setup_search(self, window, layout, search):
        self.owner=window;self.generation=0;self.index=[];self.local=[]
        self.session = None
        self._snapshot = None
        self.terms = []
        self.catalogue_cache = OrderedDict()
        self.trending = []
        self.trending_at = 0.
        self.trend_task = LatestTask(self)
        self.trend_task.completed.connect(self.trending_loaded)
        self.trend_delay = QTimer(self, interval=300, singleShot=True)
        self.trend_delay.timeout.connect(self.load_trending)
        self.closing = False
        self.reveal = 1.
        self.motion = QVariantAnimation(self)
        self.motion.valueChanged.connect(self._set_reveal)
        self.motion.finished.connect(self._finish_motion)
        self.workspace_index=[]; self.recent_commands=[]
        self.search = search
        self.search.setClearButtonEnabled(True)
        scopes = QHBoxLayout(); self.scope_buttons = {}
        for scope in SCOPES:
            button = QPushButton("@"+scope); button.setCheckable(True)
            button.clicked.connect(lambda checked=False, value=scope: self.set_scope(value))
            scopes.addWidget(button); self.scope_buttons[scope] = button
        scopes.addStretch(); layout.addLayout(scopes)
        self.results=OwnedList();self.results.setWordWrap(True);layout.addWidget(self.results,1)
        self.results.setItemDelegate(SearchResultDelegate(self));self.results.setUniformItemSizes(True)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        window._images.ready.connect(self.results.viewport().update)
        footer=QHBoxLayout();self.status=QLabel();self.status.setWordWrap(True);footer.addWidget(self.status,1)
        self.retry=QPushButton("Retry");self.retry.clicked.connect(self.request);footer.addWidget(self.retry);self.retry.hide()
        self.clear_history = QPushButton("Clear recent")
        self.clear_history.clicked.connect(lambda: self.save_term(""))
        self.clear_history.setFocusPolicy(Qt.NoFocus)
        footer.addWidget(self.clear_history)
        self.clear_history.hide()
        layout.addLayout(footer)
        hint=QLabel("↑ ↓  navigate     ·     Enter  open     ·     Esc  close");layout.addWidget(hint)
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.setInterval(350);self.timer.timeout.connect(self.request)
        self.task=LatestTask(self);self.task.completed.connect(self.receive)
        self.workspace_task=LatestTask(self);self.workspace_task.completed.connect(self.workspace_loaded)
        self.history_task=LatestTask(self)
        self.search.textChanged.connect(self.changed)
        self.search.returnPressed.connect(self.activate_current)
        self.results.itemActivated.connect(self.activate)
        self.results.itemClicked.connect(self.activate)
        from .search_preview import SearchPreview
        self.preview = SearchPreview(self, window)
        window.bridge.recent.connect(self.account_changed)
        window.bridge.privacy_changed.connect(self.invalidate)

    def invalidate(self, *_):
        self._snapshot = None
        self.terms = []
        self.trending = []
        self.trending_at = 0.
        self.catalogue_cache.clear()
        self.preview.reset()
        if self.isVisible():
            self._close_now()

    def account_changed(self, *_):
        if getattr(self, "account_generation", None) != self.owner.controller._account_generation:
            self.invalidate()

    def _animate(self, opening):
        cfg = self.owner.cfg.data
        self.motion.stop()
        self.closing = not opening
        if not cfg.smooth_animations or cfg.performance_profile == "low":
            self._finish_motion()
            return
        start = self.reveal if self.isVisible() else 0.
        self.motion.setDuration(duration(cfg, 190 if opening else 140))
        self.motion.setEasingCurve(QEasingCurve.OutCubic if opening else QEasingCurve.InQuad)
        self.motion.setStartValue(start)
        self.motion.setEndValue(1. if opening else 0.)
        self._set_reveal(start)
        self.motion.start()

    def _finish_motion(self):
        if self.closing:
            self._close_now()
        else:
            self._set_reveal(1.)

    def dismiss(self):
        if not self.isVisible() or self.closing:
            return
        self.generation += 1
        self.timer.stop()
        self.task.cancel_pending()
        self.workspace_task.cancel_pending()
        self.stop_suggestions()
        self._animate(False)

    def stop_suggestions(self):
        self.trend_delay.stop()
        self.trend_task.cancel_pending()
        self.preview.dismiss()

    def private(self):
        return self.owner.controller.privacy.active() or self.owner.cfg.data.privacy_mode

    def save_term(self, term):
        if self.private() or self.account_generation != self.owner.controller._account_generation:
            return
        from ..core.palette import remember_search
        from ..core.private_store import PrivateStore
        ctrl = self.owner.controller
        account, path, epoch, gen = ctrl.active_anilist_account, ctrl.private_path, ctrl.privacy.epoch, self.account_generation
        cfg = self.owner.cfg
        def save():
            if gen == ctrl._account_generation and epoch == ctrl.privacy.epoch and not ctrl.privacy.active() and not cfg.data.privacy_mode:
                remember_search(PrivateStore(path, account), term)
        self.history_task.submit(gen, save)
        if not term:
            self.terms = []
            self.changed()

    def load_trending(self):
        if (self.private() or self.closing or not self.isVisible() or self.search.text().strip()
                or self.owner.cfg.data.performance_profile == "low" or time.monotonic() < self.trending_at):
            return
        w = self.owner
        self.trending_at = time.monotonic()+60
        ctrl, cfg = w.controller, w.cfg
        epoch, gen, hidden = ctrl.privacy.epoch, self.account_generation, cfg.data.hide_adult_content
        def load():
            from ..core.privacy import outbound_context
            if gen != ctrl._account_generation or ctrl.privacy.active() or cfg.data.privacy_mode:
                return {}
            with outbound_context(ctrl.privacy, epoch, "sync"):
                return catalogue({"sort":["TRENDING_DESC"], "adult":False if hidden else None}, 1)
        self.trend_task.submit(self.session, load)

    def trending_loaded(self, session, result):
        if (self.session is session and not self.private() and not self.closing and self.isVisible()
                and self.account_generation == self.owner.controller._account_generation and result.get("entries")):
            self.trending = result["entries"][:8]
            self.trending_at = time.monotonic()+600
            if not self.search.text().strip():
                self.changed()

    def suggestions(self):
        private = self.private()
        terms = [] if private else self.terms
        self.clear_history.setVisible(bool(terms))
        rows = [{"title":s, "search_source":"Recent search", "query":s} for s in terms]
        home = self.owner._cinema_overview
        trend = []
        if not private:
            if home.workspace.current() == home.workspace.session and "trending" not in home.dashboard_profile["hidden"]:
                trend = home.workspace.sections["trending"].rows
            if not trend:
                trend = self.trending
                if time.monotonic() >= self.trending_at:
                    self.trend_delay.start()
        rows.extend(dict(e, search_source="Trending on AniList") for e in trend[:8]
                    if not (self.owner.cfg.data.hide_adult_content and (e.get("is_adult") or e.get("isAdult"))))
        seen = {media_id(e) for e in rows if media_id(e)}
        rows.extend(e for _,e in self.index[:20] if not media_id(e) or media_id(e) not in seen)
        self.local = rows
        self.render(rows)
        self.status.setText("Local search only while privacy is on." if private else "Type to search or use > for commands.")

    def prepare(self):
        w=self.owner
        self.account_generation = w.controller._account_generation
        self.session = object()
        self.workspace_index=[]; self.recent_commands=[]
        library = (w._library_modern.entries if getattr(w, "_library_account_generation", self.account_generation)
                   == self.account_generation else [])
        history = w.controller.watchlog.history(w.controller.recent.items(), copy_result=False)
        # LibraryPanel and WatchLog replace their snapshots on edits. Keep just
        # one index, scoped to these exact inputs and this privacy session.
        scope = (self.account_generation, w.controller.privacy.epoch,
                 w.cfg.data.privacy_mode, w.cfg.data.hide_adult_content)
        cached = self._snapshot
        if cached and cached[0] != scope:
            self.terms = []
            self.trending = []
            self.trending_at = 0.
            self.catalogue_cache.clear()
            self.preview.reset()
        if cached and cached[0] == scope and cached[1] is library and cached[2] is history:
            self.index = cached[3]
        else:
            index = search_index(library, history)
            self.index = [(title, row) for title, row in index
                          if not (scope[3] and (row.get("is_adult") or row.get("isAdult")))]
            self._snapshot = (scope, library, history, self.index)
        account, path = w.controller.active_anilist_account, w.controller.private_path
        anime, hide_adult, private = library, w.cfg.data.hide_adult_content, self.private()
        def work():
            from ..core.private_store import PrivateStore
            from ..core.palette import workspace_entries, recent_commands, recent_searches
            store = PrivateStore(path, account)
            return {"entries": workspace_entries(store, anime, hide_adult), "recent": recent_commands(store),
                    "terms": [] if private else recent_searches(store)}
        self.workspace_task.submit(self.session, work)

    def workspace_loaded(self, session, result):
        if (session is not self.session or not self.isVisible() or self.closing
                or self.account_generation != self.owner.controller._account_generation):
            return
        self.workspace_index = [(normalized_title(e.get("title") or ""), e) for e in result.get("entries", [])]
        self.recent_commands = result.get("recent", [])
        self.terms = result.get("terms", [])
        self.changed()

    def changed(self):
        self.generation+=1;self.timer.stop();self.task.cancel_pending();self.retry.hide()
        self.stop_suggestions()
        self.clear_history.hide()
        query=self.search.text().strip()
        scope, term = parse_query(query)
        for key, button in self.scope_buttons.items():
            button.setChecked(scope == key)
        if not query:
            self.suggestions()
            return
        if query.startswith(">"):
            words = query[1:].casefold().split()
            commands = [(f"page:{i}", f"Go to {name}") for i, name in enumerate(self.owner._page_names)]
            commands.extend([("insights", "Open activity explorer and Wrapped"),
                             ("smart", "Find your next story"),
                             ("sidebar", "Show or hide sidebar"),
                             ("tv", "Toggle TV / keyboard mode"),
                             ("dashboard", "Customize dashboard")])
            commands.extend([("queue", "Open Smart Queue"), ("collections", "Open Smart Collections"),
                             ("backlog", "Choose between my backlog"), ("notifications", "Open Notifications"),
                             ("editor", "Open advanced library editor"), ("sync", "Review pending anime updates"),
                             ("library_sync", "Review pending library changes"), ("diagnostics", "Open detection diagnostics"),
                             ("account", "Open account and sync settings")])
            commands.extend([("mini", "Open floating mini-player"), ("presence", "Edit Discord presence"),
                             ("incognito", "Toggle Incognito privacy"), ("privacy", "Configure Incognito protections"),
                             ("rewind", "Open cinematic Rewind"), ("backup", "Backup and restore private data")])
            from .anime_hub import AnimeHub
            commands.extend(("hub:"+page, "Open Anime "+page) for page in AnimeHub.PAGES)
            commands.sort(key=lambda pair: self.recent_commands.index(pair[0]) if pair[0] in self.recent_commands else 100)
            self.local = [{"title": title, "command": key, "search_source": "Command"}
                          for key, title in commands if all(word in title.casefold() for word in words)]
            self.render(self.local)
            self.status.setText("Commands · Enter to run" if self.local else "No matching commands.")
            return
        # Never send a private search to AniList if its scope is no longer available.
        if query.startswith("@") and not scope:
            self.local = []
            self.render([])
            self.status.setText("Choose a search scope above.")
            return
        if scope == "anime":
            index = self.index
        elif scope:
            index = [(text, e) for text, e in self.workspace_index if e.get("search_scope") == scope]
        else:
            index = self.index + self.workspace_index
        self.local=local_matches(index,term,40)
        self.render(self.local)
        if scope:
            self.status.setText(f"@{scope} · {len(self.local)}" if self.local else f"No matches in @{scope}.")
        elif self.owner.controller.privacy.active() or self.owner.cfg.data.privacy_mode:
            self.status.setText("Local search only while privacy is on.")
        elif len(query)>=2:
            cached = self.catalogue_cache.get(normalized_title(query))
            if cached and time.monotonic() < cached[0]:
                self.receive(self.generation, cached[1])
                return
            self.status.setText("Local matches ready · Searching AniList…");self.timer.start()
        else:
            self.status.setText("Type two characters for AniList or > for commands.")

    def set_scope(self, scope):
        current, term = parse_query(self.search.text())
        self.search.setText(term if current == scope else "@"+scope+" "+term)
        self.search.setFocus()

    def request(self):
        query=self.search.text().strip()
        if (len(query)<2 or query.startswith((">", "@")) or not self.isVisible() or self.closing
                or self.owner.controller.privacy.active() or self.owner.cfg.data.privacy_mode
                or self.account_generation != self.owner.controller._account_generation):return
        self.retry.hide();self.status.setText("Searching AniList…")
        filters={"search":query,"adult":False if self.owner.cfg.data.hide_adult_content else None,"sort":["SEARCH_MATCH"]}
        ctrl, cfg = self.owner.controller, self.owner.cfg
        epoch, account = ctrl.privacy.epoch, self.account_generation
        def search_catalogue():
            from ..core.privacy import outbound_context
            if ctrl._account_generation != account or ctrl.privacy.active() or cfg.data.privacy_mode:
                return {}
            with outbound_context(ctrl.privacy, epoch, "sync"):
                return catalogue(filters, 1)
        self.task.submit(self.generation, search_catalogue)

    def receive(self,generation,result):
        if (generation!=self.generation or not self.isVisible()
                or self.private() or self.closing or self.account_generation != self.owner.controller._account_generation):return
        if result.get("error"):
            self.status.setText("AniList unavailable. Local results are still available.");self.retry.show();return
        key = normalized_title(self.search.text())
        if key not in self.catalogue_cache or self.catalogue_cache[key][1] is not result:
            self.catalogue_cache[key] = (time.monotonic()+300, result)
        self.catalogue_cache.move_to_end(key)
        while len(self.catalogue_cache) > 24:
            self.catalogue_cache.popitem(last=False)
        ids={media_id(e) for e in self.local if media_id(e) and e.get("media_type", "ANIME") == "ANIME"}
        names={normalized_title(e.get("title")) for e in self.local}
        remote=[dict(e,search_source="AniList") for e in result.get("entries",[])
                if media_id(e) not in ids and normalized_title(e.get("title")) not in names
                and not (self.owner.cfg.data.hide_adult_content and (e.get("is_adult") or e.get("isAdult")))][:15]
        self.render([*self.local,*remote])
        self.status.setText(f"{len(self.local)} local · {len(remote)} catalogue results" if self.local or remote else "No matches. Try another title.")

    def render(self,entries):
        self.preview.dismiss()
        current=self.results.currentItem()
        selected=current.data(Qt.UserRole) if current else None
        self.results.clear()
        for entry in entries:
            item=QListWidgetItem(f"{entry.get('title') or 'Unknown'}\n{entry['search_source']}")
            item.setData(Qt.UserRole,entry);self.results.addItem(item)
        if entries:self.results.setCurrentRow(next((i for i,e in enumerate(entries) if e == selected),0))

    def activate_current(self):
        if self.results.currentItem():self.activate(self.results.currentItem())

    def activate(self,item):
        if not self.isVisible() or self.closing or item is None:
            return
        entry=item.data(Qt.UserRole)
        if not entry:return
        if self.account_generation != self.owner.controller._account_generation:
            self.reject();return
        if entry.get("query"):
            self.search.setText(entry["query"])
            self.search.setFocus()
            return
        term = self.search.text().strip()
        if (term and len(term) <= 100 and not term.startswith(("@", ">")) and not entry.get("workspace_kind")
                and not entry.get("command") and not entry.get("is_adult") and not entry.get("isAdult")):
            self.save_term(term)
        self.accept()
        command = entry.get("command")
        if command == "incognito":
            self.owner._toggle_incognito(); return
        if command == "privacy":
            self.owner._open_incognito(); return
        if command:
            from ..core.palette import remember_command
            from ..core.private_store import PrivateStore
            path, account = self.owner.controller.private_path, self.owner.controller.active_anilist_account
            self.history_task.submit(self.account_generation, lambda: remember_command(PrivateStore(path, account), command))
        kind = entry.get("workspace_kind")
        if kind in {"collections", "queue"}:
            self.owner._open_organization("Collections" if kind == "collections" else "Queue",
                                          collection_id=entry["workspace_id"] if kind == "collections" else None)
        elif not command:
            self.owner._open_anime(entry)
        elif command.startswith("page:"):
            self.owner._navigate(int(command.split(":")[1]))
        elif command.startswith("hub:"):
            self.owner._open_anime_hub(command.split(":", 1)[1])
        elif command == "insights":
            self.owner._open_insights()
        elif command == "smart":
            self.owner._open_smart_search()
        elif command == "sidebar":
            self.owner._toggle_sidebar()
        elif command == "tv":
            self.owner.cfg.set(tv_mode=not self.owner.cfg.data.tv_mode)
            self.owner._apply_stylesheet()
        elif command == "dashboard":
            self.owner._cinema_overview.customize()
        elif command in {"queue", "collections", "backlog"}:
            self.owner._open_organization({"queue": "Queue", "collections": "Collections", "backlog": "Backlog"}[command])
        elif command == "notifications":
            self.owner._open_notifications()
        elif command == "mini":
            self.owner._open_mini_companion()
        elif command == "presence":
            self.owner._open_presence_designer()
        elif command == "rewind":
            self.owner._open_rewind()
        elif command == "backup":
            self.owner._open_backup()
        elif command == "diagnostics":
            self.owner._open_detection_diagnostics()
        elif command == "account":
            self.owner._navigate(self.owner._settings_tab_index)
        elif command == "sync":
            from .sync_queue import open_sync_queue
            open_sync_queue(self.owner)
        elif command in {"editor", "library_sync"}:
            from .library_editor import LibraryEditorDialog
            from .library_pending import LibraryPendingDialog
            dialog = (LibraryEditorDialog if command == "editor" else LibraryPendingDialog)(self.owner)
            dialog.exec(); dialog.deleteLater()

    def closed(self,*_):
        self.motion.stop()
        self.stop_suggestions()
        self.closing = False
        self.session = None
        self.generation+=1;self.timer.stop();self.task.cancel_pending()
        self.workspace_task.cancel_pending()
        self.index = []
        self.local.clear()
        self.workspace_index.clear()
        self.recent_commands.clear()
        self.results.clear()


class QuickSearch(_Search, ReferenceDialog):
    def __init__(self, window):
        super().__init__(window, "Command Palette")
        self.setObjectName("quickSearchDialog")
        self.notice.hide()
        search = QLineEdit()
        search.setPlaceholderText("Search anime, commands, settings, or collections…")
        search.installEventFilter(self)
        self.body.addWidget(search)
        self.setup_search(window, self.body, search)
        self.finished.connect(self.closed)

    def closed(self, *_):
        super().closed()
        with QSignalBlocker(self.search):
            self.search.setText("")

    def _set_reveal(self, value):
        self.reveal = value
        self.setWindowOpacity(value)

    def reject(self):
        self.dismiss()

    def _close_now(self):
        super().reject()

    def present(self):
        self.prepare()
        w = self.owner
        self.resize(min(820,w.width()-40),max(340,min(700,w.height()-60)))
        self._animate(True)
        self.show();self.raise_();self.activateWindow();self.search.setFocus();self.search.selectAll()
        self.changed()

    def eventFilter(self,watched,event):
        if event.type()==QEvent.KeyPress and watched is self.search and event.key() in (Qt.Key_Down,Qt.Key_Up):
            if self.results.count():
                self.results.setFocus()
                self.results.setCurrentRow(0 if event.key()==Qt.Key_Down else self.results.count()-1)
            return True
        return super().eventFilter(watched,event)


class SearchPanel(_Search, QFrame):
    """In-window dropdown. Keep keyboard focus and the text cursor in the title bar."""
    row_height = 80

    def __init__(self, window, search):
        super().__init__(window.centralWidget())
        self.setObjectName("searchPanel")
        self.setAccessibleName("Global search results")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)
        self.setup_search(window, layout, search)
        self.fade = QGraphicsOpacityEffect(self)
        self.fade.setEnabled(False)
        self.setGraphicsEffect(self.fade)
        for control in (*self.scope_buttons.values(), self.results, self.retry):
            control.setFocusPolicy(Qt.NoFocus)
        self.results.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.results.setMouseTracking(True)
        self.results.itemEntered.connect(self.results.setCurrentItem)
        self.hide()

    def apply_theme(self, c):
        self.setStyleSheet(f"""
            QFrame#searchPanel {{background:{c['background'].name()};
                border:1px solid {c['edge'].name()};border-radius:16px;}}
            QLabel {{background:transparent;color:{c['muted'].name()};}}
            QPushButton {{padding:8px 10px;}}
            QListWidget, QListWidget::item {{background:transparent;border:0;padding:0;outline:0;}}
        """)

    def present(self):
        if (not self.isVisible() or self.closing) and self.search.isVisible():
            preview = getattr(self.owner, "_poster_preview", None)
            if preview:
                preview.dismiss()
            self.prepare()
            self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
            self._animate(True)
            self.show()
            self.raise_()
            QApplication.instance().installEventFilter(self)
            self.changed()

    def changed(self):
        if self.isVisible() and not self.closing:
            super().changed()
        elif self.search.text():
            self.present()

    def render(self, entries):
        super().render(entries)
        self.reposition()

    def _set_reveal(self, value):
        self.reveal = value
        self.search.setMaximumWidth(310 + round(140*value))
        header = self.owner._header_layout
        header.setStretch(header.indexOf(self.search), 7 + round(24*value))
        self.fade.setEnabled(value < 1.)
        self.fade.setOpacity(value)
        self.reposition()

    def dismiss(self):
        if self.closing:
            return
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        super().dismiss()
        if self.closing:
            # Leave the rendered results in place for the fade, but a quick
            # reopen must start with a fresh query and no undo history.
            with QSignalBlocker(self.search):
                self.search.setText("")
            self.search.clearFocus()

    def _close_now(self):
        self.hide()

    def reposition(self):
        parent = self.parentWidget()
        anchor = self.search.mapTo(parent, QPoint(0, self.search.height() + 6))
        width = min(parent.width() - 24, max(500, self.search.width()))
        height = min(parent.height() - anchor.y() - 12,
                     132 + self.row_height * min(5, max(1, self.results.count())))
        self.setGeometry(min(anchor.x(), parent.width() - width - 12),
                         anchor.y() - round(10 * (1 - self.reveal)), width, height)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.KeyPress and watched is self.search:
            key = event.key()
            if key == Qt.Key_Escape:
                self.dismiss()
                return True
            if key in (Qt.Key_Down, Qt.Key_Up):
                count = self.results.count()
                if count:
                    step = 1 if key == Qt.Key_Down else -1
                    self.results.setCurrentRow((self.results.currentRow() + step) % count)
                return True
        elif kind == QEvent.MouseButtonPress and isinstance(watched, QWidget):
            if (watched is not self.search and not self.search.isAncestorOf(watched)
                    and watched is not self and not self.isAncestorOf(watched)):
                self.dismiss()
        elif kind in (QEvent.Move, QEvent.Resize) and watched in (self.search, self.parentWidget()):
            self.reposition()
        elif watched is self.search and kind == QEvent.FocusOut and event.reason() != Qt.PopupFocusReason:
            self.dismiss()
        elif (kind == QEvent.WindowDeactivate and watched is self.owner
              or watched is self.search and kind == QEvent.Hide):
            self.hide()
        return False

    def hideEvent(self, event):
        if self.session is not None:
            QApplication.instance().removeEventFilter(self)
            self.closed()
            self.search.setMaximumWidth(310)
            header = self.owner._header_layout
            header.setStretch(header.indexOf(self.search), 7)
            self.search.setText("")  # Discard undo history and update the clear button.
            self.search.clearFocus()
        super().hideEvent(event)

    def accept(self):
        self.dismiss()

    def reject(self):
        self.hide()
