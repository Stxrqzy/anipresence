"""Live Discord activity preview, with per-state templates and artwork."""
import copy
import time
from contextlib import ExitStack
from PySide6.QtCore import Qt, QTimer, QRectF, QSignalBlocker
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
                               QLineEdit, QComboBox, QCheckBox, QPushButton, QSpinBox,
                               QFrame, QScrollArea, QWidget)
from ..core.presence import PROFILES, TOKENS, ARC_TOKENS, build_presence, validate_template, artwork_url
from .poster import draw_filled_pixmap


class PresenceCard(QFrame):
    def __init__(self, owner):
        super().__init__(); self.owner = owner; self.payload = {}
        self.setMinimumHeight(235); self.setMinimumWidth(0)

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1,1,-1,-1)
        p.setBrush(QColor("#2b2d31")); p.setPen(QColor("#44464e")); p.drawRoundedRect(rect,14,14)
        p.setPen(QColor("#b5bac1")); p.drawText(20,30,"WATCHING ANIME")
        art = QRectF(20,50,90,120); url = self.payload.get("large_image")
        pm = self.owner._images.get(self.owner._cover_cache_path(url),180,240) if url else None
        if pm is not None and not pm.isNull(): draw_filled_pixmap(p,art,pm,9)
        else:
            p.fillRect(art,QColor("#41434a"))
            p.drawText(art,Qt.AlignCenter,"AP")
            if url:self.owner._request_library_poster(url)
        x = 128; width = max(1,self.width()-x-20)
        p.setPen(QColor("#f2f3f5"))
        for y,key in ((60,"details"),(90,"state")):
            p.drawText(QRectF(x,y,width,26),Qt.AlignVCenter,
                       p.fontMetrics().elidedText(self.payload.get(key,""),Qt.ElideRight,width))
        start,end = self.payload.get("start"),self.payload.get("end")
        timer = "Timer hidden" if start is None else f"{max(0,int(time.time())-start)//60:02d}:{max(0,int(time.time())-start)%60:02d} elapsed"
        p.setPen(QColor("#b5bac1")); p.drawText(QRectF(x,124,width,24),Qt.AlignVCenter,timer)
        if start is not None and end is not None:
            p.fillRect(QRectF(x,159,width,4),QColor("#4e5058"))
            fraction=max(0,min(1,(time.time()-start)/max(1,end-start)))
            p.fillRect(QRectF(x,159,width*fraction,4),QColor("#b5bac1"))
        buttons=self.payload.get("buttons") or []
        for i,button in enumerate(buttons):
            box=QRectF(20+i*(self.width()-40)/max(1,len(buttons)),190,(self.width()-48)/max(1,len(buttons)),30)
            p.setPen(Qt.NoPen);p.setBrush(QColor("#41434a"));p.drawRoundedRect(box,5,5)
            p.setPen(QColor("#f2f3f5"));p.drawText(box,Qt.AlignCenter,button["label"])
        p.end()


