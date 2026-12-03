"""A lightweight controller view; it owns no detectors, timers for tracking or API clients."""
from PySide6.QtCore import Qt, QTimer, QRect
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QCheckBox, QApplication
from .polish import controls_qss
from .spoilers import present
from ..core.media import MediaKey


class MiniCompanion(QDialog):
    def __init__(self, owner):
        super().__init__(owner, Qt.Tool)
        self.owner = owner
        self.setWindowTitle("AniPresence Mini"); self.setObjectName("miniCompanion")
        self.setMinimumSize(300, 220); self.resize(380, 270)
        body = QVBoxLayout(self)
        self.account = QLabel(); body.addWidget(self.account)
        row = QHBoxLayout()
        self.cover = QLabel(); self.cover.setFixedSize(72, 108); row.addWidget(self.cover)
        labels = QVBoxLayout()
        self.title = QLabel(); self.title.setWordWrap(True); self.title.setTextFormat(Qt.PlainText)
        self.position = QLabel(); self.position.setWordWrap(True)
        labels.addWidget(self.title); labels.addWidget(self.position); row.addLayout(labels, 1)
        body.addLayout(row)
        row = QHBoxLayout()
        self.open = QPushButton("Details"); self.open.clicked.connect(self.open_title)
        self.bookmark = QPushButton("Bookmark"); self.bookmark.clicked.connect(owner._bookmark_current)
        queue = QPushButton("Queue"); queue.clicked.connect(lambda: owner._open_organization())
        for button in (self.open, self.bookmark, queue):
            row.addWidget(button)
        body.addLayout(row)
        row = QHBoxLayout()
        self.pause = QPushButton(); self.pause.clicked.connect(owner._toggle_detection)
        self.pin = QCheckBox("Always on top"); self.pin.toggled.connect(self.set_pinned)
        row.addWidget(self.pause); row.addWidget(self.pin); body.addLayout(row)
        self.notice = QLabel("Uses the active AniPresence session."); self.notice.setWordWrap(True); body.addWidget(self.notice)
        self.snapshot = None
        self.generation = None
        self.style_signature = None
        self.command = None
        self.player = QPushButton("Play / pause video"); self.player.clicked.connect(self.toggle_player)
        body.addWidget(self.player)
        self.incognito = QPushButton("Incognito"); self.incognito.clicked.connect(owner._toggle_incognito)
        body.addWidget(self.incognito)
        self.timer = QTimer(self); self.timer.setInterval(1000); self.timer.timeout.connect(self.refresh)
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
        self.snapshot = owner.controller.bookmark_snapshot()
        self.account.setText(owner.controller.active_anilist_account or "Local profile")
        self.incognito.setText("Incognito · On" if owner.controller.privacy.active() else "Incognito · Off")
        self.incognito.setToolTip(owner.controller.privacy.description())
        self.pause.setText("Pause tracking" if owner.cfg.data.detection_enabled else "Resume tracking")
        light = owner._applied_theme == "light"
        signature = owner._applied_theme, owner.cfg.data.accent
        if signature != self.style_signature:
            self.style_signature = signature
            self.setStyleSheet(f"QDialog#miniCompanion {{background:{'#fafafa' if light else '#000000' if owner._applied_theme == 'oled' else '#15151a'};}}"
                              f"QDialog#miniCompanion QLabel,QCheckBox {{color:{'#202020' if light else '#eeeeee'};}}"+
                              controls_qss(owner._applied_theme, owner.cfg.data.accent))
        body = (self.snapshot or {}).get("body", {})
        self.player.setEnabled(bool(body and ":ANIME:" in body.get("media", "")))
        if self.command:
            result = owner.controller.player_commands.result(self.command)
            self.notice.setText("Waiting for the active player…" if result["status"] in {"pending", "claimed"}
                               else "Player acknowledged." if result["status"] == "done" else result["error"])
            if result["status"] in {"done", "error"}:
                self.command = None
        self.title.setText(body.get("title") or "Waiting for a supported session")
        self.position.setText(("Chapter " if ":MANGA:" in body.get("media", "") else "Episode ")+body.get("unit", "")
                              if body else "Start watching or reading to see it here.")
        self.open.setEnabled(bool(body)); self.bookmark.setEnabled(bool(body))
        entry = present(owner, owner._current_payload or {})
        if body and ":MANGA:" in body["media"]:
            entry = (owner.controller.reading_state or {}).get("entry") or {}
        url = entry.get("cover") or entry.get("cover_url") or ""
        self.cover.clear()
        if url:
            image = owner._images.get(owner._cover_cache_path(url), 144, 216)
            if image.isNull():
                owner._request_library_poster(url)
            else:
                self.cover.setPixmap(image.scaled(self.cover.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def open_title(self):
        snapshot = self.snapshot
        if not snapshot or snapshot["generation"] != self.owner.controller._account_generation:
            return
        body = snapshot["body"]; key = MediaKey.parse(body["media"])
        self.owner.show(); self.owner.raise_()
        self.owner._open_anime({"anilist_id": key.anilist_id, "media_type": key.kind.value, "title": body["title"],
                               "episode" if key.kind.value == "ANIME" else "chapter": body["unit"]})

    def toggle_player(self):
        if not self.snapshot or self.command:
            return
        try:
            self.command = self.owner.controller.request_player_action("togglePause", self.snapshot["generation"])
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
