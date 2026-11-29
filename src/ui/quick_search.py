"""Keyboard-first local search with debounced, bounded catalogue requests."""
from PySide6.QtCore import Qt, QEvent, QTimer, QRectF, QSize
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLineEdit, QLabel, QListWidget, QListWidgetItem, QPushButton, QStyledItemDelegate, QStyle
from ..anime.browse import catalogue
from ..core.media_identity import MediaIdentity, media_id, normalized_title
from .tasks import LatestTask
from .details import artwork_placeholder
from .poster import draw_filled_pixmap


class SearchResultDelegate(QStyledItemDelegate):
    def __init__(self,dialog):
        super().__init__(dialog.results);self.dialog=dialog

    def sizeHint(self,option,index):
        return QSize(260,96)

    def paint(self,p,option,index):
        entry=index.data(Qt.UserRole) or {};w=self.dialog.owner
        light=w._applied_theme=="light";selected=bool(option.state & QStyle.State_Selected)
        p.save();p.setRenderHint(p.RenderHint.Antialiasing)
        rect=QRectF(option.rect).adjusted(2,3,-2,-3)
        p.setPen(Qt.NoPen);p.setBrush(QColor(w.cfg.data.accent if selected else "#f2f2f2" if light else "#1b1b1b"))
        p.drawRoundedRect(rect,12,12)
        art=QRectF(rect.left()+10,rect.top()+8,48,72)
        url=entry.get("cover") or entry.get("cover_url") or entry.get("anilist_cover") or ""
        artwork_placeholder(p,art,light)
        if url:
            image=w._images.get(w._cover_cache_path(url),96,144)
            if image.isNull():w._request_library_poster(url)
            else:draw_filled_pixmap(p,art,image,7)
        x=art.right()+14;width=max(0,int(rect.right()-x-12))
        p.setPen(QColor("#ffffff" if selected else "#171717" if light else "#eeeeee"))
        font=p.font();font.setBold(True);p.setFont(font)
        p.drawText(QRectF(x,rect.top()+17,width,25),Qt.AlignVCenter,
                   p.fontMetrics().elidedText(entry.get("title") or "Unknown",Qt.ElideRight,width))
        font.setBold(False);p.setFont(font)
        p.setPen(QColor("#eeeeee" if selected else "#676767" if light else "#aaaaaa"))
        subtitle=" · ".join(str(v) for v in (entry.get("search_source"),entry.get("format"),entry.get("season_year")) if v)
        p.drawText(QRectF(x,rect.top()+46,width,24),Qt.AlignVCenter,p.fontMetrics().elidedText(subtitle,Qt.ElideRight,width))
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


