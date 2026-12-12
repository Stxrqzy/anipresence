"""Keyboard-first local search with debounced, bounded catalogue requests."""
from PySide6.QtCore import Qt, QEvent, QTimer, QRectF, QSize
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLineEdit, QLabel, QListWidget, QListWidgetItem, QPushButton, QStyledItemDelegate, QStyle
from ..anime.browse import catalogue
from ..core.media_identity import MediaIdentity, media_id, normalized_title
from .tasks import LatestTask
from .anime_list import OwnedList
from .details import artwork_placeholder
from .poster import draw_filled_pixmap
from ..core.palette import parse_query
from .dialogs import ReferenceDialog
from .sidebar import colors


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
            if image.isNull():w._request_library_poster(url)
            else:draw_filled_pixmap(p,art,image,7)
        badge = selected and rect.width() > 450
        x=art.right()+14;width=max(0,int(rect.right()-x-(72 if badge else 12)))
        p.setPen(c["text"])
        font=p.font();font.setBold(True);p.setFont(font)
        p.drawText(QRectF(x,rect.top()+17,width,25),Qt.AlignVCenter,
                   p.fontMetrics().elidedText(entry.get("title") or "Unknown",Qt.ElideRight,width))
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
    resolver=MediaIdentity([*library,*history])
    rows={}
    for entry in library:
        key=resolver.key(entry)
        rows[key]=dict(entry,search_source="Library")
    seen=set()
    for entry in history:
        key=resolver.key(entry)
        if key in seen:continue
        seen.add(key)
        base=rows.get(key,{})
        rows[key]={**base,**entry,"search_source":"Library · History" if base else "History"}
        rows[key]["aliases"]=list(dict.fromkeys([*(base.get("aliases") or []),*(entry.get("aliases") or [])]))
    return [(normalized_title(" ".join([e.get("title") or "",e.get("title_english") or "",*(e.get("aliases") or [])])),e)
            for e in rows.values()]


def local_matches(index,query,limit=20):
    query=normalized_title(query)
    words=query.split()
    matched=[e for text,e in index if all(word in text for word in words)]
    if query:matched.sort(key=lambda e:(not normalized_title(e.get("title")).startswith(query),normalized_title(e.get("title"))))
    return matched[:limit]


