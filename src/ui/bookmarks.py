"""Private scene browser and editor with explicit, capability-honest restoration."""
import webbrowser
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QDialog, QFormLayout, QDialogButtonBox, QCheckBox, QDoubleSpinBox, QLabel)
from .workspace_widgets import AccountDialog
from .tasks import LatestTask
from .spoilers import policy
from ..core.bookmarks import Bookmarks, validate_bookmark
from ..core.private_store import PrivateStore
from ..core.media import MediaKey
from ..core.reading import safe_reading_url


class BookmarkEditor(QDialog):
    def __init__(self, parent, body):
        super().__init__(parent)
        self.original = body
        self.setWindowTitle("Private scene bookmark"); self.resize(540, 550)
        form = QFormLayout(self)
        self.title = QLineEdit(body.get("title", "")); self.title.setReadOnly(True)
        self.unit = QLineEdit(body.get("unit", "")); self.volume = QLineEdit(body.get("volume", ""))
        self.page = QLineEdit(body.get("page", "")); self.url = QLineEdit(body.get("url", ""))
        self.tags = QLineEdit(", ".join(body.get("tags", [])))
        self.note = QPlainTextEdit(body.get("note", ""))
        self.spoiler = QCheckBox("Contains spoilers"); self.spoiler.setChecked(body.get("spoiler", True))
        for label, widget in (("Title", self.title), ("Episode / exact chapter", self.unit), ("Volume", self.volume),
                              ("Reader page label (optional)", self.page), ("Source URL", self.url), ("Tags", self.tags)):
            form.addRow(label, widget)
        self.timed = QCheckBox("Save anime timestamp"); self.timed.setChecked(body.get("timestamp") is not None)
        self.timestamp = QDoubleSpinBox(); self.timestamp.setRange(0, 86400); self.timestamp.setSuffix(" seconds")
        self.timestamp.setValue(body.get("timestamp") or 0)
        is_anime = MediaKey.parse(body["media"]).kind.value == "ANIME"
        self.timed.setEnabled(is_anime); self.timestamp.setEnabled(is_anime)
        form.addRow(self.timed, self.timestamp); form.addRow(self.note); form.addRow(self.spoiler)
        self.notice = QLabel(); self.notice.setWordWrap(True); form.addRow(self.notice)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save); buttons.rejected.connect(self.reject); form.addRow(buttons)

    def save(self):
        try:
            self.value = validate_bookmark(dict(self.original, unit=self.unit.text(), volume=self.volume.text(),
                page=self.page.text(), url=self.url.text(), note=self.note.toPlainText(), tags=self.tags.text().split(","),
                timestamp=self.timestamp.value() if self.timed.isChecked() else None, spoiler=self.spoiler.isChecked()))
        except ValueError as exc:
            self.notice.setText(str(exc)); return
        self.accept()


