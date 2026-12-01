"""Zoomable franchise map and account-scoped, user-curated watch orders."""
from PySide6.QtCore import Qt, QRectF, Signal, QTimer
from PySide6.QtGui import QColor, QPen, QPainter, QPainterPath, QFont
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QComboBox, QGraphicsView, QGraphicsScene, QGraphicsRectItem,
                               QListWidget, QListWidgetItem, QAbstractItemView, QStackedWidget, QCheckBox)
from .tasks import LatestTask
from ..anime.franchise import load_franchise, story_order, release_key
from ..core.media_identity import media_id


class FranchiseView(QGraphicsView):
    activated = Signal(int)
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            for item in self.scene().selectedItems():
                if item.data(0):
                    self.activated.emit(int(item.data(0)));return
        super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        while item is not None:
            identity = item.data(0)
            if identity:
                self.activated.emit(int(identity)); return
            item = item.parentItem()
        super().mouseDoubleClickEvent(event)


class FranchiseDialog(QDialog):
    def __init__(self, owner, entry):
        super().__init__(owner); self.owner=owner; self.root=media_id(entry)
        self.setWindowTitle("Franchise navigator");self.setObjectName("themeEditor");self.resize(1000,720)
        self.graph=None;self.limit=24;self.generation=0
        self.account=owner.controller.active_anilist_account.casefold()
        body=QVBoxLayout(self);body.setSpacing(12)
        title=QLabel("Explore the whole story");title.setObjectName("cardHeading");body.addWidget(title)
        self.notice=QLabel();self.notice.setWordWrap(True);body.addWidget(self.notice)
        row=QHBoxLayout();self.mode=QComboBox()
        self.mode.addItems(["Relationship map","Release order","Story order · AniList","My watch order"])
        self.mode.setMinimumWidth(0);row.addWidget(self.mode,1)
        self.retry=QPushButton("Retry");self.retry.clicked.connect(self.load);row.addWidget(self.retry)
        self.more=QPushButton("Load more");self.more.clicked.connect(self.load_more);self.more.hide();row.addWidget(self.more)
        body.addLayout(row)
        self.include_reading = QCheckBox("Include manga, novels and adaptations")
        self.include_reading.setChecked(entry.get("media_type") == "MANGA")
        self.include_reading.toggled.connect(self.load); body.addWidget(self.include_reading)
        row=QHBoxLayout();self.map_tools=[];self.order_tools=[]
        for caption,slot in (("−",lambda:self.view.scale(.8,.8)),("+",lambda:self.view.scale(1.25,1.25)),
                             ("Focus title",self.focus_title),("Overview",self.fit),
                             ("Move up",lambda:self.move(-1)),("Move down",lambda:self.move(1)),("Save my order",self.save_order)):
            button=QPushButton(caption);button.clicked.connect(slot);row.addWidget(button)
            (self.map_tools if len(self.map_tools)<4 else self.order_tools).append(button)
        body.addLayout(row)
        self.scene=QGraphicsScene(self);self.view=FranchiseView(self.scene)
        self.view.setRenderHint(QPainter.Antialiasing);self.view.setDragMode(QGraphicsView.ScrollHandDrag)
        self.view.setMinimumWidth(0);self.view.activated.connect(self.open_title)
        self.list=QListWidget();self.list.setWordWrap(True);self.list.setSpacing(6)
        self.list.itemActivated.connect(lambda item:self.open_title(item.data(Qt.UserRole)))
        self.stack=QStackedWidget();self.stack.addWidget(self.view);self.stack.addWidget(self.list);body.addWidget(self.stack,1)
        hint=QLabel("Double-click a title to open it. Story order follows AniList prequel/sequel links; alternate versions and side stories are labelled. Drag rows in My watch order to curate your own route.")
        hint.setWordWrap(True);hint.setObjectName("subLabel");body.addWidget(hint)
        row=QHBoxLayout();row.addStretch();close=QPushButton("Close");close.clicked.connect(self.accept);row.addWidget(close);body.addLayout(row)
        self.task=LatestTask(self);self.task.completed.connect(self.receive)
        self.mode.currentIndexChanged.connect(self.render)
        self.timer=QTimer(self);self.timer.setInterval(1000);self.timer.timeout.connect(self.check_account);self.timer.start()
        self.load()

    def order_key(self):
        return f"{self.account}:{self.root}"

    def check_account(self):
        account=self.owner.controller.active_anilist_account.casefold()
        if account!=self.account:self.account=account;self.render()

    def load(self):
        if not self.root:self.notice.setText("Open an AniList-matched anime to explore its franchise.");return
        self.generation+=1;self.notice.setText("Following media relationships…");self.retry.setEnabled(False)
        root,hidden,limit=self.root,self.owner.cfg.data.hide_adult_content,self.limit
        reading = self.include_reading.isChecked()
        self.task.submit(self.generation,lambda:load_franchise(root,hidden,limit,include_reading=reading))

    def load_more(self):
        self.limit=min(96,self.limit+24);self.load()

    def receive(self, generation, result):
        if generation!=self.generation:return
        self.retry.setEnabled(True)
        if result.get("error"):self.notice.setText("Could not load the franchise. "+result["error"]);return
        self.graph=result;self.render();QTimer.singleShot(0,self.focus_title)

    def progress(self):
        return {media_id(e):e for rows in self.owner.controller.watchlog.anilist_sections().values() for e in rows}

    def status(self, identity, progress):
        e=progress.get(identity) or {}
        return "Completed" if e.get("status")=="COMPLETED" else (
            f"{e.get('progress') or 0} / {e.get('episodes') or '?'} watched" if e.get("progress") else
            str(e.get("status") or "Not on your list").replace("_"," ").title())

    def render(self,*_):
        if not self.graph:return
        nodes,edges=self.graph["nodes"],self.graph["edges"];progress=self.progress()
        order=story_order(nodes,edges);mode=self.mode.currentIndex()
        for button in self.map_tools:button.setVisible(mode==0)
        for button in self.order_tools:button.setVisible(mode==3)
        if mode==1:order=sorted(nodes,key=lambda k:release_key(nodes[k]))
        if mode==3:
            saved=self.owner.cfg.data.franchise_orders.get(self.order_key(),[])
            order=list(dict.fromkeys([k for k in saved if k in nodes]+order))
        self.notice.setText(f"{len(nodes)} titles · {self.account or 'Default profile'} · "+
                            ("Partial franchise; load more to explore further." if self.graph["truncated"] else "Relationships from AniList."))
        self.more.setVisible(self.graph["truncated"] and self.limit<96)
        self.stack.setCurrentIndex(0 if mode==0 else 1)
        self.list.setDragDropMode(QAbstractItemView.InternalMove if mode==3 else QAbstractItemView.NoDragDrop)
        self.list.clear()
        for index,identity in enumerate(order):
            e=nodes[identity]
            relations=sorted({r.replace("_"," ").title() for a,b,r in edges if b==identity and a==self.root})
            item=QListWidgetItem(f"{index+1:02d}   {e['title']}\n       {e.get('format') or 'Anime'} · {e.get('season_year') or 'Date TBA'} · {self.status(identity,progress)}"+
                                (" · "+", ".join(relations) if relations else ""))
            item.setData(Qt.UserRole,identity);self.list.addItem(item)
        if mode==0:
            self.draw_map(order,progress)
            QTimer.singleShot(0,self.focus_title)

    def draw_map(self, order, progress):
        self.scene.clear();nodes=self.graph["nodes"];edges=self.graph["edges"]
        light=self.owner._applied_theme=="light";ink=QColor("#26212f" if light else "#f2edf8")
        accent=QColor(self.owner.cfg.data.accent)
        # Main-story links advance columns; side branches occupy rows.
        levels={}
        for identity in order:
            predecessors=[b if r=="PREQUEL" else a for a,b,r in edges
                          if (a==identity and r=="PREQUEL") or (b==identity and r=="SEQUEL")]
            levels[identity]=max([levels[p]+1 for p in predecessors if p in levels]+[0])
        rows={};positions={}
        for identity in order:
            level=levels[identity];row=rows.get(level,0);rows[level]=row+1
            positions[identity]=(level*350,row*144)
        seen=set()
        for a,b,relation in edges:
            if a not in positions or b not in positions or tuple(sorted((a,b))) in seen:continue
            seen.add(tuple(sorted((a,b))))
            ax,ay=positions[a];bx,by=positions[b]
            path=QPainterPath();path.moveTo(ax+300,ay+50)
            path.cubicTo(ax+330,ay+50,bx-30,by+50,bx,by+50)
            self.scene.addPath(path,QPen(QColor("#77717f"),1.5))
            label=self.scene.addText(relation.replace("_"," ").title());label.setDefaultTextColor(ink)
            label.setScale(.8);label.setPos((ax+300+bx)/2,(ay+by)/2+30)
        for identity,(x,y) in positions.items():
            e=nodes[identity];complete=(progress.get(identity) or {}).get("status")=="COMPLETED"
            card=QGraphicsRectItem(0,0,300,104);card.setPos(x,y);card.setData(0,identity)
            card.setBrush(QColor("#e6eee9" if light and complete else "#20382c" if complete else "#f2eff7" if light else "#25212e"))
            card.setPen(QPen(accent if identity==self.root else QColor("#77717f"),2 if identity==self.root else 1))
            if identity==self.root:self._root_item=card
            card.setFlag(QGraphicsRectItem.ItemIsSelectable);card.setToolTip(e["title"]+"\n"+self.status(identity,progress));self.scene.addItem(card)
            title=self.scene.addText(e["title"]);title.setParentItem(card);title.setTextWidth(278);title.setPos(10,5);title.setDefaultTextColor(ink)
            font=QFont();font.setPixelSize(13);font.setBold(True);title.setFont(font)
            # Cap title height; long names remain available in the tooltip.
            title.setPlainText(self.owner.fontMetrics().elidedText(e["title"],Qt.ElideRight,275))
            detail=self.scene.addText(f"{e.get('format') or 'Anime'} · {e.get('season_year') or 'Date TBA'}\n{self.status(identity,progress)}")
            detail.setParentItem(card);detail.setPos(10,43);detail.setDefaultTextColor(ink)
        self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-25,-25,25,25))

    def fit(self):
        if self.graph:self.view.fitInView(self.scene.sceneRect(),Qt.KeepAspectRatio)

    def focus_title(self):
        if self.graph and getattr(self,"_root_item",None) is not None:
            self.view.resetTransform()
            self.view.scale(.95,.95)
            self.view.centerOn(self._root_item)

    def move(self, delta):
        if self.mode.currentIndex()!=3:self.notice.setText("Choose My watch order to rearrange titles.");return
        row=self.list.currentRow();target=row+delta
        if row>=0 and 0<=target<self.list.count():
            item=self.list.takeItem(row);self.list.insertItem(target,item);self.list.setCurrentRow(target)

    def save_order(self):
        self.check_account()
        if self.mode.currentIndex()!=3:self.notice.setText("Choose My watch order to save your curated route.");return
        orders=dict(self.owner.cfg.data.franchise_orders)
        orders[self.order_key()]=[self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        self.owner.cfg.set(franchise_orders=orders);self.notice.setText("Watch order saved for this account and title.")
        from ..core.private_store import PrivateStore
        # Keep only the chosen route's public display metadata alongside its user-owned order.
        entries = [{key: self.graph["nodes"][identity].get(key) for key in
                    ("anilist_id", "media_type", "title", "cover", "episodes", "chapters", "duration", "is_adult")}
                   for identity in orders[self.order_key()] if identity in self.graph["nodes"]]
        PrivateStore(self.owner.controller.reading_tracker.path, self.account).put(
            "franchise_routes", str(self.root), {"entries": entries})

    def open_title(self, identity):
        entry=self.graph["nodes"].get(identity)
        if entry:self.accept();self.owner._open_anime(entry)
