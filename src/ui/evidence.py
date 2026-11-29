"""Source-backed private classification and adaptation notebook."""
import webbrowser
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QComboBox, QSpinBox,
                               QLineEdit, QPlainTextEdit, QListWidget, QListWidgetItem, QDialogButtonBox)
from .cinema import action
from .details import text
from .tasks import LatestTask
from ..core.evidence import Evidence, CLASSIFICATIONS, validate_span
from ..core.media import MediaKey
from ..core.media_identity import media_id
from ..core.reading import safe_reading_url


class SpanEditor(QDialog):
    def __init__(self, parent, row=None):
        super().__init__(parent)
        row = row or {}
        self.setWindowTitle("Cited episode evidence"); self.resize(540, 520)
        form = QFormLayout(self)
        self.kind = QComboBox(); self.kind.addItems(["classification", "adaptation"])
        self.kind.setCurrentText(row.get("kind") or "classification")
        self.first = QSpinBox(); self.last = QSpinBox()
        for widget, key in ((self.first, "first"), (self.last, "last")):
            widget.setRange(1, 100000); widget.setValue(row.get(key, 1))
        self.category = QComboBox(); self.category.addItems(CLASSIFICATIONS)
        self.category.setCurrentText(row.get("category") or "unknown")
        self.target = QLineEdit(row.get("target", "").rsplit(":", 1)[-1])
        self.start = QLineEdit(row.get("chapter_start", "")); self.end = QLineEdit(row.get("chapter_end", ""))
        self.source = QLineEdit(row.get("source", ""))
        self.note = QPlainTextEdit(row.get("note", "")); self.note.setMaximumHeight(90)
        for label, widget in (("Evidence type", self.kind), ("First episode", self.first), ("Last episode", self.last),
                              ("Classification", self.category), ("Reading AniList ID", self.target),
                              ("First adapted chapter", self.start), ("Last adapted chapter", self.end),
                              ("Evidence source URL", self.source), ("Source notes / uncertainty", self.note)):
            form.addRow(label, widget)
        self.notice = text("Record only what the linked source states. Decimal and special chapter labels are preserved.")
        form.addRow(self.notice)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.validate); buttons.rejected.connect(self.reject); form.addRow(buttons)
        self.kind.currentIndexChanged.connect(self.mode_changed); self.mode_changed()

    def mode_changed(self):
        adaptation = self.kind.currentText() == "adaptation"
        self.category.setEnabled(not adaptation)
        for widget in (self.target, self.start, self.end):
            widget.setEnabled(adaptation)

    def validate(self):
        try:
            row = {"kind": self.kind.currentText(), "first": self.first.value(), "last": self.last.value(),
                   "category": self.category.currentText(), "source": self.source.text().strip(),
                   "note": self.note.toPlainText()}
            if row["kind"] == "adaptation":
                row.update(target=MediaKey("MANGA", int(self.target.text())).key,
                           chapter_start=self.start.text(), chapter_end=self.end.text())
            self.result_span = validate_span(row)
        except (ValueError, TypeError) as exc:
            self.notice.setText(str(exc)); return
        self.accept()


