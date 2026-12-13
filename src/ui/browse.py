"""Responsive, asynchronously paginated anime discovery."""
from datetime import date, datetime, timedelta
from PySide6.QtCore import Qt, Signal, QTimer, QSignalBlocker
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLineEdit, QComboBox, QPushButton, QLabel, QListWidgetItem, QScrollArea, QFrame
from .library import PosterGrid
from ..anime.browse import catalogue, airing_schedule
from ..anime.recommendation_engine import RecommendationEngine, MODELS
import time
from .tasks import LatestTask
from ..core.media_identity import media_id
from .discover import DiscoverSpotlight, TasteDialog, taste_preferences, save_taste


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
        self.heading = QLabel("Browse anime");self.heading.setObjectName("cinemaHeading");self.heading.hide()
        layout.addWidget(self.heading)
        self.discovery=QWidget();self.discovery_row=QGridLayout(self.discovery);self.discovery_row.setContentsMargins(0,0,0,0)
        self.discovery_buttons={}
        for key,caption in (("seasonal","This season"),("personal","For you"),("schedule","Schedule"),
                            ("trending","Trending"),("airing","Airing now"),("upcoming","Upcoming")):
            button=QPushButton(caption);button.setCheckable(True);button.setObjectName("cinemaNav")
            button.clicked.connect(lambda checked=False,mode=key:self.select_discovery(mode))
            self.discovery_buttons[key]=button;self.discovery_row.addWidget(button,0,len(self.discovery_buttons)-1)
        layout.addWidget(self.discovery);self.discovery.hide()
        self.season_tools=QWidget();season_row=QGridLayout(self.season_tools);season_row.setContentsMargins(0,0,0,0)
        self.season_row = season_row
        self.season_select=QComboBox();self.season_select.addItems(["Winter","Spring","Summer","Fall"])
        self.season_select.setCurrentIndex((date.today().month-1)//3)
        self.year_select=QComboBox();self.year_select.addItems([str(y) for y in range(date.today().year+1,1989,-1)])
        self.year_select.setCurrentText(str(date.today().year))
        self.collection=QComboBox();self.collection.addItems(["Genre collections","Action","Adventure","Comedy","Drama","Fantasy","Mystery","Romance","Sci-Fi","Slice of Life","Sports"])
        taste=QPushButton("Your taste");taste.clicked.connect(self.edit_taste)
        self.season_controls=(self.season_select,self.year_select,self.collection,taste)
        for i,widget in enumerate(self.season_controls):season_row.addWidget(widget,0,i)
        layout.addWidget(self.season_tools)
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
        row = QHBoxLayout()
        self.toolbar = row
        self.search = QLineEdit(); self.search.setPlaceholderText("Search anime…"); self.search.setClearButtonEnabled(True)
        self.sort = QComboBox()
        for title, value in (("Trending", "TRENDING_DESC"), ("Popular", "POPULARITY_DESC"), ("Highest rated", "SCORE_DESC"),
                             ("Newest", "START_DATE_DESC"), ("Title A–Z", "TITLE_ENGLISH")):
            self.sort.addItem(title, value)
        self.filters_button = QPushButton("Filters"); self.filters_button.setCheckable(True)
        reset = QPushButton("Reset"); reset.clicked.connect(self.reset)
        self.smart_search_button = QPushButton("Find a story")
        self.smart_search_button.clicked.connect(lambda: self.window()._open_smart_search())
        row.addWidget(self.search, 1); row.addWidget(self.sort); row.addWidget(self.filters_button); row.addWidget(reset)
        row.addWidget(self.smart_search_button)
        layout.addLayout(row)
        self.filter_box = QWidget(); self.filters_layout = QGridLayout(self.filter_box); self.filters_layout.setContentsMargins(0, 0, 0, 0)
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
            control.setToolTip(caption); control.setMinimumWidth(100)
            control.currentIndexChanged.connect(self.schedule)
            self.controls[key] = control
        self.controls["tag"].setEditable(True)
        tag_editor = self.controls["tag"].lineEdit()
        if tag_editor:
            tag_editor.textEdited.connect(self.schedule)
        self.studio = QLineEdit(); self.studio.setPlaceholderText("Studio, e.g. Kyoto Animation"); self.studio.textEdited.connect(self.schedule)
        self.controls["studio"] = self.studio
        self.controls["country"].setToolTip("Country of origin. AniList does not catalogue dubbed audio availability.")
        layout.addWidget(self.filter_box)
        self.filters_button.setChecked(True)
        self.filters_button.toggled.connect(self.filter_box.setVisible)
        self.filters_button.toggled.connect(lambda _:QTimer.singleShot(0,self,self.fit_header))
        self.message = QLabel("Discover anime from AniList"); self.message.setObjectName("subLabel"); self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.grid = PosterGrid(); root.addWidget(self.grid, 1)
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

    def configure_layout(self, cinema):
        self.cinema = cinema
        self.heading.hide()  # The shared illustrated header now supplies the page title.
        self.discovery.show()
        self.season_tools.show()
        self.spotlight.setVisible((cinema or self.discovery_mode == "personal") and bool(self.entries))
        for key,button in self.discovery_buttons.items():button.setChecked(key==self.discovery_mode)
        self.search.setMinimumHeight(0)
        self.search.setMaximumWidth(16777215)
        for control in self.controls.values():
            control.setObjectName("cinemaFilter" if cinema else "")
        self.grid.reflow()
        self.reflow_filters()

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
        controls=[self.search,self.sort,*self.controls.values()]
        blockers=[QSignalBlocker(control) for control in controls]
        self.search.clear();self.studio.clear();self.sort.setCurrentIndex(0)
        for control in self.controls.values():
            if isinstance(control,QComboBox):control.setCurrentIndex(0)
        if mode in ("airing","upcoming"):
            control=self.controls["status"]
            control.setCurrentIndex(control.findData("RELEASING" if mode=="airing" else "NOT_YET_RELEASED"))
            if mode=="upcoming":self.sort.setCurrentIndex(self.sort.findData("POPULARITY_DESC"))
        if mode=="seasonal":
            for key,value in (("season",self.season_select.currentText().upper()),("year",self.year_select.currentText())):
                control=self.controls[key];control.setCurrentIndex(control.findData(value))
        del blockers
        self.discovery_mode=mode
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
        self.personal.hide()
        for button in self.discovery_buttons.values():button.setChecked(False)
        self.loading = True
        self.retry.hide()
        self.timer.start()

    def reset(self):
        self.search.clear(); self.studio.clear(); self.sort.setCurrentIndex(0)
        for control in self.controls.values():
            if isinstance(control, QComboBox): control.setCurrentIndex(0)
        self.schedule()

    def reload(self):
        self.personal.setVisible(self.discovery_mode == "personal")
        self.section.clear()
        self.groups = {}
        self.timer.stop()
        self.generation += 1; self.page = 0; self.entries = []; self.grid.clear(); self.has_next = False
        self.started = True
        self.spotlight.hide()
        self.request(1)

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
            return
        self.page = page; self.has_next = bool(result.get("hasNextPage"))
        known = {media_id(e) for e in self.entries}
        for entry in result["entries"]:
            if media_id(entry) not in known:
                self.entries.append(entry); known.add(media_id(entry))
                item = QListWidgetItem(); item.setData(Qt.ItemDataRole.UserRole, entry); self.grid.addItem(item)
        self.sync_library()
        total = result.get("total")
        self.message.setText(f"{len(self.entries):,} shown" + (f" · {total:,}{'+' if total >= 5000 else ''} catalogue matches" if total else "") if self.entries else "No matching anime. Try different filters.")
        if result.get("note"):self.message.setText(result["note"])
        if self.entries and (getattr(self,"cinema",False) or self.discovery_mode=="personal"):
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
        if hasattr(self,"season_controls"):
            columns=2 if self.width()<650 else 4
            for i,widget in enumerate(self.season_controls):
                self.season_row.removeWidget(widget)
                self.season_row.addWidget(widget,i//columns,i%columns)
        inline = getattr(self,"cinema",False) and self.width()>=1400
        if inline != getattr(self,"_inline_filters",None):
            self._inline_filters = inline
            self.header_layout.removeWidget(self.filter_box);self.toolbar.removeWidget(self.filter_box)
            if inline:self.toolbar.insertWidget(2,self.filter_box,4)
            else:self.header_layout.insertWidget(self.header_layout.indexOf(self.message),self.filter_box)
            self.filter_box.setVisible(inline or self.filters_button.isChecked())
            self.filters_button.setVisible(not inline)
        columns = len(self.controls) if inline else max(2, min(5, self.width()//170))
        for i, control in enumerate(self.controls.values()):
            self.filters_layout.removeWidget(control); self.filters_layout.addWidget(control, i//columns, i%columns)
        for i in range(len(self.controls)):
            self.filters_layout.setColumnStretch(i,1 if i<columns else 0)
        for i,button in enumerate(self.discovery_buttons.values()):
            columns=2 if self.width()<550 else 3 if self.width()<950 else 6
            self.discovery_row.addWidget(button,i//columns,i%columns)
        QTimer.singleShot(0,self,self.fit_header)

    def fit_header(self):
        # Keep controls at their natural height. On compact windows they scroll
        # independently instead of being squeezed into overlapping rows.
        width=max(1,self.header_scroll.viewport().width())
        wanted=max(self.header_layout.minimumSize().height(),self.header_layout.totalHeightForWidth(width))
        reserve=self.grid.minimumHeight()+self.root.spacing()
        if not self.retry.isHidden():reserve+=self.retry.sizeHint().height()+self.root.spacing()
        self.header_scroll.setFixedHeight(max(80,min(wanted,max(80,self.height()-reserve))))