class PresenceDesigner(QDialog):
    def __init__(self, owner):
        super().__init__(owner); self.owner=owner; self.setObjectName("themeEditor")
        self.generation = owner.controller._account_generation
        owner.bridge.recent.connect(self.account_event)
        self.setWindowTitle("Discord presence designer"); self.resize(650,800)
        self.draft=copy.deepcopy(owner.cfg.data.presence_design or {})
        self.draft.setdefault("profiles",copy.deepcopy(PROFILES)); self.draft.setdefault("artwork",{})
        self.profile="watching"; self.sample_start=int(time.time())-360
        outer=QVBoxLayout(self)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame)
        host=QWidget();body=QVBoxLayout(host);body.setSpacing(12);scroll.setWidget(host);outer.addWidget(scroll)
        title=QLabel("Your presence, your way");title.setObjectName("cardHeading");body.addWidget(title)
        hint=QLabel("The same renderer drives this preview, Discord and Vencord. Changes take effect after Apply, on the next detection update.")
        hint.setWordWrap(True);body.addWidget(hint)
        from .creative import installed_choices
        from ..core.creative import builtins
        self.presets = QComboBox()
        self.presets.setAccessibleName("Presence preset")
        self.presets.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.defaults = {p["id"]: p for p in builtins() if p["kind"] == "preset"}
        for key, item in self.defaults.items():
            self.presets.addItem(item["name"], ":" + key)
        for item in installed_choices(owner, "preset"):
            self.presets.addItem("Installed · " + item["name"], item["id"])
        row = QHBoxLayout()
        row.addWidget(self.presets, 1)
        load = QPushButton("Load preset into draft")
        load.clicked.connect(self.load_preset)
        row.addWidget(load)
        body.addLayout(row)
        self.enabled=QCheckBox("Use my presence design");self.enabled.setChecked(self.draft.get("enabled",False));body.addWidget(self.enabled)
        self.spoiler=QCheckBox("Spoiler-free: hide episode details, artwork and playback progress")
        self.spoiler.setChecked(self.draft.get("spoiler_free",False));body.addWidget(self.spoiler)
        row=QHBoxLayout();self.mode=QComboBox()
        for key,caption in (("watching","Watching"),("paused","Paused"),("rewatching","Rewatching"),("spoiler","Spoiler-free")):self.mode.addItem(caption,key)
        row.addWidget(QLabel("Edit & preview"));row.addWidget(self.mode,1)
        self.source=QComboBox();self.source.addItems(["Current playback","Sample anime"]);row.addWidget(self.source);body.addLayout(row)
        self.preview=PresenceCard(owner);body.addWidget(self.preview)
        form=QFormLayout();form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.details=QLineEdit();self.state=QLineEdit()
        self.details.setMaxLength(256);self.state.setMaxLength(256)
        form.addRow("Title line",self.details);form.addRow("Status line",self.state)
        body.addLayout(form)
        tokens=QLabel("Placeholders: "+"  ".join("{"+t+"}" for t in TOKENS));tokens.setWordWrap(True);tokens.setObjectName("subLabel");body.addWidget(tokens)
        reset=QPushButton("Reset this layout");reset.clicked.connect(self.reset_profile);body.addWidget(reset)
        self.timing=QComboBox()
        for caption,value in (("Episode progress","progress"),("Session elapsed","elapsed"),("Hidden","hidden")):self.timing.addItem(caption,value)
        self.timing.setCurrentIndex(max(0,self.timing.findData(self.draft.get("timing","progress"))))
        form.addRow("Timer",self.timing)
        row=QHBoxLayout();self.watch=QCheckBox("Watch button");self.anilist=QCheckBox("AniList button")
        for field,control in (("watch_button",self.watch),("anilist_button",self.anilist)):
            control.setChecked(self.draft.get(field,True));row.addWidget(control)
        body.addLayout(row)
        body.addWidget(QLabel("Per-anime artwork override"))
        self.anime_choice=QComboBox();self.anime_choice.setMinimumWidth(0)
        self.anime_choice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.anime_choice.addItem("Choose from your library…",0)
        for entry in owner._library_modern.entries:
            if entry.get("anilist_id"):self.anime_choice.addItem(entry.get("title") or "Anime",entry["anilist_id"])
        body.addWidget(self.anime_choice)
        self.overrides=QComboBox();self.overrides.setMinimumWidth(0);body.addWidget(self.overrides)
        row=QHBoxLayout();self.identity=QSpinBox();self.identity.setRange(1,2_000_000_000);self.identity.setPrefix("AniList ID ")
        self.identity.setValue(int((owner._current_payload or {}).get("anilist_id") or 154587))
        row.addWidget(self.identity);body.addLayout(row)
        self.image=QLineEdit();self.image.setPlaceholderText("Public HTTPS image URL · blank uses normal cover")
        body.addWidget(self.image)
        row=QHBoxLayout()
        for caption,slot in (("Set artwork",self.set_art),("Remove override",self.remove_art)):
            button=QPushButton(caption);button.clicked.connect(slot);row.addWidget(button)
        body.addLayout(row)
        note=QLabel("Discord loads public image URLs; local files are not supported. Rewatching is detected from your active AniList list. Existing privacy, adult-content and paused-presence settings still apply.")
        note.setWordWrap(True);note.setObjectName("subLabel");body.addWidget(note)
        self.message=QLabel();self.message.setWordWrap(True);body.addWidget(self.message)
        row=QHBoxLayout();row.addStretch()
        apply=QPushButton("Apply design");apply.clicked.connect(self.save);row.addWidget(apply)
        close=QPushButton("Close");close.clicked.connect(self.accept);row.addWidget(close);outer.addLayout(row)
        self.mode.currentIndexChanged.connect(self.change_profile)
        self.source.currentIndexChanged.connect(self.refresh)
        for control in (self.enabled,self.spoiler,self.watch,self.anilist):control.toggled.connect(self.refresh)
        self.timing.currentIndexChanged.connect(self.refresh)
        self.details.textChanged.connect(self.refresh);self.state.textChanged.connect(self.refresh)
        self.overrides.currentIndexChanged.connect(self.select_art)
        self.anime_choice.currentIndexChanged.connect(self.select_anime)
        self.load_profile();self.refresh_overrides()
        self.timer=QTimer(self);self.timer.setInterval(1000);self.timer.timeout.connect(self.refresh);self.timer.start()

    def account_event(self, *_):
        if self.generation != self.owner.controller._account_generation:
            self.timer.stop()
            self.reject()

    def load_preset(self):
        if self.generation != self.owner.controller._account_generation:
            return
        from .creative import installed_package
        key = self.presets.currentData()
        try:
            package = (self.defaults[key[1:]] if key.startswith(":")
                       else installed_package(self.owner, "preset", key))
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        self.draft = copy.deepcopy(package["data"])
        with ExitStack() as stack:
            for widget, field in ((self.enabled, "enabled"), (self.spoiler, "spoiler_free"),
                                  (self.watch, "watch_button"), (self.anilist, "anilist_button")):
                stack.enter_context(QSignalBlocker(widget))
                widget.setChecked(self.draft[field])
            with QSignalBlocker(self.timing):
                self.timing.setCurrentIndex(self.timing.findData(self.draft["timing"]))
        self.image.clear()
        self.load_profile()
        self.refresh_overrides()
        self.message.setText("Loaded into draft. Apply design to save.")

    def load_profile(self):
        values=self.draft["profiles"].get(self.profile,PROFILES[self.profile])
        with QSignalBlocker(self.details),QSignalBlocker(self.state):
            self.details.setText(values["details"]);self.state.setText(values["state"])
        self.refresh()

    def change_profile(self):
        self.profile=self.mode.currentData();self.load_profile()

    def reset_profile(self):
        self.draft["profiles"][self.profile]=dict(PROFILES[self.profile]);self.load_profile()

    def refresh(self,*_):
        self.draft.update(enabled=self.enabled.isChecked(),spoiler_free=self.spoiler.isChecked(),
                          timing=self.timing.currentData(),watch_button=self.watch.isChecked(),anilist_button=self.anilist.isChecked())
        self.draft["profiles"][self.profile]={"details":self.details.text(),"state":self.state.text()}
        sample=dict(title="Frieren: Beyond Journey's End",anilist_id=154587,episode=4,episodes_total=28,
                    episode_title="An unexpected journey",website="Streaming site",current_time=360,duration=1440,
                    session_start=self.sample_start,url="https://anilist.co/anime/154587",anilist_url="https://anilist.co/anime/154587")
        data=dict(self.owner._current_payload or sample) if self.source.currentIndex()==0 else sample
        if self.source.currentIndex()==0 and self.owner._current_payload:
            requested = any("{"+token+"}" in self.details.text()+self.state.text() for token in ARC_TOKENS)
            data.update(self.owner.controller.arc_presence(data, request=requested))
        data["paused"]=self.profile=="paused";data["rewatching"]=self.profile=="rewatching"
        self.preview.payload=build_presence(data,self.owner.cfg.data,self.draft,mode=self.profile)
        self.preview.update()

    def refresh_overrides(self):
        with QSignalBlocker(self.overrides):
            self.overrides.clear();self.overrides.addItem("Choose a saved artwork override…","")
            for identity in self.draft["artwork"]:self.overrides.addItem("AniList · "+identity,identity)

    def select_art(self):
        identity=self.overrides.currentData()
        if identity:self.identity.setValue(int(identity));self.image.setText(self.draft["artwork"][identity])

    def select_anime(self):
        identity=self.anime_choice.currentData()
        if identity:
            self.identity.setValue(identity)
            self.image.setText(self.draft["artwork"].get(str(identity),""))

    def set_art(self):
        value=self.image.text().strip()
        if not artwork_url(value):self.message.setText("Enter a public HTTPS image URL.");return
        self.draft["artwork"][str(self.identity.value())]=value
        self.refresh_overrides();self.refresh();self.message.setText("Artwork added to this draft. Apply to save.")

    def remove_art(self):
        self.draft["artwork"].pop(str(self.identity.value()),None);self.image.clear();self.refresh_overrides();self.refresh()

    def save(self):
        if self.generation != self.owner.controller._account_generation:
            return
        try:
            for values in self.draft["profiles"].values():
                for template in values.values():validate_template(template)
        except ValueError as exc:self.message.setText(str(exc));return
        self.owner.cfg.set(presence_design=copy.deepcopy(self.draft))
        self.owner.controller._last_sent=None
        self.message.setText("Saved. The next playback update uses this design.")
