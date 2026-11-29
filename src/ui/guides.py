"""Functional local Guide Studio: mixed-media ranges, revisions and portable sharing."""
import uuid
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit,
                               QComboBox, QCheckBox, QDialogButtonBox, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QFileDialog, QAbstractItemView)
from .cinema import Page, action
from .details import text
from .tasks import LatestTask
from ..core.guides import GuideStore, validate_guide, guide_progress
from ..core.media import MediaKey
from ..core.reading import ReadingLibrary


class GuideEntryDialog(QDialog):
    def __init__(self, owner, entry=None):
        super().__init__(owner)
        self.entry = entry or {}
        self.setWindowTitle("Guide entry"); self.setObjectName("themeEditor")
        form = QFormLayout(self)
        self.kind = QComboBox(); self.kind.addItems(["ANIME", "MANGA"])
        media = MediaKey.parse(entry["media"]) if entry else None
        if media:
            self.kind.setCurrentText(media.kind.value)
        self.identity = QLineEdit(str(media.anilist_id) if media else "")
        self.title = QLineEdit(self.entry.get("title", ""))
        self.section = QLineEdit(self.entry.get("section", ""))
        self.start = QLineEdit(self.entry.get("start", "")); self.end = QLineEdit(self.entry.get("end", ""))
        self.note = QPlainTextEdit(self.entry.get("note", "")); self.note.setMaximumHeight(100)
        self.optional = QCheckBox("Optional"); self.optional.setChecked(bool(self.entry.get("optional")))
        for label, widget in (("Media type", self.kind), ("AniList ID", self.identity), ("Title", self.title),
                              ("Section", self.section), ("First episode / chapter", self.start),
                              ("Last episode / chapter", self.end), ("Note", self.note), ("", self.optional)):
            form.addRow(label, widget)
        self.error = text("Leave both range fields blank for the whole title."); form.addRow(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.validate); buttons.rejected.connect(self.reject); form.addRow(buttons)

    def validate(self):
        try:
            row = {"id": self.entry.get("id") or uuid.uuid4().hex,
                   "media": MediaKey(self.kind.currentText(), int(self.identity.text())).key,
                   "title": self.title.text(), "section": self.section.text(), "start": self.start.text(),
                   "end": self.end.text(), "note": self.note.toPlainText(), "optional": self.optional.isChecked()}
            self.result_entry = validate_guide({"schema": 1, "title": "Validation", "entries": [row]})["entries"][0]
        except (ValueError, TypeError) as exc:
            self.error.setText(str(exc)); return
        self.accept()


