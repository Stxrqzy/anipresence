"""Floating playback remote. All positions and acknowledgements come from the active player."""
import math
from PySide6.QtCore import Qt, QTimer, QRect
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QCheckBox, QApplication, QSlider
from .theme_art import surface_color
from ..core.media import MediaKey


def clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}:{seconds:02}"


def timed(snapshot):
    if not snapshot:
        return False
    position, duration = snapshot["body"].get("timestamp"), snapshot.get("duration")
    return (all(type(n) in (float, int) and math.isfinite(n) for n in (position, duration))
            and 0 <= position <= duration and 1 <= duration <= 2**31-1)


def binding(snapshot):
    if snapshot:
        body = snapshot["body"]
        return snapshot["generation"], body["media"], body.get("unit"), body.get("url")


class MiniCompanion(QDialog):
    def __init__(self, owner):
        super().__init__(owner, Qt.Tool)
        self.owner = owner
        self.setWindowTitle("AniPresence · Mini-player"); self.setObjectName("miniCompanion")
        self.setMinimumSize(300, 220); self.resize(380, 370)
        body = QVBoxLayout(self)
        header = QHBoxLayout()
        self.account = QLabel(); self.account.setTextFormat(Qt.PlainText); header.addWidget(self.account, 1)
        self.pin = QCheckBox("Always on top"); self.pin.toggled.connect(self.set_pinned)
        header.addWidget(self.pin); body.addLayout(header)
        row = QHBoxLayout()
        self.cover = QLabel(); self.cover.setFixedSize(72, 108); row.addWidget(self.cover)
        labels = QVBoxLayout()
        self.title = QLabel(); self.title.setWordWrap(True); self.title.setTextFormat(Qt.PlainText)
        self.title.setObjectName("cardHeading")
        self.position = QLabel(); self.position.setWordWrap(True)
        labels.addWidget(self.title); labels.addWidget(self.position); row.addLayout(labels, 1)
        body.addLayout(row)
        self.scrubber = QSlider(Qt.Horizontal)
        self.scrubber.setAccessibleName("Seek to position in seconds")
        self.scrubber.sliderMoved.connect(self.preview_time)
        self.scrubber.sliderReleased.connect(lambda: self.send(self.scrubber.sliderPosition()))
        self.scrubber.actionTriggered.connect(self.seek_key)
        body.addWidget(self.scrubber)
        controls = QHBoxLayout()
        self.back = QPushButton("−10 s"); self.forward = QPushButton("+10 s")
        self.back.setAccessibleName("Rewind ten seconds"); self.forward.setAccessibleName("Forward ten seconds")
        self.back.clicked.connect(lambda: self.step(-10)); self.forward.clicked.connect(lambda: self.step(10))
        self.player = QPushButton("Play / pause"); self.player.clicked.connect(self.toggle_player)
        controls.addWidget(self.back); controls.addWidget(self.player, 1); controls.addWidget(self.forward)
        body.addLayout(controls)
        row = QHBoxLayout()
        self.open = QPushButton("Details"); self.open.clicked.connect(self.open_title)
        queue = QPushButton("Queue"); queue.clicked.connect(lambda: owner._open_organization())
        for button in (self.open, queue):
            row.addWidget(button)
        body.addLayout(row)
        row = QHBoxLayout()
        self.pause = QPushButton(); self.pause.clicked.connect(owner._toggle_detection)
        self.incognito = QPushButton("Incognito"); self.incognito.clicked.connect(owner._toggle_incognito)
        row.addWidget(self.pause); row.addWidget(self.incognito); body.addLayout(row)
        self.notice = QLabel("Uses the active AniPresence session."); self.notice.setWordWrap(True); body.addWidget(self.notice)
        self.notice.setTextFormat(Qt.PlainText)
        self.snapshot = None
        self.generation = None
        self.style_signature = None
        self.command = None
        self.timer = QTimer(self); self.timer.setInterval(1000); self.timer.timeout.connect(self.refresh)
        owner.bridge.privacy_changed.connect(self.refresh)
        owner.bridge.recent.connect(lambda *_: self.refresh() if self.isVisible() else None)
        owner.bridge.detection.connect(lambda *_: self.refresh() if self.isVisible() else None)
        saved = owner.cfg.data.mini_companion
        self.pin.setChecked(saved.get("pinned", False))
        rect = saved.get("geometry")
        if isinstance(rect, list) and len(rect) == 4 and all(type(v) is int for v in rect):
            candidate = QRect(*rect)
            screen = next((s for s in QApplication.screens() if s.availableGeometry().intersects(candidate)), None)
            if screen:
                available = screen.availableGeometry()
                self.resize(min(available.width(), max(300, candidate.width())),
                            min(available.height(), max(220, candidate.height())))
                self.move(max(available.left(), min(candidate.x(), available.right()-self.width()+1)),
                          max(available.top(), min(candidate.y(), available.bottom()-self.height()+1)))

    def set_pinned(self, enabled):
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, enabled)
        if visible:
            self.show()

    def refresh(self):
        if not self.isVisible():
            return
        owner = self.owner
        if self.generation != owner.controller._account_generation:
            self.generation = owner.controller._account_generation
            self.command = None; self.notice.setText("Uses the active AniPresence session.")
        private = owner.controller.privacy.active()
        current = None if private else owner.controller.playback_snapshot()
        if binding(current) != binding(self.snapshot):
            self.snapshot = None
            self.command = None
            self.scrubber.setSliderDown(False)
            self.notice.setText("Controls require one active player in the browser extension.")
        self.snapshot = current
        self.account.setText(owner.controller.active_anilist_account or "Local profile")
        self.incognito.setText("Incognito · On" if owner.controller.privacy.active() else "Incognito · Off")
        self.incognito.setToolTip(owner.controller.privacy.description())
        self.pause.setText("Pause tracking" if owner.cfg.data.detection_enabled else "Resume tracking")
        light = owner._applied_theme == "light"
        signature = owner._applied_theme, owner.cfg.data.accent
        if signature != self.style_signature:
            self.style_signature = signature
            base = "#fafafa" if light else surface_color(*signature).name()
            self.setStyleSheet(f"QDialog#miniCompanion {{background:{base};}}"
                              f"QDialog#miniCompanion QLabel,QCheckBox {{color:{'#202020' if light else '#eeeeee'};}}")
        body = (self.snapshot or {}).get("body", {})
        if self.command:
            result = owner.controller.player_commands.result(self.command)
            self.notice.setText("Waiting for the active player…" if result["status"] in {"pending", "claimed"}
                               else "Player acknowledged." if result["status"] == "done" else result["error"])
            if result["status"] in {"done", "error"}:
                self.command = None
        ready = bool(body and ":ANIME:" in body.get("media", "") and not self.command)
        self.player.setEnabled(ready)
        self.player.setText("Play" if (current or {}).get("paused") else "Pause" if timed(current) else "Play / pause")
        self.title.setText("Incognito" if private else body.get("title") or "Waiting for playback")
        can_seek = timed(current)
        for control in (self.scrubber, self.forward, self.back):
            control.setEnabled(ready and can_seek)
        if can_seek:
            self.scrubber.setRange(0, max(0, math.ceil(current["duration"])-1))
            if not self.scrubber.isSliderDown():
                self.scrubber.setValue(int(body["timestamp"]))
            self.preview_time(self.scrubber.sliderPosition())
        else:
            self.scrubber.setRange(0, 1); self.scrubber.setValue(0)
            self.position.setText("Episode "+body.get("unit", "") if body else
                                  "Playback hidden." if private else "Start watching to see it here.")
        self.open.setEnabled(bool(body))
        entry = owner._current_payload or {}
        url = entry.get("cover") or entry.get("cover_url") or ""
        cover = None
        if (url and body and entry.get("_account_generation", self.generation) == self.generation
                and f"anilist:ANIME:{entry.get('anilist_id')}" == body["media"]):
            image = owner._images.get(owner._cover_cache_path(url), 144, 216)
            if image.isNull():
                owner._request_library_poster(url)
            else:
                cover = image.scaled(self.cover.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if cover is None:
            self.cover.clear()
        else:
            self.cover.setPixmap(cover)
        self.cover.setVisible(cover is not None)

    def open_title(self):
        snapshot = self.snapshot
        if not snapshot or snapshot["generation"] != self.owner.controller._account_generation:
            return
        body = snapshot["body"]; key = MediaKey.parse(body["media"])
        self.owner.show(); self.owner.raise_()
        self.owner._open_anime({"anilist_id": key.anilist_id, "media_type": key.kind.value, "title": body["title"],
                               "episode": body["unit"]})

    def toggle_player(self):
        self.send()

    def step(self, delta):
        if timed(self.snapshot):
            self.send(self.snapshot["body"]["timestamp"] + delta)

    def seek_key(self, action):
        if not self.scrubber.isSliderDown() and action != QSlider.SliderMove.value:
            self.send(self.scrubber.sliderPosition())

    def preview_time(self, seconds):
        if timed(self.snapshot):
            unit = self.snapshot["body"].get("unit", "")
            self.position.setText(f"Episode {unit}  ·  {clock(seconds)} / {clock(self.snapshot['duration'])}")

    def send(self, seconds=None):
        ctrl = self.owner.controller
        if not self.snapshot or self.command or ctrl.privacy.active():
            return
        if binding(self.snapshot) != binding(ctrl.playback_snapshot()):
            self.refresh()
            return
        try:
            point = None
            if seconds is not None:
                if not timed(self.snapshot):
                    return
                duration = self.snapshot["duration"]
                point = dict(self.snapshot["body"], duration=duration,
                             timestamp=max(0, min(seconds, duration-.1)))
            self.command = ctrl.request_player_action("seekTo" if point else "togglePause",
                                                      self.snapshot["generation"], point)
            self.notice.setText("Waiting for the active player…")
        except ValueError as exc:
            self.notice.setText(str(exc))

    def showEvent(self, event):
        super().showEvent(event); self.refresh(); self.timer.start()

    def hideEvent(self, event):
        self.timer.stop(); super().hideEvent(event)
        geometry = self.geometry()
        self.owner.cfg.set(mini_companion={"pinned": self.pin.isChecked(),
                                          "geometry": [geometry.x(), geometry.y(), geometry.width(), geometry.height()]})
