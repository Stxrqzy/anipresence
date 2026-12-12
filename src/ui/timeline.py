"""Account-bound, on-demand episode timeline and private episode/arc feedback."""
from PySide6.QtCore import Qt, QTimer, QRectF, QSignalBlocker
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QWidget, QComboBox, QLineEdit, QCheckBox, QDoubleSpinBox,
                               QPushButton, QLabel, QGridLayout, QHBoxLayout, QListWidgetItem)

from .anime_list import OwnedList
from .dialogs import ReferenceDialog
from .tasks import LatestTask
from ..core.timeline import Timeline, segments, coverage
from ..core.private_store import PrivateStore
from ..core.media import MediaKey
from ..core.media_identity import media_id


def clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}:{seconds:02}"


class CoverageBar(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.data = {}
        self.setMinimumHeight(28)
        self.setAccessibleName("Measured watched intervals")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(128, 125, 150, 65))
        scale = self.width() / (self.data.get("duration") or 1)
        for start, end in self.data.get("intervals", []):
            painter.fillRect(QRectF(start*scale, 0, (end-start)*scale, self.height()),
                             QColor(self.window().owner.cfg.data.accent))


class TimelineDialog(ReferenceDialog):
    def __init__(self, owner, entry, arcs=()):
        super().__init__(owner, "Smart Episode Timeline", entry.get("title") or "Anime")
        self.resize(740, 680)
        ctrl = owner.controller
        self.generation, self.account = ctrl._account_generation, ctrl.active_anilist_account
        self.path, self.media = ctrl.private_path, MediaKey("ANIME", media_id(entry))
        self.loaded = None
        self.task = LatestTask(self)
        self.task.completed.connect(self.receive)
        self.guard = QTimer(self)
        self.guard.timeout.connect(self.check_account)
        self.guard.start(500)
        self.finished.connect(self.guard.stop)
        layout = QGridLayout()
        self.unit = QLineEdit(str(entry.get("episode") or 1))
        self.unit.setAccessibleName("Episode or special")
        self.unit.setMaxLength(80)
        self.cycles = QComboBox()
        self.cycles.setAccessibleName("Viewing cycle")
        self.load = QPushButton("Load")
        self.start = QPushButton("Start rewatch")
        self.select = QPushButton("Track this cycle")
        layout.addWidget(self.unit, 0, 0)
        layout.addWidget(self.cycles, 0, 1)
        layout.addWidget(self.load, 0, 2)
        layout.addWidget(self.start, 1, 0)
        layout.addWidget(self.select, 1, 1, 1, 2)
        self.body.addLayout(layout)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.PlainText)
        self.body.addWidget(self.info)
        self.bar = CoverageBar(self)
        self.body.addWidget(self.bar)
        self.rows = OwnedList()
        self.rows.setAccessibleName("Watched intervals, gaps, bookmarks and skips")
        self.body.addWidget(self.rows, 1)
        self.seek = QPushButton("Jump to selected time in active player")
        self.body.addWidget(self.seek)
        self.handoff = None
        self.session = dict(owner.cfg.data.companion_sessions.get(self.account.casefold()) or {})
        self.transfer = LatestTask(self)
        self.transfer.completed.connect(self.received_handoff)
        if self.session:
            tools = QHBoxLayout()
            self.handoff_buttons = {}
            for key, label in (("load", "Load handoff"), ("share", "Share position"),
                               ("resume", "Resume here"), ("clear", "Clear handoff")):
                button = QPushButton(label)
                button.clicked.connect(lambda _, op=key: self.handoff_action(op))
                button.setEnabled(key == "load")
                tools.addWidget(button)
                self.handoff_buttons[key] = button
            self.body.addLayout(tools)
            self.transfer_status = QLabel("Share only the anime ID, episode, time and duration with paired devices for 7 days.")
            self.transfer_status.setWordWrap(True)
            self.transfer_status.setTextFormat(Qt.PlainText)
            self.body.addWidget(self.transfer_status)
        owner.bridge.privacy_changed.connect(self.reject)
        self.target = QComboBox()
        self.target.addItem("Episode rating & favorite", None)
        for index, arc in enumerate(arcs):
            self.target.addItem(f"TMDB story arc {index+1}", str(arc["id"]))
        self.body.addWidget(self.target)
        feedback = QHBoxLayout()
        self.rated = QCheckBox("Rate")
        self.rating = QDoubleSpinBox()
        self.rating.setRange(0, 10)
        self.rating.setSingleStep(.5)
        self.rating.setSuffix(" / 10")
        self.favorite = QCheckBox("Favorite")
        self.save = QPushButton("Save privately")
        for widget in (self.rated, self.rating, self.favorite, self.save):
            feedback.addWidget(widget)
        self.body.addLayout(feedback)
        self.unit.textChanged.connect(self.invalidate)
        self.unit.returnPressed.connect(lambda: self.submit("load"))
        self.cycles.currentIndexChanged.connect(self.invalidate)
        self.target.currentIndexChanged.connect(lambda: self.submit("load"))
        self.load.clicked.connect(lambda: self.submit("load"))
        self.start.clicked.connect(lambda: self.submit("start"))
        self.select.clicked.connect(lambda: self.submit("select"))
        self.save.clicked.connect(lambda: self.submit("save"))
        self.seek.clicked.connect(self.jump)
        self.submit("load")

    def handoff_action(self, operation):
        if not self.check_account() or self.transfer.running:
            return
        ctrl = self.owner.controller
        session = self.owner.cfg.data.companion_sessions.get(self.account.casefold()) or {}
        if ctrl.privacy.active() or any(session.get(k) != self.session.get(k) for k in ("token", "url")):
            self.transfer_status.setText("Reopen the timeline outside Incognito with a connected account.")
            return
        payload = None
        if operation != "load":
            if not self.handoff:
                return
            if operation == "resume":
                point = self.handoff["position"]
                if not point or not self.loaded or (point["media"], point["unit"]) != (self.media.key, self.loaded[0]):
                    self.transfer_status.setText("Open the shared episode before resuming.")
                    return
                self.jump_to(point["timestamp"], point["duration"])
                return
            payload = {"version": self.handoff["version"], "position": None}
            if operation == "share":
                try:
                    if not self.loaded:
                        raise ValueError("Load the episode before sharing.")
                    payload["position"] = ctrl.handoff_position(self.generation, self.media.key, self.loaded[0])
                except ValueError as exc:
                    self.transfer_status.setText(str(exc))
                    return
        epoch, account, session = ctrl.privacy.epoch, self.account, self.session
        for button in self.handoff_buttons.values():
            button.setEnabled(False)
        self.transfer_status.setText("Contacting Companion…")

        def work():
            from .companion import companion_request
            from ..core.continuity import validate_response
            from ..core.privacy import outbound_context
            with outbound_context(ctrl.privacy, epoch, "cloud"):
                result = companion_request(session["url"], "continuity", session["token"], payload)
                return validate_response(result, account)
        self.transfer.submit(epoch, work)

    def received_handoff(self, epoch, result):
        if not self.check_account() or self.owner.controller.privacy.epoch != epoch:
            return
        self.handoff = None if result.get("error") else result
        point = result.get("position")
        for key, button in self.handoff_buttons.items():
            button.setEnabled(key == "load" or bool(self.handoff and (key == "share" or point)))
        self.transfer_status.setText(result.get("error") or (
            f"Shared · AniList #{point['media'].split(':')[-1]} · Episode {point['unit']} · {clock(point['timestamp'])}"
            if point else "No shared position. Sharing sends only the anime ID, episode, time and duration for 7 days."))

    def check_account(self):
        if self.generation != self.owner.controller._account_generation:
            self.task.cancel_pending()
            self.reject()
            return False
        return True

    def invalidate(self, *_):
        self.loaded = None
        self.save.setEnabled(False)
        self.seek.setEnabled(False)
        self.select.setEnabled(False)

    def submit(self, operation):
        if not self.check_account() or self.task.running:
            return
        unit, cycle = self.unit.text().strip(), self.cycles.currentData()
        if not unit:
            self.notice.setText("Enter an episode or special.")
            return
        arc = self.target.currentData()
        kind, target = ("arc", arc) if arc else ("episode", unit)
        if operation == "save" and self.loaded != (unit, cycle, arc):
            return
        rating = self.rating.value() if self.rated.isChecked() else None
        favorite, expected = self.favorite.isChecked(), getattr(self, "revision", 0)
        path, account, media = self.path, self.account, self.media
        controller = self.owner.controller
        epoch, generation = controller.privacy.epoch, self.generation
        self.invalidate()
        for widget in (self.unit, self.cycles, self.target, self.load, self.start):
            widget.setEnabled(False)
        self.notice.setText("Loading private timeline…")

        def work():
            store = PrivateStore(path, account)
            service = Timeline(store)
            with controller._history_lock:
                if controller._account_generation != generation or controller.privacy.epoch != epoch:
                    raise ValueError("Account or privacy changed")
                if operation == "start":
                    service.start_cycle(media)
                    controller._watch_progress.clear()
                    controller._last_recent_key = None
                elif operation == "select":
                    service.select_cycle(media, cycle)
                    controller._watch_progress.clear()
                    controller._last_recent_key = None
                elif operation == "save":
                    service.react(media, kind, target, rating, favorite, expected)
            cycles = service.cycles(media)
            selected = cycles["current"] if operation == "start" or not cycle else cycle
            body = service.episode(media, unit, selected) or {}
            with store.connect() as db:
                marks = [dict(timestamp=row[0]) for row in db.execute(
                    """SELECT json_extract(body,'$.timestamp') FROM documents
                       WHERE owner=? AND collection='bookmarks' AND json_extract(body,'$.media')=?
                       AND json_extract(body,'$.unit')=? ORDER BY updated DESC LIMIT 500""",
                    (store.owner, media.key, unit))]
            skips = []
            if (body and controller.cfg.data.aniskip_enabled and unit.isascii() and unit.isdecimal()
                    and len(unit) < 7 and not controller.privacy.active()):
                skips = controller.skip_service.get(media.anilist_id, int(unit), body["duration"])
            return dict(cycles=cycles, selected=selected, body=body, segments=segments(body, marks, skips),
                        reaction=service.reaction(media, kind, target) or {})

        self.task.submit((unit, arc, operation), work)

    def receive(self, token, result):
        if not self.check_account():
            return
        for widget in (self.unit, self.cycles, self.target, self.load, self.start):
            widget.setEnabled(True)
        if result.get("error"):
            self.notice.setText(result["error"])
            return
        unit, arc, operation = token
        cycles, selected = result["cycles"], result["selected"]
        with QSignalBlocker(self.cycles):
            self.cycles.clear()
            for i, row in enumerate(cycles["cycles"]):
                label = f"Rewatch {i}" if i else "First viewing"
                if row["id"] == cycles["current"]:
                    label += " · Tracking"
                self.cycles.addItem(label, row["id"])
            self.cycles.setCurrentIndex(self.cycles.findData(selected))
        self.select.setEnabled(selected != cycles["current"])
        self.loaded = unit, selected, arc
        body = result["body"]
        self.bar.data = body
        self.bar.update()
        self.info.setText((f"{coverage(body):.1%} unique coverage · {clock(body['elapsed'])} elapsed · "
                           f"{clock(body['duration'])} runtime" + (" · Interval limit reached" if body.get("truncated") else ""))
                          if body else "No measured intervals yet. Historical estimates do not establish coverage.")
        self.bar.setAccessibleDescription(self.info.text())
        self.rows.clear()
        for start, end, name in result["segments"]:
            item = QListWidgetItem(f"{clock(start)}" + (f" – {clock(end)}" if end != start else "") + f"   ·   {name}")
            item.setData(Qt.UserRole, start)
            self.rows.addItem(item)
        self.seek.setEnabled(bool(self.rows.count()))
        if self.rows.count():
            self.rows.setCurrentRow(0)
        reaction = result["reaction"].get("body", {})
        self.revision = result["reaction"].get("revision", 0)
        self.rating.setValue(reaction.get("rating") or 0)
        self.rated.setChecked(reaction.get("rating") is not None)
        self.favorite.setChecked(reaction.get("favorite", False))
        self.save.setEnabled(True)
        self.notice.setText("Saved privately." if operation == "save" else
                            "Rewatches are local. Only the first viewing can advance AniList.")

    def jump(self):
        if not self.loaded or not self.check_account() or not self.rows.currentItem():
            return
        self.jump_to(self.rows.currentItem().data(Qt.UserRole), self.bar.data["duration"])

    def jump_to(self, timestamp, duration):
        ctrl = self.owner.controller
        snapshot = ctrl.bookmark_snapshot()
        if (not snapshot or snapshot["body"]["media"] != self.media.key
                or snapshot["body"]["unit"] != self.loaded[0]):
            self.notice.setText("Play this episode in the browser before jumping.")
            return
        try:
            ctrl.request_player_action("seekTo", self.generation,
                dict(snapshot["body"], timestamp=timestamp, duration=duration))
            self.notice.setText("Jump requested. Waiting for the player.")
        except ValueError as exc:
            self.notice.setText(str(exc))
