"""Shared bounded arc navigator for every details layout."""
import json
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton,
                               QLabel, QTreeWidget, QTreeWidgetItem, QPlainTextEdit,
                               QDialogButtonBox, QFileDialog, QTreeWidgetItemIterator)
from .tasks import LatestTask
from .workspace_widgets import AccountDialog
from ..core.arcs import ArcRepository, groups, progress
from ..core.media_identity import media_id
from ..core.private_store import account_key


class ArcNavigator(QWidget):
    def __init__(self, details):
        super().__init__()
        self.details = details
        self.document = None; self.key = None; self.rows = []; self.state = {}
        body = QVBoxLayout(self); body.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.mode = QComboBox(); self.mode.addItems(["Episode list", "Arcs & sagas"])
        self.mode.currentIndexChanged.connect(self.changed)
        row.addWidget(self.mode)
        self.edit = QPushButton("Correct arc metadata…"); self.edit.clicked.connect(self.correct)
        row.addWidget(self.edit); row.addStretch()
        body.addLayout(row)
        self.notice = QLabel(); self.notice.setWordWrap(True); self.notice.setTextFormat(Qt.PlainText)
        body.addWidget(self.notice)
        self.tree = QTreeWidget(); self.tree.setHeaderLabels(["Series / saga / arc", "Episodes", "Watched"])
        self.tree.setMaximumHeight(270); self.tree.setMinimumHeight(130)
        self.tree.setAccessibleName("Arc hierarchy; select an arc to browse its episodes")
        self.tree.itemSelectionChanged.connect(self.selected)
        body.addWidget(self.tree)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        from .details import Artwork
        self.art = Artwork(); self.art.setFixedSize(160, 90); self.art.hide()
        body.addWidget(self.art)
        self._tree_key = None
        self.tree.hide()

    def refresh(self):
        w = self.details.window()
        identity = media_id(self.details.entry)
        key = (w.controller._account_generation, identity)
        self.state = self.details.episode_state()
        if key == self.key:
            self.render(); return
        self.key = key; self.document = None; self.rows = []
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(int(w.cfg.data.episode_views.get(account_key(w.controller.active_anilist_account)) == "grouped"))
        self.mode.blockSignals(False)
        self.edit.setEnabled(bool(identity))
        self.tree.clear()
        self.notice.setText("Loading local arc metadata…" if identity else "Match an AniList title to use arc organization.")
        self.details._arc_numbers = None
        if identity:
            path, account = w.controller.reading_tracker.path, w.controller.active_anilist_account
            self.task.submit(key, lambda: {"document": ArcRepository(path, account).get(identity)})

    def loaded(self, key, result):
        if key != self.key or key[0] != self.details.window().controller._account_generation:
            return
        self.document = result.get("document")
        self.render()
        if result.get("error"):
            self.notice.setText("Arc metadata could not be loaded. Episode list remains available.")

    def changed(self):
        w = self.details.window()
        prefs = dict(w.cfg.data.episode_views)
        prefs[account_key(w.controller.active_anilist_account)] = "grouped" if self.mode.currentIndex() else "list"
        w.cfg.set(episode_views=prefs)
        self.render()

    def render(self):
        d = self.details; w = d.window()
        if self.document and not (d.entry.get("episodes") or d.entry.get("episodes_total")):
            coverage = max((end for arc in self.document["arcs"] for _, end in arc["ranges"]), default=0)
            d.episode_count = max(d.episode_count, coverage)
        expanded, selected_id = set(), None
        same = self._tree_key == self.key and self.tree.topLevelItemCount() > 0
        if same:
            iterator = QTreeWidgetItemIterator(self.tree)
            while iterator.value():
                item = iterator.value()
                if item.isExpanded(): expanded.add(item.data(0, Qt.UserRole))
                if item.isSelected(): selected_id = item.data(0, Qt.UserRole)
                iterator += 1
        self._tree_key = self.key
        self.tree.blockSignals(True); self.tree.clear()
        grouped = bool(self.mode.currentIndex() and self.document)
        self.tree.setVisible(grouped)
        self.art.hide()
        self.notice.setText(("Arc metadata · "+self.document["source"]["attribution"]+" · "+self.document["source"]["license"])
                           if self.document else "No verified arc metadata for this entry. Showing the episode list.")
        self.notice.setToolTip(json.dumps(self.document["source"], ensure_ascii=False, indent=2) if self.document else "")
        d._arc_numbers = None
        if grouped:
            from .spoilers import policy
            shield = policy(w)
            protected = shield.level != "off" and w.cfg.data.spoiler_arc_names and not d.spoiler_reveal.isChecked()
            self.rows = groups(self.document, d.episode_count)
            root = QTreeWidgetItem(self.tree, [d.entry.get("title") or "Series"])
            root.setData(0, Qt.UserRole, "series")
            sagas = {}
            target = max(1, int(d.entry.get("episode") or self.state.get("progress", 0)+1))
            active = next((row["id"] for row in self.rows if target in row["episodes"]), None)
            chosen = None
            for index, row in enumerate(self.rows):
                numbers = row["episodes"]
                hidden = protected and numbers[0] > self.state.get("progress", 0)
                saga = row["saga"]
                if saga not in sagas:
                    saga_numbers = [n for r in self.rows if r["saga"] == saga for n in r["episodes"]]
                    hide_saga = protected and min(saga_numbers) > self.state.get("progress", 0)
                    sagas[saga] = QTreeWidgetItem(root, [f"Saga {len(sagas)+1}" if hide_saga else saga])
                    sagas[saga].setData(0, Qt.UserRole, "saga:"+saga)
                    if same: sagas[saga].setExpanded("saga:"+saga in expanded)
                item = QTreeWidgetItem(sagas[saga], [
                    f"Arc {index+1}" if hidden and row["id"] != "unclassified" else row["name"],
                    ", ".join(f"{a}–{b}" if a != b else str(a) for a,b in row["ranges"]) or str(len(numbers)),
                    f"{progress(numbers, self.state)}/{len(numbers)}"])
                item.setData(0, Qt.UserRole, row["id"])
                if row["id"] == active:
                    item.setText(0, item.text(0)+" · Current")
                    if not same: sagas[saga].setExpanded(True)
                if row["id"] == (selected_id or active):
                    chosen = item
            root.setExpanded("series" in expanded if same else True)
            self.tree.resizeColumnToContents(0)
            if chosen:
                self.tree.setCurrentItem(chosen)
                d._arc_numbers = next(row["episodes"] for row in self.rows if row["id"] == chosen.data(0, Qt.UserRole))
        self.tree.blockSignals(False)
        self.repage()

    def selected(self):
        items = self.tree.selectedItems()
        identity = items[0].data(0, Qt.UserRole) if items else None
        row = next((r for r in self.rows if r["id"] == identity), None)
        if row:
            self.details._arc_numbers = row["episodes"]
            self.repage()

    def repage(self):
        d = self.details
        numbers = d._arc_numbers if d._arc_numbers is not None else list(range(1, d.episode_count+1))
        target = int(d.entry.get("episode") or self.state.get("progress", 0)+1)
        d.ranges.blockSignals(True); d.ranges.clear()
        for offset in range(0, len(numbers), 12):
            chunk = numbers[offset:offset+12]
            d.ranges.addItem(f"{chunk[0]}–{chunk[-1]}", chunk[0])
            if target in chunk:
                d.ranges.setCurrentIndex(d.ranges.count()-1)
        d.ranges.blockSignals(False)
        d.ranges.setVisible(len(numbers) > 12)
        d.render_episodes()
        self.refresh_artwork()

    def refresh_artwork(self):
        d = self.details
        if d._arc_numbers is None or not d._arc_numbers:
            self.art.hide(); return
        from .spoilers import policy
        number = d._arc_numbers[0]
        reference = dict(d.entry, episode=number, progress=self.state.get("progress", 0))
        hidden = policy(d.window()).hides("episode_art", reference, revealed=d.spoiler_reveal.isChecked())
        if hidden:
            self.art.hide(); self.art.url = ""; return
        row = d.window()._artwork.enrich(reference, episode=True, priority=1)
        self.art.url = row.get("episode_art") or ""
        self.art.setToolTip(f"Arc preview · episode {number} artwork · TMDB")
        self.art.setVisible(bool(self.art.url)); self.art.update()

    def correct(self):
        dialog = ArcEditor(self.details.window(), self.key[1], self.document)
        if dialog.exec():
            self.key = None; self.refresh()
        dialog.deleteLater()