class BookmarkDialog(AccountDialog):
    def __init__(self, owner, entry=None, identity=None):
        super().__init__(owner, "Scene Bookmarks")
        self.path = owner.controller.reading_tracker.path
        self.entry = entry
        self.requested = identity
        self.request = 0
        self.search = QLineEdit(); self.search.setPlaceholderText("Search titles, chapter labels and tags")
        self.body.addWidget(self.search)
        self.results = QListWidget(); self.body.addWidget(self.results, 1)
        self.preview = QLabel(); self.preview.setWordWrap(True); self.preview.setTextFormat(Qt.PlainText)
        self.body.addWidget(self.preview)
        self.revealed = set()
        row = QHBoxLayout()
        row.addWidget(self.button("New", self.create))
        row.addWidget(self.menu_button("Selected", [("Reveal note / edit", self.edit), ("Open saved source", self.restore),
            ("Restore timestamp in active player", self.seek), ("Delete", self.remove)]))
        row.addWidget(self.button("Close", self.accept)); self.body.addLayout(row)
        self.results.currentItemChanged.connect(self.preview_selected)
        self.results.itemActivated.connect(self.restore)
        self.search.textChanged.connect(self.load)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.writer = LatestTask(self); self.writer.completed.connect(self.written)
        self.command = None
        self.command_timer = QTimer(self); self.command_timer.setInterval(500); self.command_timer.timeout.connect(self.command_status)
        self.finished.connect(self.command_timer.stop)
        self.load()

    def service(self):
        return Bookmarks(PrivateStore(self.path, self.account))

    def load(self, *_):
        if not self.current_account():
            return
        self.request += 1
        query = self.search.text()
        media = MediaKey(self.entry.get("media_type") or "ANIME", self.entry["anilist_id"]).key if self.entry else ""
        self.task.submit(self.request, lambda: {"rows": self.service().records(media, query)})

    def loaded(self, request, result):
        if request != self.request or not self.current_account():
            return
        selected = self.requested or ((self.selected() or {}).get("identity"))
        self.requested = None
        self.results.clear()
        for row in result.get("rows", []):
            body = row["body"]
            position = f" · {body['timestamp']:g}s" if body.get("timestamp") is not None else ""
            item = QListWidgetItem(f"{body['title']} · {body['unit']}{position}")
            item.setData(Qt.UserRole, row); self.results.addItem(item)
            if row["identity"] == selected:
                self.results.setCurrentItem(item)
        self.notice.setText(result.get("error") or "Private, independent moments · newest 200 shown · progress is unchanged.")
        if self.results.currentRow() < 0 and self.results.count():
            self.results.setCurrentRow(0)

    def selected(self):
        item = self.results.currentItem()
        return item.data(Qt.UserRole) if item else None

    def preview_selected(self, *_):
        row = self.selected()
        if not row:
            self.preview.clear(); return
        body = row["body"]
        hidden = policy(self.owner).hides("bookmark", annotated=body.get("spoiler", True),
                                          revealed=row["identity"] in self.revealed)
        self.preview.setText("Spoiler note hidden · use Reveal note / edit." if hidden else body.get("note") or "No note.")

    def write(self, work):
        if self.current_account() and not self.writer.running:
            self.writer.submit(self.generation, work)

    def written(self, generation, result):
        if generation != self.owner.controller._account_generation:
            return
        if result and result.get("error"):
            self.notice.setText(result["error"])
        else:
            self.load()

    def create(self):
        if not self.current_account():
            return
        if self.entry:
            e = self.entry
            body = {"media": MediaKey(e.get("media_type") or "ANIME", e["anilist_id"]).key, "title": e["title"],
                    "unit": str(e.get("episode") or e.get("chapter") or ""), "url": e.get("url") or "",
                    "timestamp": e.get("current_time") if e.get("media_type", "ANIME") == "ANIME" else None}
        else:
            snapshot = self.owner.controller.bookmark_snapshot()
            if not snapshot:
                self.notice.setText("Open a title's Scene Bookmarks, or start a supported watching/reading session.")
                return
            body = snapshot["body"]
        dialog = BookmarkEditor(self, body)
        if dialog.exec() and self.current_account():
            value = dialog.value
            self.write(lambda: self.service().save(value))
        dialog.deleteLater()

    def edit(self):
        row = self.selected()
        if not row or not self.current_account():
            return
        self.revealed.add(row["identity"]); self.preview_selected()
        dialog = BookmarkEditor(self, row["body"])
        if dialog.exec() and self.current_account():
            value = dialog.value
            self.write(lambda: self.service().save(value, row["identity"], row["revision"]))
        dialog.deleteLater()

    def remove(self):
        row = self.selected()
        if row:
            self.write(lambda: self.service().store.delete("bookmarks", row["identity"], row["revision"]))

    def restore(self, *_):
        row = self.selected()
        if not row or not self.current_account():
            return
        body = row["body"]
        if safe_reading_url(body.get("url") or ""):
            webbrowser.open(body["url"])
            self.notice.setText("Opened the saved source. Timestamp/page restoration requires support from the active player or reader.")
        else:
            self.notice.setText("This bookmark has no supported saved source URL.")

    def seek(self):
        row = self.selected()
        if not row or not self.current_account() or self.command:
            return
        try:
            self.command = self.owner.controller.request_player_action("seekTo", self.generation, row["body"])
            self.notice.setText("Waiting for the matching player to acknowledge…")
            self.command_timer.start()
        except ValueError as exc:
            self.notice.setText(str(exc))

    def command_status(self):
        if not self.current_account():
            self.command_timer.stop(); return
        result = self.owner.controller.player_commands.result(self.command)
        if result["status"] in {"done", "error"}:
            self.notice.setText("Player confirmed the saved timestamp." if result["status"] == "done" else result["error"])
            self.command = None; self.command_timer.stop()