class GuideStudio(Page):
    def __init__(self):
        super().__init__()
        self.generation = 0; self.identity = None; self.revision = 0; self.account = None
        self.guide = {}; self.overrides = {}; self.references = ([], []); self.writing = False
        self.body.addWidget(text("Guide Studio", "cinemaHeroTitle"))
        self.body.addWidget(text("Build your own watch-and-read route. Local guide progress never changes your AniList list.", "cinemaMuted"))
        row = QHBoxLayout()
        self.library = QComboBox(); row.addWidget(self.library, 1)
        row.addWidget(action("Open", self.open_selected, "ghost")); row.addWidget(action("New", self.new, "ghost"))
        row.addWidget(action("Import", self.import_guide, "ghost")); self.body.addLayout(row)
        row = QHBoxLayout()
        self.revisions = QComboBox(); row.addWidget(self.revisions, 1)
        row.addWidget(action("Load revision", self.load_revision)); self.body.addLayout(row)
        self.title = QLineEdit(); self.title.setPlaceholderText("Guide title"); self.body.addWidget(self.title)
        self.description = QPlainTextEdit(); self.description.setPlaceholderText("Guide description")
        self.description.setMaximumHeight(90); self.body.addWidget(self.description)
        self.source = QLineEdit(); self.source.setPlaceholderText("Optional source / attribution URL"); self.body.addWidget(self.source)
        self.list = QListWidget(); self.list.setWordWrap(True); self.list.setMinimumHeight(240)
        self.list.setDragDropMode(QAbstractItemView.InternalMove); self.body.addWidget(self.list, 1)
        self.list.itemDoubleClicked.connect(self.edit)
        row = QHBoxLayout()
        for label, slot in (("Add entry", self.add), ("Edit", self.edit), ("Remove", self.remove),
                            ("↑", lambda: self.move(-1)), ("↓", lambda: self.move(1))):
            row.addWidget(action(label, slot, "ghost"))
        self.body.addLayout(row)
        row = QHBoxLayout()
        for label, state in (("Auto progress", "auto"), ("Done", "done"), ("Skip in guide", "skip"), ("Not done", "undone")):
            row.addWidget(action(label, lambda checked=False, s=state: self.set_override(s), "ghost"))
        self.body.addLayout(row)
        row = QHBoxLayout()
        self.save_button = action("Save revision", self.save, "cinemaPrimary"); row.addWidget(self.save_button)
        row.addWidget(action("Fork", self.fork, "ghost")); row.addWidget(action("Export", self.export, "ghost"))
        row.addWidget(action("Open title", self.open_title, "ghost")); self.body.addLayout(row)
        self.notice = text(); self.body.addWidget(self.notice)
        self.task = LatestTask(self); self.task.completed.connect(self.receive)
        self.write_task = LatestTask(self); self.write_task.completed.connect(self.written)

    def context(self):
        owner = self.window()
        return owner.controller.reading_tracker.path, owner.controller.active_anilist_account, owner.controller._account_generation

    def invalidate(self):
        self.generation += 1; self.task.cancel_pending()
        self.library.clear(); self.new(); self.account = None

    def refresh(self):
        path, account, generation = self.context(); self.account = account
        self.generation += 1
        self.task.submit((self.generation, generation, "list"), lambda: {"guides": GuideStore(path, account).store.list("guides")})

    def new(self):
        self.generation += 1; self.task.cancel_pending()
        self.identity = uuid.uuid4().hex; self.revision = 0; self.guide = {}; self.overrides = {}
        self.title.clear(); self.description.clear(); self.source.clear(); self.list.clear()
        self.revisions.clear()
        self.notice.setText("New local guide · Add entries, then save a revision.")

    def collect(self):
        return validate_guide({"schema": 1, "title": self.title.text(), "description": self.description.toPlainText(),
                               "author": self.guide.get("author") or self.account or "",
                               "source": self.source.text(),
                               "entries": [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())],
                               **({"forked_from": self.guide["forked_from"]} if self.guide.get("forked_from") else {})})

    def open_selected(self):
        identity = self.library.currentData()
        if not identity:
            return
        path, account, generation = self.context()
        anime = [dict(e) for rows in self.window().controller.watchlog.anilist_sections().values() for e in rows]
        self.generation += 1
        def work():
            store = GuideStore(path, account).store
            return {"record": store.get("guides", identity), "identity": identity,
                    "progress": store.get("guide_progress", identity),
                    "reading": list(ReadingLibrary(path, account).all_entries()), "anime": anime}
        self.task.submit((self.generation, generation, "open"), work)

    def receive(self, token, result):
        if token[:2] != (self.generation, self.context()[2]):
            return
        if result.get("error"):
            self.notice.setText(result["error"]); return
        if token[2] == "list":
            selected = self.identity
            self.library.clear()
            for row in result["guides"]:
                self.library.addItem(f"{row['body']['title']} · r{row['revision']}", row["identity"])
            index = self.library.findData(selected)
            if index >= 0:
                self.library.setCurrentIndex(index)
            if not self.identity:
                self.new()
            if getattr(self, "_open_after_refresh", False):
                self._open_after_refresh = False
                self.open_selected()
            return
        if not result.get("record"):
            self.notice.setText("Guide no longer exists."); return
        self.identity = result["identity"]; self.revision = result["record"]["revision"]
        self.revisions.clear()
        for revision in range(self.revision, 0, -1):
            self.revisions.addItem(f"Revision {revision}", revision)
        self.guide = result["record"]["body"]
        self.overrides = (result.get("progress") or {}).get("body") or {}
        self.references = result["anime"], result["reading"]
        self.title.setText(self.guide["title"]); self.description.setPlainText(self.guide["description"])
        self.source.setText(self.guide["source"]); self.list.clear()
        for row in self.guide["entries"]:
            item = QListWidgetItem(); item.setData(Qt.UserRole, row); self.list.addItem(item)
        self.render_progress()

    def load_revision(self):
        revision = self.revisions.currentData()
        if not revision or not self.identity:
            return
        if revision == self.revision:
            self.open_selected(); return
        path, account, generation = self.context(); identity, current = self.identity, self.revision
        references, overrides = self.references, dict(self.overrides)
        self.generation += 1
        def work():
            row = GuideStore(path, account).store.get("guides_revisions", identity+":"+str(revision))
            if not row:
                raise ValueError("Revision is unavailable")
            return {"record": dict(row, revision=current), "identity": identity,
                    "progress": {"body": overrides}, "anime": references[0], "reading": references[1]}
        self.task.submit((self.generation, generation, "open"), work)

    def render_progress(self):
        try:
            guide = self.collect()
        except ValueError:
            guide = {"entries": [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]}
        progress = guide_progress(guide, *self.references, self.overrides)
        for i, row in enumerate(progress["rows"]):
            unit = f"{row['start']}–{row['end']}" if row["start"] else "Whole title"
            self.list.item(i).setText(f"{row['section'] + ' · ' if row['section'] else ''}{row['title']} · {unit}\n"
                                     f"{'Optional' if row['optional'] else 'Required'} · {row['state']}"+
                                     (" · manual guide override" if row["manual"] else "")+
                                     ("\n"+row["note"] if row["note"] else ""))
        next_title = progress["next"]["title"] if progress["next"] else "No required entries remaining"
        self.notice.setText(f"{progress['completed']}/{progress['required']} required entries completed · Next: {next_title}")

    def add(self):
        context = self.context()[2], self.generation
        dialog = GuideEntryDialog(self.window())
        if dialog.exec() and context == (self.context()[2], self.generation):
            item = QListWidgetItem(); item.setData(Qt.UserRole, dialog.result_entry); self.list.addItem(item)
            self.render_progress()
        dialog.deleteLater()

    def edit(self, *_):
        item = self.list.currentItem()
        if not item:
            return
        context = self.context()[2], self.generation
        dialog = GuideEntryDialog(self.window(), item.data(Qt.UserRole))
        if dialog.exec() and context == (self.context()[2], self.generation):
            item.setData(Qt.UserRole, dialog.result_entry); self.render_progress()
        dialog.deleteLater()

    def remove(self):
        row = self.list.currentRow()
        if row >= 0:
            self.list.takeItem(row); self.render_progress()

    def move(self, delta):
        row = self.list.currentRow()
        if 0 <= row+delta < self.list.count():
            item = self.list.takeItem(row); self.list.insertItem(row+delta, item); self.list.setCurrentRow(row+delta)

    def set_override(self, state):
        item = self.list.currentItem()
        if item:
            self.overrides[item.data(Qt.UserRole)["id"]] = state
            self.render_progress()

    def write(self, work):
        if self.writing:
            return
        self.writing = True; self.save_button.setEnabled(False)
        self.write_task.submit((self.generation, self.context()[2]), work)

    def save(self):
        try:
            guide = self.collect()
        except ValueError as exc:
            self.notice.setText(str(exc)); return
        path, account, generation = self.context()
        identity, revision, overrides = self.identity, self.revision, dict(self.overrides)
        def work():
            store = GuideStore(path, account)
            result = store.save(identity, guide, revision, progress=overrides)
            return {"revision": result, "message": "Guide revision saved locally."}
        self.write(work)

    def written(self, token, result):
        self.writing = False; self.save_button.setEnabled(True)
        if token != (self.generation, self.context()[2]):
            return
        if result.get("error"):
            self.notice.setText(result["error"]); return
        if result.get("revision"):
            self.revision = result["revision"]
        if result.get("identity"):
            self.identity = result["identity"]
            self._open_after_refresh = True
        self.notice.setText(result.get("message") or "Done.")
        self.refresh()

    def import_guide(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Import portable guide", "", "AniPresence guide (*.json)")
        if filename:
            path, account, _ = self.context()
            self.write(lambda: {"identity": GuideStore(path, account).import_file(filename), "message": "Guide imported as a new local fork."})

    def export(self):
        if not self.revision:
            self.notice.setText("Save a revision before exporting."); return
        filename, _ = QFileDialog.getSaveFileName(self, "Export saved guide", "guide.json", "JSON (*.json)")
        if filename:
            path, account, _ = self.context(); identity = self.identity
            def work():
                GuideStore(path, account).export_file(identity, filename)
                return {"message": "Saved guide exported. Private journal and account progress are excluded."}
            self.write(work)

    def fork(self):
        if not self.revision:
            self.notice.setText("Save a revision before forking."); return
        path, account, _ = self.context(); identity = self.identity
        self.write(lambda: {"identity": GuideStore(path, account).fork(identity), "message": "Local fork created."})

    def open_title(self):
        item = self.list.currentItem()
        if item:
            row = item.data(Qt.UserRole); media = MediaKey.parse(row["media"])
            self.window()._open_anime({"anilist_id": media.anilist_id, "media_type": media.kind.value, "title": row["title"]})
