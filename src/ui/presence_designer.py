"""Live Discord activity preview, with per-state templates and artwork."""
import copy
import time
from contextlib import ExitStack
from PySide6.QtCore import Qt, QTimer, QRectF, QSignalBlocker
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
                               QLineEdit, QComboBox, QCheckBox, QPushButton, QSpinBox,
                               QFrame, QMenu, QScrollArea, QWidget)
from ..core.presence import (LINE_LIMIT, PROFILES, TEMPLATE_LIMIT, TOKENS, artwork_url,
                             build_presence, upgrade_template, validate_template)
from .poster import draw_filled_pixmap


TOKEN_LABELS = {
    "title": "Anime title", "episode": "Episode with total", "episode_name": "Episode title",
    "site": "Streaming site", "airing": "Next airing", "status": "Playback status",
    "progress": "Episode number", "total": "Episode count",
}
LINE_LABELS = {"details": "Title line", "state": "Status line"}
MODES = ("watching", "paused", "rewatching")


class PresenceCard(QFrame):
    def __init__(self, owner):
        super().__init__(); self.owner = owner; self.payload = {}
        self.request_artwork = False
        self.setMinimumHeight(235); self.setMinimumWidth(0)
        self.setAccessibleName("Discord activity preview")

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1,1,-1,-1)
        p.setBrush(QColor("#2b2d31")); p.setPen(QColor("#44464e")); p.drawRoundedRect(rect,14,14)
        p.setPen(QColor("#b5bac1")); p.drawText(20,30,"WATCHING ANIME")
        art = QRectF(20,50,90,120); url = self.payload.get("large_image")
        pm = self.owner._images.get(self.owner._cover_cache_path(url),180,240) if url else None
        if pm is not None and not pm.isNull(): draw_filled_pixmap(p,art,pm,9)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#41434a"))
            p.drawRoundedRect(art, 9, 9)
            p.setPen(QColor("#dbdee1"))
            p.drawText(art, Qt.AlignCenter, "Cover" if url else "No cover")
            if url and self.request_artwork:
                self.owner._request_library_poster(url)
        x = 128; width = max(1,self.width()-x-20)
        p.setPen(QColor("#f2f3f5"))
        for y,key in ((60,"details"),(90,"state")):
            font = self.font()
            font.setBold(key == "details")
            p.setFont(font)
            p.drawText(QRectF(x,y,width,26),Qt.AlignVCenter,
                       p.fontMetrics().elidedText(self.payload.get(key,""),Qt.ElideRight,width))
        start,end = self.payload.get("start"),self.payload.get("end")
        timer = "Timer hidden"
        if start is not None:
            elapsed = max(0, int(time.time()) - start)
            timer = f"{elapsed//60:02d}:{elapsed%60:02d}"
            timer += f" / {(end-start)//60:02d}:{(end-start)%60:02d}" if end is not None else " elapsed"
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
        self.profile="watching"; self.sample_start=int(time.time())-360
        outer=QVBoxLayout(self)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame)
        host=QWidget();body=QVBoxLayout(host);body.setSpacing(12);scroll.setWidget(host);outer.addWidget(scroll)
        title=QLabel("Discord & Vencord");title.setObjectName("cardHeading");body.addWidget(title)
        hint=QLabel("Preview a draft for each playback state. Apply saves your changes for the next playback update.")
        hint.setWordWrap(True);body.addWidget(hint)
        from .creative import installed_choices
        from ..core.creative import builtins, RETIRED_PRESETS
        self.presets = QComboBox()
        self.presets.setAccessibleName("Presence preset")
        self.presets.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.defaults = {p["id"]: p for p in builtins() if p["kind"] == "preset"}
        for key, item in self.defaults.items():
            self.presets.addItem(item["name"], ":" + key)
        for item in installed_choices(owner, "preset"):
            if item["id"] not in RETIRED_PRESETS:
                self.presets.addItem("Installed · " + item["name"], item["id"])
        row = QHBoxLayout()
        row.addWidget(self.presets, 1)
        load = QPushButton("Load preset into draft")
        load.clicked.connect(self.load_preset)
        row.addWidget(load)
        body.addLayout(row)
        self.enabled=QCheckBox("Use my presence design");body.addWidget(self.enabled)
        row=QHBoxLayout();self.mode=QComboBox()
        for key in MODES:
            self.mode.addItem(key.title(), key)
        row.addWidget(QLabel("Edit & preview"));row.addWidget(self.mode,1)
        self.source=QComboBox();self.source.addItems(["Current playback","Sample anime"]);row.addWidget(self.source);body.addLayout(row)
        self.mode.setAccessibleName("Playback state to edit")
        self.source.setAccessibleName("Preview source")
        self.preview=PresenceCard(owner);body.addWidget(self.preview)
        self.preview_info = QLabel()
        self.preview_info.setObjectName("subLabel")
        self.preview_info.setWordWrap(True)
        body.addWidget(self.preview_info)
        form=QFormLayout();form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.details = self.template_row(form, "details")
        self.state = self.template_row(form, "state")
        body.addLayout(form)
        self.timing=QComboBox()
        for caption,value in (("Episode progress","progress"),("Session elapsed","elapsed"),("Hidden","hidden")):self.timing.addItem(caption,value)
        form.addRow("Timer",self.timing)
        row=QHBoxLayout();self.watch=QCheckBox("Watch button");self.anilist=QCheckBox("AniList button")
        row.addWidget(self.watch);row.addWidget(self.anilist);row.addStretch()
        reset=QPushButton("Reset this layout");reset.clicked.connect(self.reset_profile);row.addWidget(reset)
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
        self.image=QLineEdit();self.image.setPlaceholderText("Public HTTPS image URL")
        body.addWidget(self.image)
        row=QHBoxLayout()
        for caption,slot in (("Set artwork",self.set_art),("Remove override",self.remove_art)):
            button=QPushButton(caption);button.clicked.connect(slot);row.addWidget(button)
        body.addLayout(row)
        note=QLabel("Discord loads public image URLs; local files are not supported. Rewatching is detected from your active AniList list. Existing privacy, adult-content and paused-presence settings still apply.")
        note.setWordWrap(True);note.setObjectName("subLabel");body.addWidget(note)
        self.validation = QLabel()
        self.message = QLabel()
        for label in (self.validation, self.message):
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            outer.addWidget(label)
        row = QHBoxLayout()
        revert = QPushButton("Revert to saved")
        revert.clicked.connect(self.revert)
        row.addWidget(revert)
        row.addStretch()
        self.apply_button = QPushButton("Apply design")
        self.apply_button.setObjectName("primaryAction")
        self.apply_button.clicked.connect(self.save)
        row.addWidget(self.apply_button)
        close=QPushButton("Close");close.clicked.connect(self.accept);row.addWidget(close);outer.addLayout(row)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.mode.currentIndexChanged.connect(self.change_profile)
        self.source.currentIndexChanged.connect(self.refresh)
        for control in (self.enabled,self.watch,self.anilist):control.toggled.connect(self.refresh)
        self.timing.currentIndexChanged.connect(self.refresh)
        self.details.textChanged.connect(self.refresh);self.state.textChanged.connect(self.refresh)
        self.overrides.currentIndexChanged.connect(self.select_art)
        self.anime_choice.currentIndexChanged.connect(self.select_anime)
        self.load_design(owner.cfg.data.presence_design)
        self.timer=QTimer(self);self.timer.setInterval(1000);self.timer.timeout.connect(self.refresh);self.timer.start()
        self.finished.connect(self.timer.stop)

    def template_row(self, form, field):
        label = LINE_LABELS[field]
        edit = QLineEdit()
        edit.setAccessibleName(label)
        edit.setMaxLength(TEMPLATE_LIMIT)
        edit.setPlaceholderText("Anime title" if field == "details" else "Playback status")
        insert = QPushButton("Insert…")
        insert.setAccessibleName("Insert placeholder in " + label.lower())
        menu = QMenu(insert)
        for token in TOKENS:
            placeholder = "{" + token + "}"
            action = menu.addAction(f"{TOKEN_LABELS[token]}    {placeholder}")
            action.setData(placeholder)
        menu.triggered.connect(lambda action: self.insert_token(edit, action.data()))
        insert.setMenu(menu)
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        row.addWidget(insert)
        form.addRow(label, row)
        return edit

    def insert_token(self, edit, text):
        # A truncated placeholder would leave the template invalid.
        remaining = edit.maxLength() - len(edit.text().encode("utf-16-le")) // 2
        remaining += len(edit.selectedText().encode("utf-16-le")) // 2
        if len(text) > remaining:
            self.message.setText("Make room for the full placeholder or select text to replace.")
            return
        edit.insert(text)
        edit.setFocus()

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
        self.load_design(package["data"])
        self.message.setText("Loaded into draft. Apply design to save.")

    def revert(self):
        if self.generation == self.owner.controller._account_generation:
            self.load_design(self.owner.cfg.data.presence_design)
            self.message.setText("Restored the saved design.")

    def load_design(self, design):
        self.draft = copy.deepcopy(design or {})
        self.draft.setdefault("artwork", {})
        profiles = self.draft.setdefault("profiles", {})
        for mode, defaults in PROFILES.items():
            lines = profiles.setdefault(mode, {})
            for field, default in defaults.items():
                value = lines.setdefault(field, default)
                try:
                    lines[field] = upgrade_template(value)
                except ValueError:
                    pass  # Leave invalid custom templates visible for correction.
        with ExitStack() as stack:
            for widget, field, default in ((self.enabled, "enabled", False),
                                           (self.watch, "watch_button", True), (self.anilist, "anilist_button", True)):
                stack.enter_context(QSignalBlocker(widget))
                widget.setChecked(self.draft.get(field, default))
            with QSignalBlocker(self.timing):
                self.timing.setCurrentIndex(max(0, self.timing.findData(self.draft.get("timing", "progress"))))
        self.image.setText(self.draft["artwork"].get(str(self.identity.value()), ""))
        self.load_profile()
        self.refresh_overrides()

    def load_profile(self):
        self.message.clear()
        values=self.draft["profiles"].get(self.profile,PROFILES[self.profile])
        with QSignalBlocker(self.details),QSignalBlocker(self.state):
            self.details.setText(values["details"]);self.state.setText(values["state"])
        self.refresh()

    def change_profile(self):
        self.profile=self.mode.currentData();self.load_profile()

    def reset_profile(self):
        self.draft["profiles"][self.profile]=dict(PROFILES[self.profile]);self.load_profile()

    def validation_error(self):
        for mode in MODES:
            for field, label in LINE_LABELS.items():
                try:
                    validate_template(self.draft["profiles"][mode][field])
                except ValueError as exc:
                    return f"{mode.title()} · {label}: {exc}"
        return ""

    def refresh(self, *changes):
        if self.generation != self.owner.controller._account_generation:
            return
        self.draft.update(enabled=self.enabled.isChecked(),
                          timing=self.timing.currentData(),watch_button=self.watch.isChecked(),anilist_button=self.anilist.isChecked())
        self.draft["profiles"][self.profile]={"details":self.details.text(),"state":self.state.text()}
        error = self.validation_error()
        self.validation.setText(error)
        self.validation.setVisible(bool(error))
        self.apply_button.setEnabled(not error)
        if changes:
            self.message.clear()
        current = self.owner._current_payload if self.source.currentIndex() == 0 else None
        now = int(time.time())
        if current:
            data = dict(current)
            data.update(self.owner.controller.presence_context(data))
            source = "Current playback"
        else:
            source = "No playback · Showing sample" if self.source.currentIndex() == 0 else "Sample anime"
            data = dict(title="Frieren: Beyond Journey's End", anilist_id=154587, episode=4, episodes_total=28,
                        episode_title="An unexpected journey", website="Streaming site", duration=1440,
                        current_time=(now-self.sample_start) % 1440, session_start=self.sample_start,
                        url="https://anilist.co/anime/154587", anilist_url="https://anilist.co/anime/154587")
        data["paused"]=self.profile=="paused";data["rewatching"]=self.profile=="rewatching"
        payload = build_presence(data, self.owner.cfg.data, dict(self.draft, enabled=True), mode=self.profile, now=now)
        self.preview.request_artwork = self.draft["enabled"]
        self.preview.payload = payload
        self.preview.setAccessibleDescription(payload["details"] + "\n" + payload["state"])
        self.preview.update()
        counts = f"Title {len(payload['details'])}/{LINE_LIMIT} · Status {len(payload['state'])}/{LINE_LIMIT}"
        if not self.draft["enabled"]:
            source += " · Design off"
        self.preview_info.setText(f"{source} · {counts}")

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
        self.message.setText("Artwork override removed from this draft. Apply to save.")

    def save(self):
        if self.generation != self.owner.controller._account_generation:
            return
        if self.validation_error():
            return
        try:
            self.owner.cfg.set(presence_design=copy.deepcopy(self.draft))
        except (ValueError, OSError) as exc:
            self.message.setText(f"Could not save: {exc}")
            return
        self.owner.controller._last_sent=None
        self.message.setText("Saved. The next playback update uses this design." if self.draft["enabled"]
                             else "Saved. Custom presence is off.")