class QuickSearch(QDialog):
    def __init__(self,window):
        super().__init__(window)
        self.owner=window;self.generation=0;self.index=[];self.local=[]
        self.setWindowTitle("Quick search");self.setObjectName("quickSearchDialog")
        self.setWindowModality(Qt.WindowModal)
        layout=QVBoxLayout(self);layout.setContentsMargins(20,20,20,20);layout.setSpacing(12)
        self.search=QLineEdit();self.search.setPlaceholderText("Search titles, or > for commands…")
        self.search.setClearButtonEnabled(True);self.search.installEventFilter(self)
        layout.addWidget(self.search)
        self.results=QListWidget();self.results.setWordWrap(True);layout.addWidget(self.results,1)
        self.results.setItemDelegate(SearchResultDelegate(self));self.results.setUniformItemSizes(True)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        window._images.ready.connect(self.results.viewport().update)
        footer=QHBoxLayout();self.status=QLabel();self.status.setWordWrap(True);footer.addWidget(self.status,1)
        self.retry=QPushButton("Retry");self.retry.clicked.connect(self.request);footer.addWidget(self.retry);self.retry.hide()
        layout.addLayout(footer)
        hint=QLabel("↑ ↓ to select · Enter to open details · Esc to close");layout.addWidget(hint)
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.setInterval(350);self.timer.timeout.connect(self.request)
        self.task=LatestTask(self);self.task.completed.connect(self.receive)
        self.search.textChanged.connect(self.changed)
        self.search.returnPressed.connect(self.activate_current)
        self.results.itemActivated.connect(self.activate)
        self.results.itemClicked.connect(self.activate)
        self.finished.connect(self.closed)

    def present(self):
        w=self.owner
        self.account_generation = w.controller._account_generation
        self.index=search_index(w._library_modern.entries,w.controller.watchlog.history(w.controller.recent.items(),copy_result=False))
        light=w._applied_theme=="light"
        base,panel,ink=("#fafafa","#eeeeee","#141414") if light else ("#101010","#202020","#eeeeee")
        from .polish import controls_qss
        self.setStyleSheet(f"""QDialog#quickSearchDialog {{background:{base};color:{ink};}}
          QDialog#quickSearchDialog QLabel {{color:{ink};}}
          QDialog#quickSearchDialog QLineEdit, QDialog#quickSearchDialog QListWidget {{
            background:{panel};color:{ink};border:0;border-radius:10px;padding:10px;}}
          QDialog#quickSearchDialog QListWidget::item {{padding:0;}}
          QDialog#quickSearchDialog QListWidget::item:selected {{background:transparent;}}"""+
          controls_qss(w._applied_theme,w.cfg.data.accent))
        self.resize(min(720,w.width()-40),max(280,min(600,w.height()-80)))
        self.show();self.raise_();self.activateWindow();self.search.setFocus();self.search.selectAll()
        self.changed()

    def changed(self):
        self.generation+=1;self.timer.stop();self.task.cancel_pending();self.retry.hide()
        query=self.search.text().strip()
        if query.startswith(">"):
            words = query[1:].casefold().split()
            commands = [(f"page:{i}", f"Go to {name}") for i, name in enumerate(self.owner._page_names)]
            commands.extend([("insights", "Open activity explorer and Wrapped"),
                             ("smart", "Find your next story"),
                             ("sidebar", "Show or hide sidebar"),
                             ("tv", "Toggle TV / keyboard mode"),
                             ("dashboard", "Customize dashboard")])
            self.local = [{"title": title, "command": key, "search_source": "Command"}
                          for key, title in commands if all(word in title.casefold() for word in words)]
            self.render(self.local); self.status.setText("Commands · Enter to run"); return
        self.local=local_matches(self.index,query)
        self.render(self.local)
        if len(query)>=2:
            self.status.setText("Local matches ready · Searching AniList…");self.timer.start()
        else:self.status.setText("Type at least two characters to search AniList." if self.local else "Search by title or an alternate title.")

    def request(self):
        query=self.search.text().strip()
        if len(query)<2 or query.startswith(">") or not self.isVisible():return
        self.retry.hide();self.status.setText("Searching AniList…")
        filters={"search":query,"adult":False if self.owner.cfg.data.hide_adult_content else None,"sort":["SEARCH_MATCH"]}
        self.task.submit(self.generation,lambda:catalogue(filters,1))

    def receive(self,generation,result):
        if (generation!=self.generation or not self.isVisible()
                or self.account_generation != self.owner.controller._account_generation):return
        if result.get("error"):
            self.status.setText("AniList unavailable. Local results are still available.");self.retry.show();return
        ids={media_id(e) for e in self.local if media_id(e)}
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
        if not command:
            self.owner._open_anime(entry)
        elif command.startswith("page:"):
            self.owner._navigate(int(command.split(":")[1]))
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

    def closed(self,*_):
        self.generation+=1;self.timer.stop();self.task.cancel_pending()

    def eventFilter(self,watched,event):
        if watched is self.search and event.type()==QEvent.KeyPress and event.key() in (Qt.Key_Down,Qt.Key_Up):
            if self.results.count():
                self.results.setFocus()
                self.results.setCurrentRow(0 if event.key()==Qt.Key_Down else self.results.count()-1)
            return True
        return super().eventFilter(watched,event)
