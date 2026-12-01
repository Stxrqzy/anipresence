"""Private unit-level notes, ratings and playback bookmarks."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLineEdit, QPlainTextEdit,
                               QDoubleSpinBox, QCheckBox)
from .cinema import action
from .details import text
from .tasks import LatestTask
from ..core.journal import Journal
from ..core.media import MediaKey
from ..core.media_identity import media_id


class JournalDialog(QDialog):
    def __init__(self, owner, entry):
        super().__init__(owner)
        self.owner = owner; self.account = owner.controller.active_anilist_account
        self.account_generation = owner.controller._account_generation
        self.identity = MediaKey(entry.get("media_type") or "ANIME", media_id(entry))
        self.path = owner.controller.reading_tracker.path
        self.generation = 0; self.revision = 0; self.loaded_unit = None
        self.setWindowTitle("Private journal"); self.setObjectName("themeEditor"); self.resize(640, 560)
        body = QVBoxLayout(self)
        body.addWidget(text(entry.get("title") or "Journal", "cardHeading"))
        body.addWidget(text("Private to this account and device · Notes and ratings are not uploaded."))
        row = QHBoxLayout()
        self.unit = QLineEdit(str(entry.get("episode") or entry.get("chapter") or ""))
        self.unit.setPlaceholderText("Episode / chapter; blank for the whole title"); self.unit.setMaxLength(80)
        row.addWidget(self.unit, 1); row.addWidget(action("Load entry", self.load)); body.addLayout(row)
        self.note = QPlainTextEdit(); self.note.setPlaceholderText("Your thoughts…"); body.addWidget(self.note, 1)
        self.reveal = action("Reveal spoiler note", self.reveal_note); self.reveal.hide(); body.addWidget(self.reveal)
        self.unrevealed = False
        self.tags = QLineEdit(); self.tags.setPlaceholderText("Tags, separated by commas"); body.addWidget(self.tags)
        row = QHBoxLayout()
        self.rated = QCheckBox("Personal rating"); self.rating = QDoubleSpinBox()
        self.rating.setRange(0, 10); self.rating.setSingleStep(.5)
        row.addWidget(self.rated); row.addWidget(self.rating)
        self.bookmarked = QCheckBox("Timestamp (seconds)"); self.bookmark = QDoubleSpinBox()
        self.bookmark.setRange(0, 86400); self.bookmark.setValue(float(entry.get("current_time") or 0))
        row.addWidget(self.bookmarked); row.addWidget(self.bookmark); body.addLayout(row)
        self.spoiler = QCheckBox("This note contains spoilers"); self.spoiler.setChecked(True); body.addWidget(self.spoiler)
        self.notice = text(); body.addWidget(self.notice)
        self.save_button = action("Save private entry", self.save, "cinemaPrimary"); body.addWidget(self.save_button)
        self.task = LatestTask(self); self.task.completed.connect(self.receive)
        self.timer = QTimer(self); self.timer.setInterval(500)
        self.timer.timeout.connect(self.check_account); self.timer.start()
        self.unit.textChanged.connect(lambda _: self.save_button.setEnabled(
            self.unit.text().strip() == self.loaded_unit and not self.unrevealed))
        self.load()

    def check_account(self):
        if self.owner.controller._account_generation != self.account_generation:
            self.generation += 1; self.task.cancel_pending(); self.reject()

    def load(self):
        if self.task.running:
            return
        self.generation += 1; unit = self.unit.text().strip()
        self.save_button.setEnabled(False)
        self.task.submit((self.generation, "load", unit),
                         lambda: {"record": Journal(self.path, self.account).get(self.identity, unit)})

    def save(self):
        self.check_account()
        if (self.task.running or self.unrevealed or self.owner.controller._account_generation != self.account_generation
                or self.unit.text().strip() != self.loaded_unit):
            return
        values = (self.identity, self.loaded_unit, self.note.toPlainText(), self.tags.text().split(","),
                  self.rating.value() if self.rated.isChecked() else None,
                  self.bookmark.value() if self.bookmarked.isChecked() else None, self.spoiler.isChecked(), self.revision)
        self.save_button.setEnabled(False)
        self.task.submit((self.generation, "save", self.loaded_unit),
                         lambda: {"revision": Journal(self.path, self.account).save(*values)})

    def receive(self, token, result):
        if token[0] != self.generation or self.owner.controller._account_generation != self.account_generation:
            return
        if result.get("error"):
            self.notice.setText(result["error"]); self.save_button.setEnabled(True); return
        if token[1] == "load":
            record = result["record"] or {}; body = record.get("body") or {}
            self.revision = record.get("revision", 0); self.loaded_unit = token[2]
            self.note.setPlainText(body.get("note") or ""); self.tags.setText(", ".join(body.get("tags") or []))
            self.rated.setChecked(body.get("rating") is not None); self.rating.setValue(body.get("rating") or 0)
            self.bookmarked.setChecked(body.get("bookmark") is not None); self.bookmark.setValue(body.get("bookmark") or 0)
            self.spoiler.setChecked(body.get("spoiler", True)); self.notice.setText("Private entry loaded.")
            from .spoilers import policy
            self.unrevealed = bool(record and policy(self.owner).hides("journal", annotated=body.get("spoiler", True)))
            self.note.setVisible(not self.unrevealed); self.tags.setVisible(not self.unrevealed)
            self.reveal.setVisible(self.unrevealed)
        else:
            self.revision = result["revision"]; self.notice.setText("Saved privately.")
        self.save_button.setEnabled(self.unit.text().strip() == self.loaded_unit and not self.unrevealed)

    def reveal_note(self):
        self.unrevealed = False; self.note.show(); self.tags.show(); self.reveal.hide()
        self.save_button.setEnabled(self.unit.text().strip() == self.loaded_unit)