class ArcEditor(AccountDialog):
    def __init__(self, owner, identity, document):
        super().__init__(owner, "Arc metadata · local correction")
        self.identity = identity
        self.notice.setText("Account-only JSON correction. Ranges are inclusive AniList-entry episode numbers; use multiple ranges for discontinuous arcs. Changes never alter watched progress.")
        self.editor = QPlainTextEdit()
        initial = document or {"schema": 1, "anilist_id": identity, "numbering": "anilist-entry",
            "source": {"url": "local:manual", "license": "User-provided", "attribution": "Local correction", "accessed": __import__("datetime").date.today().isoformat()},
            "arcs": [{"id": "arc-1", "saga": "Story arcs", "name": "Arc name", "ranges": [[1, 12]]}]}
        self.editor.setPlainText(json.dumps(initial, indent=2, ensure_ascii=False))
        self.body.addWidget(self.editor, 1)
        row = QHBoxLayout()
        for label, slot in (("Import JSON", self.import_json), ("Export JSON", self.export_json), ("Reset to bundled", self.reset)):
            button = QPushButton(label); button.clicked.connect(slot); row.addWidget(button)
        self.body.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save); buttons.rejected.connect(self.reject); self.body.addWidget(buttons)

    def repository(self):
        return ArcRepository(self.owner.controller.reading_tracker.path, self.account)

    def save(self):
        if not self.current_account(): return
        try:
            self.repository().save(self.identity, json.loads(self.editor.toPlainText()))
        except (ValueError, OSError) as exc:
            self.notice.setText(str(exc)); return
        self.accept()

    def reset(self):
        if self.current_account():
            self.repository().reset(self.identity); self.accept()

    def import_json(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import arc metadata", "", "JSON (*.json)")
        if path:
            from pathlib import Path
            try:
                if Path(path).stat().st_size > 200000: raise ValueError("Metadata exceeds 200 KB")
                self.editor.setPlainText(Path(path).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc: self.notice.setText(str(exc))

    def export_json(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export arc metadata", "arcs.json", "JSON (*.json)")
        if path:
            from pathlib import Path
            try: Path(path).write_text(self.editor.toPlainText(), encoding="utf-8")
            except OSError as exc: self.notice.setText(str(exc))