class QuickSearch(ReferenceDialog):
    def __init__(self,window):
        super().__init__(window, "Command Palette")
        self.owner=window;self.generation=0;self.index=[];self.local=[]
        self.workspace_index=[]; self.recent_commands=[]
        self.setWindowTitle("Command Palette");self.setObjectName("quickSearchDialog")
        self.setWindowModality(Qt.WindowModal)
        layout=self.body
        self.notice.hide()
        self.search=QLineEdit();self.search.setPlaceholderText("Search anime, commands, settings, or collections…")
        self.search.setClearButtonEnabled(True);self.search.installEventFilter(self)
        layout.addWidget(self.search)
        scopes = QHBoxLayout(); self.scope_buttons = {}
        for scope in ("anime", "queue", "settings", "collections"):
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
        self.finished.connect(self.closed)
        window.bridge.recent.connect(self.account_changed)

    def account_changed(self, *_):
        if self.isVisible() and getattr(self, "account_generation", None) != self.owner.controller._account_generation:
            self.index=[]; self.workspace_index=[]; self.results.clear(); self.reject()

    def present(self):
        w=self.owner
        self.account_generation = w.controller._account_generation
        self.workspace_index=[]; self.recent_commands=[]
        self.index=search_index(w._library_modern.entries,w.controller.watchlog.history(w.controller.recent.items(),copy_result=False))
        account, path = w.controller.active_anilist_account, w.controller.private_path
        anime, hide_adult = [dict(e) for e in w._library_modern.entries], w.cfg.data.hide_adult_content
        def work():
            from ..core.private_store import PrivateStore
            from ..core.palette import workspace_entries, recent_commands
            store = PrivateStore(path, account)
            return {"entries": workspace_entries(store, anime, hide_adult), "recent": recent_commands(store)}
        self.workspace_task.submit(self.account_generation, work)
        self.resize(min(820,w.width()-40),max(340,min(700,w.height()-60)))
        self.show();self.raise_();self.activateWindow();self.search.setFocus();self.search.selectAll()
        self.changed()

    def workspace_loaded(self, generation, result):
        if generation != self.owner.controller._account_generation or not self.isVisible():
            return
        self.workspace_index = [(normalized_title(e.get("title") or ""), e) for e in result.get("entries", [])]
        self.recent_commands = result.get("recent", [])
        self.changed()

    def changed(self):
        self.generation+=1;self.timer.stop();self.task.cancel_pending();self.retry.hide()
        query=self.search.text().strip()
        for scope, button in self.scope_buttons.items():
            button.setChecked(parse_query(query)[0] == scope)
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
            commands.extend([("mini", "Open floating mini companion"), ("bookmarks", "Open Scene Bookmarks"),
                             ("incognito", "Toggle Incognito privacy"), ("privacy", "Configure Incognito protections"),
                             ("marketplace", "Open Extensions Marketplace"),
                             ("bookmark_current", "Bookmark current scene"), ("rewind", "Open cinematic Rewind"),
                              ("backup", "Backup and restore private data")])
            from .anime_hub import AnimeHub
            commands.extend(("hub:"+page, "Open Anime "+page) for page in AnimeHub.PAGES)
            commands.sort(key=lambda pair: self.recent_commands.index(pair[0]) if pair[0] in self.recent_commands else 100)
            self.local = [{"title": title, "command": key, "search_source": "Command"}
                          for key, title in commands if all(word in title.casefold() for word in words)]
            self.render(self.local); self.status.setText("Commands · Enter to run"); return
        scope, term = parse_query(query)
        index = [(text, e) for text, e in [*self.index, *self.workspace_index]
                 if not scope or e.get("search_scope", "anime") == scope]
        self.local=local_matches(index,term,40)
        self.render(self.local)
        if not scope and len(query)>=2:
            self.status.setText("Local matches ready · Searching AniList…");self.timer.start()
        else:self.status.setText("Type at least two characters to search AniList." if self.local else "Search by title or an alternate title.")

    def set_scope(self, scope):
        current, term = parse_query(self.search.text())
        self.search.setText(term if current == scope else "@"+scope+" "+term)
        self.search.setFocus()

    def request(self):
        query=self.search.text().strip()
        if len(query)<2 or query.startswith(">") or parse_query(query)[0] or not self.isVisible():return
        self.retry.hide();self.status.setText("Searching AniList…")
        filters={"search":query,"adult":False if self.owner.cfg.data.hide_adult_content else None,"sort":["SEARCH_MATCH"]}
        self.task.submit(self.generation,lambda:catalogue(filters,1))

    def receive(self,generation,result):
        if (generation!=self.generation or not self.isVisible()
                or self.account_generation != self.owner.controller._account_generation):return
        if result.get("error"):
            self.status.setText("AniList unavailable. Local results are still available.");self.retry.show();return
        ids={media_id(e) for e in self.local if media_id(e) and e.get("media_type", "ANIME") == "ANIME"}
        names={normalized_title(e.get("title")) for e in self.local}
        remote=[dict(e,search_source="AniList") for e in result.get("entries",[])
                if media_id(e) not in ids and normalized_title(e.get("title")) not in names][:15]
        self.render([*self.local,*remote])
        self.status.setText(f"{len(self.local)} local · {len(remote)} catalogue results" if self.local or remote else "No matches. Try another title.")

    def render(self,entries):
        current=self.results.currentItem()
        selected=media_id(current.data(Qt.UserRole)) if current else None
        self.results.clear()
        for entry in entries:
            item=QListWidgetItem(f"{entry.get('title') or 'Unknown'}\n{entry['search_source']}")
            item.setData(Qt.UserRole,entry);self.results.addItem(item)
            item.setToolTip(entry.get("title") or "")
        if entries:self.results.setCurrentRow(next((i for i,e in enumerate(entries) if selected and media_id(e)==selected),0))

    def activate_current(self):
        if self.results.currentItem():self.activate(self.results.currentItem())

    def activate(self,item):
        entry=item.data(Qt.UserRole)
        if not entry:return
        if self.account_generation != self.owner.controller._account_generation:
            self.reject();return
        self.accept()
        command = entry.get("command")
        if command == "marketplace":
            self.owner._open_marketplace(); return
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
        elif kind == "bookmarks":
            self.owner._open_bookmarks(identity=entry["workspace_id"])
        elif kind == "journals":
            from .journal import JournalDialog
            dialog = JournalDialog(self.owner, dict(entry, episode=entry.get("unit", "")))
            dialog.exec(); dialog.deleteLater()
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
        elif command == "bookmarks":
            self.owner._open_bookmarks()
        elif command == "bookmark_current":
            self.owner._bookmark_current()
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
        self.generation+=1;self.timer.stop();self.task.cancel_pending()
        self.workspace_task.cancel_pending()

    def eventFilter(self,watched,event):
        if watched is self.search and event.type()==QEvent.KeyPress and event.key() in (Qt.Key_Down,Qt.Key_Up):
            if self.results.count():
                self.results.setFocus()
                self.results.setCurrentRow(0 if event.key()==Qt.Key_Down else self.results.count()-1)
            return True
        return super().eventFilter(watched,event)
