"""Responsive, asynchronously paginated anime discovery."""
from datetime import date, datetime, timedelta
from PySide6.QtCore import Qt, Signal, QTimer, QSignalBlocker, QPoint
from PySide6.QtWidgets import QSizePolicy
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLineEdit, QComboBox, QPushButton, QLabel, QListWidgetItem, QScrollArea, QFrame
from .library import PosterGrid
from ..anime.browse import catalogue, airing_schedule
from ..anime.recommendation_engine import RecommendationEngine, MODELS
import time
from .tasks import LatestTask
from ..core.media_identity import media_id
from .discover import DiscoverSpotlight, TasteDialog, taste_preferences, save_taste


class AdvancedFilters(QFrame):
    def __init__(self, panel):
        super().__init__(panel, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.panel = panel
        self.setAccessibleName("Advanced filters and discovery")

    def present(self):
        button = self.panel.filters_button
        screen = button.screen().availableGeometry().adjusted(8, 8, -8, -8)
        self.adjustSize()
        pos = button.mapToGlobal(QPoint(button.width(), button.height()+6))
        self.move(max(screen.left(), min(pos.x()-self.width(), screen.right()-self.width())),
                  max(screen.top(), min(pos.y(), screen.bottom()-self.height())))
        self.show()

    def showEvent(self, event):
        from .frost import capture
        self.light = self.panel.window()._applied_theme == "light"
        self.frost = capture(self)
        super().showEvent(event)

    def paintEvent(self, event):
        from .frost import draw
        draw(self, self.frost, self.light)


class BrowsePanel(QWidget):
    result_ready = Signal(int, int, object)

    def __init__(self):
        super().__init__()
        self.generation = 0
        self.page = 0
        self.loading = False
        self.entries = []
        self.has_next = False
        self.started = False
        self.discovery_mode="trending"
        self.engine = RecommendationEngine()
        self.force = False
        self.regenerated = {}
        self._library_key=None
        self.groups = {}
        root=QVBoxLayout(self);root.setContentsMargins(0,0,0,0);root.setSpacing(12)
        self.root = root
        self.header=QWidget()
        layout = QVBoxLayout(self.header);self.header_layout=layout
        layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(12)
        self.header_scroll=QScrollArea();self.header_scroll.setWidgetResizable(True)
        self.header_scroll.setFrameShape(QFrame.NoFrame);self.header_scroll.setWidget(self.header)
        self.header_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(self.header_scroll)
        self.heading = QLabel("Browse anime")
        self.heading.setObjectName("cinemaHeading")
        title = QHBoxLayout()
        title.setSpacing(18)
        title.addWidget(self.heading)
        self.message = QLabel("Discover anime from AniList")
        self.message.setObjectName("subLabel")
        self.message.setWordWrap(True)
        title.addWidget(self.message, 1)
        self.reset_button = QPushButton("Reset")
        self.reset_button.clicked.connect(self.reset)
        self.reset_button.hide()
        title.addWidget(self.reset_button)
        layout.addLayout(title)
        self.filter_box = AdvancedFilters(self)
        advanced = QVBoxLayout(self.filter_box)
        advanced.setContentsMargins(16, 16, 16, 16)
        advanced.setSpacing(12)
        label = QLabel("Discover")
        label.setObjectName("cardHeading")
        advanced.addWidget(label)
        self.discovery=QWidget();self.discovery_row=QGridLayout(self.discovery);self.discovery_row.setContentsMargins(0,0,0,0)
        self.discovery_buttons={}
        for key,caption in (("seasonal","This season"),("personal","For you"),("schedule","Schedule"),
                            ("trending","Trending"),("airing","Airing now"),("upcoming","Upcoming")):
            button=QPushButton(caption);button.setCheckable(True);button.setObjectName("cinemaNav")
            button.clicked.connect(lambda checked=False,mode=key:self.select_discovery(mode))
            button.clicked.connect(self.filter_box.close)
            i = len(self.discovery_buttons)
            self.discovery_buttons[key]=button;self.discovery_row.addWidget(button,i//3,i%3)
        advanced.addWidget(self.discovery)
        self.season_tools=QWidget();season_row=QGridLayout(self.season_tools);season_row.setContentsMargins(0,0,0,0)
        self.season_row = season_row
        self.season_select=QComboBox();self.season_select.addItems(["Winter","Spring","Summer","Fall"])
        self.season_select.setCurrentIndex((date.today().month-1)//3)
        self.year_select=QComboBox();self.year_select.addItems([str(y) for y in range(date.today().year+1,1989,-1)])
        self.year_select.setCurrentText(str(date.today().year))
        self.collection=QComboBox();self.collection.addItems(["Genre collections","Action","Adventure","Comedy","Drama","Fantasy","Mystery","Romance","Sci-Fi","Slice of Life","Sports"])
        taste=QPushButton("Your taste");taste.clicked.connect(self.filter_box.close);taste.clicked.connect(self.edit_taste)
        self.season_controls=(self.season_select,self.year_select,self.collection,taste)
        for i,widget in enumerate(self.season_controls):season_row.addWidget(widget,i//2,i%2)
        advanced.addWidget(self.season_tools)
        self.filter_bar = QWidget()
        self.filters_layout = QGridLayout(self.filter_bar)
        self.filters_layout.setContentsMargins(0, 0, 0, 0)
        self.filters_layout.setSpacing(10)
        layout.addWidget(self.filter_bar)
        self.personal = QWidget()
        bar = QHBoxLayout(self.personal)
        bar.setContentsMargins(0, 0, 0, 0)
        self.section = QComboBox()
        self.section.setAccessibleName("Personalized section")
        self.section.activated.connect(self.change_section)
        bar.addWidget(self.section, 1)
        self.regenerate = QPushButton("Regenerate recommendations")
        self.regenerate.clicked.connect(self.regenerate_now)
        bar.addWidget(self.regenerate)
        layout.addWidget(self.personal)
        self.personal.hide()
        self.season_select.currentIndexChanged.connect(lambda _:self.select_discovery("seasonal"))
        self.year_select.currentIndexChanged.connect(lambda _:self.select_discovery("seasonal"))
        self.collection.activated.connect(lambda i:self.open_collection(genre=self.collection.itemText(i)) if i else None)
        self.spotlight=DiscoverSpotlight(self);layout.addWidget(self.spotlight)
        self.search = QLineEdit(); self.search.setPlaceholderText("Search anime…"); self.search.setClearButtonEnabled(True)
        self.search.setObjectName("catalogueSearch")
        self.search.setAccessibleName("Search anime")
        self.search.setMinimumWidth(145)
        self.sort = QComboBox()
        self.sort.setObjectName("catalogueOrder")
        self.sort.setAccessibleName("Sort anime")
        for title, value in (("Trending", "TRENDING_DESC"), ("Popular", "POPULARITY_DESC"), ("Highest rated", "SCORE_DESC"),
                             ("Newest", "START_DATE_DESC"), ("Title A–Z", "TITLE_ENGLISH")):
            self.sort.addItem(title, value)
        self.filters_button = QPushButton("Advanced")
        self.filters_button.clicked.connect(self.filter_box.present)
        self.filters_button.setAccessibleName("Advanced filters and discovery")
        self.filters_button.setToolTip("Find a story, personalized recommendations, seasonal picks and schedule")
        self.smart_search_button = QPushButton("Find a story")
        self.smart_search_button.clicked.connect(self.filter_box.close)
        self.smart_search_button.clicked.connect(lambda: self.window()._open_smart_search())
        self.controls = {}
        options: dict = {
            "genre": ("Genres", ["Action", "Adventure", "Comedy", "Drama", "Ecchi", "Fantasy", "Horror", "Mahou Shoujo", "Mecha", "Music", "Mystery", "Psychological", "Romance", "Sci-Fi", "Slice of Life", "Sports", "Supernatural", "Thriller"]),
            "tag": ("Tags", ["Isekai", "Shounen", "Seinen", "School", "Super Power", "Time Manipulation", "Vampire", "Space", "Found Family"]),
            "year": ("Year", [str(y) for y in range(date.today().year+2, 1949, -1)]),
            "season": ("Season", ["WINTER", "SPRING", "SUMMER", "FALL"]),
            "format": ("Format", ["TV", "TV_SHORT", "MOVIE", "SPECIAL", "OVA", "ONA", "MUSIC"]),
            "status": ("Status", ["RELEASING", "FINISHED", "NOT_YET_RELEASED", "CANCELLED", "HIATUS"]),
            "country": ("Origin", [("Japan", "JP"), ("China", "CN"), ("South Korea", "KR"), ("Taiwan", "TW")]),
            "score": ("Minimum score", [("7+", 69), ("8+", 79), ("9+", 89)]),
        }
        for key, (caption, values) in options.items():
            control = QComboBox(); control.addItem(caption, None)
            for value in values:
                title, data = value if isinstance(value, tuple) else (value.replace("_", " ").title() if key in ("season", "status") else value, value)
                control.addItem(title, data)
            control.setToolTip(caption); control.setAccessibleName(caption)
            control.currentIndexChanged.connect(self.schedule)
            self.controls[key] = control
        self.controls["tag"].setEditable(True)
        tag_editor = self.controls["tag"].lineEdit()
        if tag_editor:
            tag_editor.setPlaceholderText("Tags")
            tag_editor.textEdited.connect(self.schedule)
        self.studios = QComboBox()
        self.studios.setEditable(True)
        self.studios.setInsertPolicy(QComboBox.NoInsert)
        self.studios.addItems(["", "Bones", "CloverWorks", "Kyoto Animation", "Madhouse",
                               "MAPPA", "Production I.G", "Studio Ghibli", "Toei Animation", "Wit Studio"])
        self.studios.setAccessibleName("Studio")
        self.studios.setToolTip("Select a studio or type a name")
        self.studio = self.studios.lineEdit()
        self.studio.setPlaceholderText("Studio")
        self.studios.currentTextChanged.connect(self.schedule)
        self.controls["country"].setToolTip("Country of origin. AniList does not catalogue dubbed audio availability.")
        tools = QHBoxLayout()
        tools.addWidget(self.controls["score"])
        tools.addWidget(self.smart_search_button)
        advanced.addLayout(tools)
        done = QPushButton("Done")
        done.clicked.connect(self.filter_box.close)
        advanced.addWidget(done)
        self.fields = [self.controls["genre"], self.controls["tag"], self.studios,
                       *(self.controls[key] for key in ("year", "season", "format", "status", "country"))]
        self.fields_widths = [108, 94, 112, 87, 106, 101, 100, 98]
        for control in [self.sort, *self.fields]:
            control.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            control.setMaxVisibleItems(9)
            control.view().setMinimumWidth(186)
        self.grid = PosterGrid(catalogue=True); root.addWidget(self.grid, 1)
        self.grid.itemClicked.connect(lambda item: self.window()._open_anime(item.data(Qt.ItemDataRole.UserRole)))
        self.grid.itemActivated.connect(lambda item: self.window()._open_anime(item.data(Qt.ItemDataRole.UserRole)))
        self.grid.status_requested.connect(lambda entry, pos: self.window()._library_modern.show_status_menu(entry, pos))
        self.grid.currentItemChanged.connect(lambda item,_:self.spotlight.show_entry(item.data(Qt.ItemDataRole.UserRole)) if item else None)
        self.retry = QPushButton("Retry"); self.retry.hide(); self.retry.clicked.connect(self.load_more); root.addWidget(self.retry)
        self.grid.verticalScrollBar().valueChanged.connect(self.near_bottom)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(400); self.timer.timeout.connect(self.reload)
        self.search.textChanged.connect(self.schedule); self.sort.currentIndexChanged.connect(self.schedule)
        self.result_ready.connect(self.receive)
        self.task=LatestTask(self)
        self.task.completed.connect(lambda token,result:self.result_ready.emit(*token,result))

    def configure_layout(self):
        self.spotlight.setVisible(bool(self.entries) and self.discovery_mode == "personal")
        for key,button in self.discovery_buttons.items():button.setChecked(key==self.discovery_mode)
        self.search.setMinimumHeight(0)
        self.search.setMaximumWidth(16777215)
        self.grid.reflow()
        self.reflow_filters()

    def apply_theme(self):
        from .sidebar import colors
        from .modern import navigation_icon
        c = colors(self.window())
        accent = c["accent"]
        text = "#171323" if accent.green() > 160 else "white"
        if not hasattr(self, "search_icon"):
            self.search_icon = self.search.addAction(navigation_icon(1, c["muted"].name()), QLineEdit.LeadingPosition)
        self.search_icon.setIcon(navigation_icon(1, c["muted"].name()))
        self.filters_button.setIcon(navigation_icon(16, c["text"].name()))
        self.filter_bar.setStyleSheet(f"""
            QLineEdit#catalogueSearch, QComboBox, QPushButton {{
                background: {c['surface'].name()}; color: {c['text'].name()};
                border: 1px solid {c['edge'].name()}; border-radius: 19px;
                min-height: 22px; padding: 8px 12px; font-weight: 600; font-size: 14px; }}
            QLineEdit#catalogueSearch {{ font-weight: 400; font-size: 15px; }}
            QComboBox {{padding: 8px 3px 8px 12px; combobox-popup: 0;}}
            QComboBox::drop-down {{ width: 25px; border: none; }}
            QComboBox QLineEdit {{ background:transparent; padding:0; border:none; color:{c['text'].name()}; }}
            QComboBox#catalogueOrder {{ background: {accent.name()}; color: {text}; border-color:{accent.lighter(120).name()}; }}
            QComboBox:hover, QComboBox:focus, QLineEdit#catalogueSearch:focus, QPushButton:hover,
            QPushButton:focus {{ border-color:{accent.name()}; }}
        """)

    def filters(self):
        values = {key: control.currentData() for key, control in self.controls.items() if isinstance(control, QComboBox)}
        tag = self.controls["tag"]
        values["tag"] = tag.currentText().strip() if tag.currentText() != "Tags" else None
        if values["year"]: values["year"] = int(values["year"])
        values.update(search=self.search.text().strip(), sort=[self.sort.currentData()], studio=self.studio.text().strip(),
                      adult=False if self.window().cfg.data.hide_adult_content else None)
        return values

    def ensure_loaded(self):
        if not self.started:
            self.reload()

    def select_discovery(self,mode):
        controls=[self.search,self.sort,self.studios,*self.controls.values()]
        blockers=[QSignalBlocker(control) for control in controls]
        self.search.clear();self.studios.setCurrentIndex(0);self.studio.clear();self.sort.setCurrentIndex(0)
        for control in self.controls.values():
            if isinstance(control,QComboBox):control.setCurrentIndex(0)
        self.controls["tag"].setEditText("Tags")
        if mode in ("airing","upcoming"):
            control=self.controls["status"]
            control.setCurrentIndex(control.findData("RELEASING" if mode=="airing" else "NOT_YET_RELEASED"))
            if mode=="upcoming":self.sort.setCurrentIndex(self.sort.findData("POPULARITY_DESC"))
        if mode=="seasonal":
            for key,value in (("season",self.season_select.currentText().upper()),("year",self.year_select.currentText())):
                control=self.controls[key];control.setCurrentIndex(control.findData(value))
        del blockers
        self.discovery_mode=mode
        self.reset_button.setVisible(mode != "trending")
        self._library_key=self.library_key()
        for key,button in self.discovery_buttons.items():button.setChecked(key==mode)
        self.reload()

    def open_collection(self,genre="",studio=""):
        self.select_discovery("trending")
        if genre:self.controls["genre"].setCurrentIndex(self.controls["genre"].findData(genre))
        if studio:self.studio.setText(studio);self.schedule()
        self.message.setText(("Studio · "+studio) if studio else ("Collection · "+genre))

    def edit_taste(self):
        genres=[self.controls["genre"].itemText(i) for i in range(1,self.controls["genre"].count())]
        dialog=TasteDialog(self.window(),genres)
        if dialog.exec() and dialog.account_generation == self.window().controller._account_generation:
            save_taste(self.window(),dialog.preferences(taste_preferences(self.window())))
            self.select_discovery("personal")
        dialog.deleteLater()

    def feedback(self,entry,vote):
        if not entry or self.discovery_mode != "personal":
            return
        preferences=dict(taste_preferences(self.window()))
        feedback=dict(preferences.get("feedback") or {})
        feedback[str(media_id(entry))]={"vote":vote, **{k:entry.get(k) or [] for k in ("genres","studios","tags")}}
        preferences["feedback"]=feedback;save_taste(self.window(),preferences)
        self.reload()

    def library_key(self):
        return (self.window().controller._account_generation, tuple((media_id(e),e.get("status"),e.get("progress"),e.get("score")) for e in self.window()._library_modern.entries))

    def invalidate_personal(self, refresh=True):
        if self.discovery_mode == "personal":
            self._library_key = None
            self.library_changed(refresh=refresh)

    def regenerate_now(self):
        account = self.window().controller.active_anilist_account.casefold()
        now = time.monotonic()
        if self.loading or now-self.regenerated.get(account, -1000) < 60:
            self.message.setText("Please wait a minute between regenerations.")
            return
        self.regenerated[account] = now
        self.force = True
        self.reload()

    def change_section(self):
        rows = self.groups.get(self.section.currentText(), [])
        self.grid.clear()
        self.entries = []
        self.receive(self.generation, 1, {"entries":rows, "note":self.provider_note})

    def library_changed(self, refresh=True):
        key=self.library_key()
        if self.discovery_mode=="personal" and key!=self._library_key:
            self._library_key=key;self.generation+=1;self.started=False
            self.entries=[];self.grid.clear();self.has_next=False;self.retry.hide()
            self.groups = {}
            self.section.clear()
            self.spotlight.entry = {}
            self.spotlight.hide()
            if refresh and self.isVisible():self.reload()

    def schedule(self, *_):
        # Invalidate old responses immediately, including during the debounce.
        self.generation += 1
        self.discovery_mode="search"
        self.reset_button.show()
        self.spotlight.hide()
        self.personal.hide()
        for button in self.discovery_buttons.values():button.setChecked(False)
        self.loading = True
        self.retry.hide()
        self.timer.start()

    def reset(self):
        self.select_discovery("trending")

    def reload(self):
        self.personal.setVisible(self.discovery_mode == "personal")
        self.section.clear()
        self.groups = {}
        self.timer.stop()
        self.generation += 1; self.page = 0; self.entries = []; self.grid.clear(); self.has_next = False
        self.started = True
        self.spotlight.hide()
        self.request(1)
        QTimer.singleShot(0, self, self.fit_header)

    def request(self, page):
        self.loading = True; self.retry.hide(); self.message.setText("Loading more anime…" if page>1 else "Searching AniList…")
        self.grid.loading=True;self.grid.viewport().update()
        generation = self.generation; filters = self.filters()
        if self.discovery_mode=="personal":
            library=[dict(e) for e in self.window()._library_modern.entries]
            hide_adult=self.window().cfg.data.hide_adult_content
            preferences=dict(taste_preferences(self.window()))
            owner = self.window()
            controller = owner.controller
            config = owner.cfg.data
            account = controller.active_anilist_account.casefold()
            settings = config.recommendation_settings.get(account, {})
            session = controller._account_generation, controller.privacy.epoch
            key = config.gemini_keys.get(account, "") if settings.get("enabled") else ""
            def allowed():
                return (session == (controller._account_generation, controller.privacy.epoch)
                        and not controller.privacy.active() and not config.privacy_mode
                        and (not key or config.gemini_keys.get(account) == key
                             and config.recommendation_settings.get(account, {}).get("enabled")))
            if not allowed():
                key = ""
            self.personal_session = session
            pending = (getattr(owner, "_last_library_payload", None) or {}).get("message") or ""
            if not library and controller.active_anilist_account and pending.startswith("Loading"):
                self.loading = False
                self.grid.loading = False
                self.message.setText("Waiting for this account’s library…")
                self.retry.show()
                return
            force, self.force = self.force, False
            engine = self.engine
            self.task.submit((generation,page),lambda:engine.generate(library=library, prefs=preferences,
                hide=hide_adult, account=account, key=key, model=settings.get("model",MODELS[0]),
                force=force, allowed=allowed, enrich=True))
        elif self.discovery_mode=="schedule":
            today=date.today();monday=today-timedelta(days=today.weekday())
            start=datetime.combine(monday,datetime.min.time()).timestamp()
            end=datetime.combine(monday+timedelta(days=7),datetime.min.time()).timestamp()
            hide_adult=self.window().cfg.data.hide_adult_content
            self.task.submit((generation,page),lambda:airing_schedule(start,end,page,hide_adult))
        else:self.task.submit((generation,page),lambda:catalogue(filters,page))

    def receive(self, generation, page, result):
        if generation != self.generation: return
        if self.discovery_mode == "personal":
            ctl = self.window().controller
            if self.personal_session != (ctl._account_generation, ctl.privacy.epoch):
                self.invalidate_personal()
                return
        if "sections" in result:
            self.groups = result["sections"]
            self.section.addItems(list(self.groups))
            self.provider_note = result["note"]
            if result.get("entries"):
                self.window().ai_settings.generated(result)
        self.loading = False
        self.grid.loading=False;self.grid.viewport().update()
        if result.get("error"):
            self.message.setText("Could not load anime: " + result["error"])
            self.retry.show()
            self.fit_header()
            return
        self.page = page; self.has_next = bool(result.get("hasNextPage"))
        known = {media_id(e) for e in self.entries}
        for entry in result["entries"]:
            if media_id(entry) not in known:
                self.entries.append(entry); known.add(media_id(entry))
                item = QListWidgetItem(); item.setData(Qt.ItemDataRole.UserRole, entry); self.grid.addItem(item)
        self.sync_library()
        total = result.get("total")
        count = f"{total:,}{'+' if total >= 5000 else ''} catalogued" if total else f"{len(self.entries):,} shown"
        mode = self.discovery_buttons.get(self.discovery_mode)
        if mode and self.discovery_mode != "trending":
            count = f"{mode.text()} · {count}"
        self.message.setText(count if self.entries else "No matching anime. Try different filters.")
        if result.get("note"):self.message.setText(result["note"])
        if self.entries:
            self.spotlight.show_entry(self.entries[0])
        self.retry.hide()
        self.window()._scrolling.install()
        QTimer.singleShot(0,self,self.fit_header)

    def sync_library(self):
        sections = self.window().controller.watchlog.anilist_sections()
        saved = {media_id(e): dict(e, library_section=section) for section, rows in sections.items() for e in rows}
        # Also use confirmed UI payloads, which may arrive before persisted refreshes.
        for e in self.window()._library_modern.entries: saved[media_id(e)] = e
        for i, entry in enumerate(self.entries):
            membership = saved.get(media_id(entry), {})
            row = dict(entry, status=membership.get("status", ""), library_section=membership.get("library_section", ""),
                       progress=membership.get("progress", 0))
            self.grid.item(i).setData(Qt.ItemDataRole.UserRole, row)
            self.grid.item(i).setToolTip(row["title"]+("\n"+row["suggestion_reason"] if row.get("suggestion_reason") else ""))
        self.grid.viewport().update()

    def load_more(self):
        if not self.loading: self.request(self.page+1)

    def near_bottom(self, value):
        if self.has_next and not self.loading and self.retry.isHidden() and value > 0 and value >= self.grid.verticalScrollBar().maximum()-180:
            self.load_more()

    def resizeEvent(self, event):
        self.reflow_filters()
        super().resizeEvent(event)

    def reflow_filters(self):
        width = self.width()
        columns = 11 if width >= 1340 else 8 if width >= 950 else 4 if width >= 500 else 3
        if columns == getattr(self, "_columns", 0):
            return
        self._columns = columns
        layout = self.filters_layout
        while layout.count():
            layout.takeAt(0)
        for i in range(11):
            layout.setColumnStretch(i, 0)
            layout.setColumnMinimumWidth(i, 0)
        self.sort.setMinimumWidth(121)
        self.filters_button.setMinimumWidth(118)
        layout.addWidget(self.search, 0, 0, 1, 1 if columns == 11 else columns-2)
        layout.addWidget(self.sort, 0, 1 if columns == 11 else columns-2)
        layout.addWidget(self.filters_button, 0, columns-1)
        for i, (field, minimum) in enumerate(zip(self.fields, self.fields_widths)):
            field.setMinimumWidth(minimum)
            if columns == 11:
                layout.addWidget(field, 0, i+2)
            else:
                layout.addWidget(field, 1+i//columns, i%columns)
        if columns == 11:
            for i, size in enumerate([145, 130, *self.fields_widths, 126]):
                layout.setColumnMinimumWidth(i, size)
            layout.setColumnStretch(0, 1)
        else:
            for i in range(columns):
                layout.setColumnStretch(i, 1)
        QTimer.singleShot(0,self,self.fit_header)

    def fit_header(self):
        # Keep controls at their natural height. On compact windows they scroll
        # independently instead of being squeezed into overlapping rows.
        width=max(1,self.header_scroll.viewport().width())
        wanted=max(self.header_layout.minimumSize().height(),self.header_layout.totalHeightForWidth(width))
        reserve=self.grid.minimumHeight()+self.root.spacing()
        if not self.retry.isHidden():reserve+=self.retry.sizeHint().height()+self.root.spacing()
        self.header_scroll.setFixedHeight(max(80,min(wanted,max(80,self.height()-reserve))))
        self.root.activate()