class EvidenceDialog(QDialog):
    def __init__(self, owner, entry):
        super().__init__(owner)
        self.owner = owner; self.identity = media_id(entry)
        self.account = owner.controller.active_anilist_account; self.generation = owner.controller._account_generation
        self.path = owner.controller.reading_tracker.path
        self.rows = []; self.revision = None
        self.setWindowTitle("Episode evidence & adaptation map"); self.setObjectName("themeEditor"); self.resize(760, 620)
        body = QVBoxLayout(self)
        body.addWidget(text(entry.get("title") or "Episode evidence", "cardHeading"))
        body.addWidget(text("Private, user-cited source notebook · Classification and chapter coverage are unknown until sourced. "
                            "Conflicting claims remain visible. These notes never skip episodes or change watched progress."))
        self.filter = QComboBox(); self.filter.addItems(["All evidence", "classification", "adaptation"])
        self.filter.currentIndexChanged.connect(self.render); body.addWidget(self.filter)
        self.list = QListWidget(); self.list.setWordWrap(True); body.addWidget(self.list, 1)
        self.list.itemActivated.connect(lambda _: self.edit())
        row = QHBoxLayout()
        for label, slot in (("Add cited span", self.add), ("Edit", self.edit), ("Remove", self.remove),
                             ("Open source", self.open_source)):
            row.addWidget(action(label, slot))
        body.addLayout(row)
        row = QHBoxLayout(); row.addWidget(action("Open reading title", self.open_target))
        self.save_button = action("Save private evidence", self.save); self.save_button.setEnabled(False)
        row.addWidget(self.save_button); body.addLayout(row)
        self.notice = text("Loading…"); body.addWidget(self.notice)
        self.task = LatestTask(self); self.task.completed.connect(self.receive)
        self.task.submit("load", lambda: {"record": Evidence(self.path, self.account).load(self.identity)})
        self.timer = QTimer(self); self.timer.setInterval(500)
        self.timer.timeout.connect(self.check_account); self.timer.start()

    def check_account(self):
        valid = self.generation == self.owner.controller._account_generation
        if not valid:
            self.task.cancel_pending(); self.reject()
        return valid

    def render(self):
        self.list.clear()
        for index, row in enumerate(self.rows):
            if self.filter.currentIndex() and row["kind"] != self.filter.currentText():
                continue
            claim = (row["category"] if row["kind"] == "classification" else
                     f"{row['target']} · chapters {row['chapter_start']}–{row['chapter_end']}")
            item = QListWidgetItem(f"Episodes {row['first']}–{row['last']} · {claim}\n"
                                   f"User-cited · {row['source']}\n{row['note']}")
            item.setData(Qt.UserRole, index); self.list.addItem(item)

    def add(self):
        if self.revision is None or self.task.running or not self.check_account():
            return
        dialog = SpanEditor(self)
        if dialog.exec() and self.check_account():
            self.rows.append(dialog.result_span); self.render()
        dialog.deleteLater()

    def edit(self):
        item = self.list.currentItem()
        if not item or self.task.running or not self.check_account():
            return
        index = item.data(Qt.UserRole); dialog = SpanEditor(self, self.rows[index])
        if dialog.exec() and self.check_account():
            self.rows[index] = dialog.result_span; self.render()
        dialog.deleteLater()

    def remove(self):
        item = self.list.currentItem()
        if item and not self.task.running:
            self.rows.pop(item.data(Qt.UserRole)); self.render()

    def selected(self):
        item = self.list.currentItem()
        return self.rows[item.data(Qt.UserRole)] if item else {}

    def open_source(self):
        url = self.selected().get("source")
        if safe_reading_url(url):
            webbrowser.open(url)

    def open_target(self):
        target = self.selected().get("target")
        if target and self.check_account():
            key = MediaKey.parse(target)
            self.accept(); self.owner._open_anime({"anilist_id": key.anilist_id, "media_type": "MANGA"})

    def save(self):
        if self.task.running or self.revision is None or not self.check_account():
            return
        rows = [dict(r) for r in self.rows]; revision = self.revision
        self.save_button.setEnabled(False)
        self.task.submit("save", lambda: {"revision": Evidence(self.path, self.account).save(self.identity, rows, revision)})

    def receive(self, operation, result):
        if not self.check_account():
            return
        if result.get("error"):
            self.notice.setText(result["error"]); self.save_button.setEnabled(self.revision is not None); return
        if operation == "load":
            record = result["record"] or {}
            self.revision = record.get("revision", 0); self.rows = record.get("body", {}).get("spans", [])
            self.render()
        else:
            self.revision = result["revision"]
        self.notice.setText("No sourced coverage yet. Add a citation to record a claim." if not self.rows
                            else f"{len(self.rows)} user-cited spans · No continuation chapter is inferred from missing coverage.")
        self.save_button.setEnabled(True)
