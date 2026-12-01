"""Virtualized multi-select library editor with durable, reviewed remote batches."""
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QSize, QRectF, QTimer
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QInputDialog, QListView,
    QMessageBox, QStackedWidget, QStyledItemDelegate, QStyle, QTableView, QLineEdit)

from .workspace_widgets import AccountDialog
from .tasks import LatestTask
from .poster import draw_filled_pixmap
from .details import artwork_placeholder
from ..core.private_store import PrivateStore
from ..core.reading import ReadingLibrary
from ..core.organization import Organization, library_snapshot
from ..core.library_editor import LibraryEditor


class LibraryModel(QAbstractTableModel):
    columns = (("title", "Title"), ("media_type", "Media"), ("status", "Status"), ("progress", "Progress"),
               ("score", "Score"), ("favorite", "Favorite"), ("priority", "Priority"), ("local_tags", "Local tags"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.entries)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self.entries):
            return None
        entry = self.entries[index.row()]
        if role == Qt.UserRole:
            return entry
        if role == Qt.DisplayRole:
            value = entry.get(self.columns[index.column()][0])
            if isinstance(value, list):
                return ", ".join(value)
            if type(value) is bool:
                return "Yes" if value else "No"
            if type(value) is float and value.is_integer():
                return str(int(value))
            return str(value) if value is not None else "—"
        if role == Qt.ToolTipRole:
            return entry.get("title", "")

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.columns[section][1]
        return super().headerData(section, orientation, role)

    def replace(self, entries):
        self.beginResetModel(); self.entries = entries; self.endResetModel()


class LibraryViewDelegate(QStyledItemDelegate):
    def __init__(self, dialog):
        super().__init__(dialog.cards); self.dialog = dialog

    def sizeHint(self, option, index):
        return {"Poster grid": QSize(170, 270), "Compact grid": QSize(125, 195),
                "Landscape cards": QSize(300, 145), "Detailed list": QSize(450, 92)}[self.dialog.mode.currentText()]

    def paint(self, painter, option, index):
        entry, owner = index.data(Qt.UserRole), self.dialog.owner
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        rect = QRectF(option.rect).adjusted(5, 5, -5, -5)
        light = owner._applied_theme == "light"
        selected = bool(option.state & QStyle.State_Selected)
        painter.setPen(Qt.NoPen); painter.setBrush(QColor(owner.cfg.data.accent if selected else "#ededed" if light else "#202020"))
        painter.drawRoundedRect(rect, 12, 12)
        poster = self.dialog.mode.currentIndex() < 2
        art = QRectF(rect.left()+8, rect.top()+8, rect.width()-16 if poster else 65,
                     rect.height()-70 if poster else rect.height()-16)
        artwork_placeholder(painter, art, light)
        url = entry.get("cover") or ""
        if url:
            dpr = painter.device().devicePixelRatioF()
            image = owner._images.get(owner._cover_cache_path(url), int(art.width()*dpr), int(art.height()*dpr))
            if image.isNull():
                owner._request_library_poster(url)
            else:
                draw_filled_pixmap(painter, art, image, 8)
        x, y = (rect.left()+8, art.bottom()+5) if poster else (art.right()+12, rect.top()+16)
        width = max(1, int(rect.right()-x-8))
        painter.setPen(QColor("white" if selected else "#202020" if light else "#eeeeee"))
        painter.drawText(QRectF(x, y, width, 24), Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(entry.get("title", ""), Qt.ElideRight, width))
        detail = f"{entry.get('status', '')} · {entry.get('progress') or 0:g}/{entry.get('total') or '?'}"
        if entry.get("favorite"):
            detail = "★ "+detail
        if entry.get("priority"):
            detail += f" · Priority {entry['priority']}"
        painter.drawText(QRectF(x, y+25, width, 22), Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(detail, Qt.ElideRight, width))
        if option.state & QStyle.State_HasFocus:
            painter.setPen(QPen(QColor("white" if selected else owner.cfg.data.accent), 2))
            painter.setBrush(Qt.NoBrush); painter.drawRoundedRect(rect, 12, 12)
        painter.restore()


class LibraryEditorDialog(AccountDialog):
    def __init__(self, owner):
        super().__init__(owner, "Advanced library editor")
        self.path = owner.controller.reading_tracker.path
        self.entries = []; self.load_id = 0; self.undo_id = None; self.last_batch = None
        row = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search titles or local tags")
        self.kind = QComboBox(); self.kind.addItems(["Combined", "ANIME", "MANGA"])
        self.status = QComboBox(); self.status.addItems(["All statuses", "CURRENT", "PLANNING", "COMPLETED", "PAUSED", "DROPPED", "REPEATING"])
        row.addWidget(self.search, 1); row.addWidget(self.kind); row.addWidget(self.status); self.body.addLayout(row)
        row = QHBoxLayout()
        self.mode = QComboBox(); self.mode.addItems(["Poster grid", "Compact grid", "Landscape cards", "Detailed list", "Table"])
        self.mode.setCurrentText("Table")
        self.sort = QComboBox()
        for label, field in (("Title A–Z", "title"), ("Highest score", "score"), ("Priority", "priority"),
                              ("Last activity", "last_activity"), ("Completion", "completion"), ("Remaining time", "remaining_minutes")):
            self.sort.addItem(label, field)
        self.saved = QComboBox(); self.saved.addItem("Saved filters")
        row.addWidget(self.mode, 1); row.addWidget(self.sort, 1); self.body.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(self.saved, 1)
        row.addWidget(self.button("Save filter", self.save_filter)); self.body.addLayout(row)
        self.model = LibraryModel(self)
        self.views = QStackedWidget()
        self.table = QTableView(); self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 260)
        self.cards = QListView(); self.cards.setModel(self.model)
        self.cards.setItemDelegate(LibraryViewDelegate(self)); self.cards.setUniformItemSizes(True)
        self.cards.setResizeMode(QListView.Adjust); self.cards.setMovement(QListView.Static)
        self.cards.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        for view in (self.cards, self.table):
            view.setSelectionMode(QAbstractItemView.ExtendedSelection)
            view.selectionModel().selectionChanged.connect(self.selection_changed)
            self.views.addWidget(view)
        self.body.addWidget(self.views, 1)
        owner._images.ready.connect(self.cards.viewport().update)
        row = QHBoxLayout()
        self.action = QComboBox()
        self.action.addItems(["Set status", "Set personal score", "Set local tags", "Set priority", "Favorite",
                             "Unfavorite", "Assign collection", "Remove from AniList"])
        row.addWidget(self.action, 1)
        row.addWidget(self.button("Apply to selected", self.apply))
        row.addWidget(self.button("Select all shown", lambda: self.views.currentWidget().selectAll()))
        self.body.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(self.menu_button("Batch history", [("Undo local batch", self.undo_local),
            ("Undo remote batch", self.undo_remote), ("Pending changes", self.pending)]))
        row.addStretch(); row.addWidget(self.button("Refresh", self.load)); row.addWidget(self.button("Close", self.accept))
        self.body.addLayout(row)
        for label, widget in (("Media type", self.kind), ("Status", self.status), ("Display", self.mode),
                              ("Sort", self.sort), ("Saved filters", self.saved), ("Bulk action", self.action)):
            widget.setAccessibleName(label)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.writer = LatestTask(self); self.writer.completed.connect(self.written)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(150)
        self.timer.timeout.connect(self.render)
        self.search.textChanged.connect(lambda: self.timer.start())
        for widget in (self.kind, self.status, self.sort):
            widget.currentIndexChanged.connect(self.render)
        self.mode.currentTextChanged.connect(self.change_mode)
        self.saved.activated.connect(self.restore_filter)
        owner.bridge.library_batch.connect(self.batch_result)
        owner.bridge.library_loaded.connect(lambda *_: QTimer.singleShot(0, self.load) if self.isVisible() else None)
        self.change_mode(); self.load()

    def service(self):
        return LibraryEditor(PrivateStore(self.path, self.account), self.account)

    def load(self):
        if not self.current_account():
            return
        self.load_id += 1
        anime = [dict(e) for e in self.owner._library_modern.entries]
        hide = self.owner.cfg.data.hide_adult_content
        def work():
            store = self.service().store
            reading = list(ReadingLibrary(self.path, self.account).all_entries())
            organization = Organization(store)
            rows = library_snapshot(anime, reading, organization.mapping("library_meta"))
            return {"entries": [e for e in rows if not (hide and e.get("is_adult"))],
                    "filters": organization.documents("library_filters")}
        self.task.submit(self.load_id, work)

    def loaded(self, token, result):
        if token != self.load_id or not self.current_account():
            return
        if result.get("error"):
            self.notice.setText(result["error"]); return
        self.entries = result["entries"]
        self.saved.clear(); self.saved.addItem("Saved filters")
        for row in result["filters"]:
            self.saved.addItem(row["identity"], row["body"])
        self.render()

    def render(self, *_):
        query = self.search.text().casefold().strip()
        rows = [e for e in self.entries if (self.kind.currentIndex() == 0 or e["media_type"] == self.kind.currentText())
                and (self.status.currentIndex() == 0 or e["status"] == self.status.currentText())
                and query in (e["title"]+" "+" ".join(e.get("local_tags") or [])).casefold()]
        field = self.sort.currentData()
        present = [e for e in rows if e.get(field) is not None]
        missing = [e for e in rows if e.get(field) is None]
        present.sort(key=lambda e: e[field].casefold() if field == "title" else e[field], reverse=field != "title")
        self.model.replace(present+missing)
        self.selection_changed()

    def selection_changed(self, *_):
        self.notice.setText(f"{len(self.selected())} selected · {self.model.rowCount()} shown · Ctrl/Shift selects multiple titles. "
                           "Tags, favorites and priorities are local; status and score changes sync to AniList.")

    def selected(self):
        view = self.views.currentWidget()
        rows = sorted({index.row() for index in view.selectionModel().selectedIndexes()})
        return [self.model.entries[row] for row in rows]

    def change_mode(self, *_):
        self.views.setCurrentWidget(self.table if self.mode.currentText() == "Table" else self.cards)
        if self.mode.currentText() != "Table":
            self.cards.setViewMode(QListView.ListMode if self.mode.currentText() == "Detailed list" else QListView.IconMode)
            self.cards.setWrapping(self.mode.currentText() != "Detailed list")
            self.cards.doItemsLayout()

    def write(self, work):
        if not self.current_account() or self.writer.running:
            return
        self.notice.setText("Saving batch…")
        self.writer.submit(self.generation, work)

    def written(self, generation, result):
        if generation != self.owner.controller._account_generation:
            return
        if result.get("error"):
            self.notice.setText(result["error"]); return
        if result.get("undo"):
            self.undo_id = result["undo"]
        if result.get("batch"):
            self.last_batch = result["batch"]
            self.owner.controller.retry_library_mutations()
        self.load()

    def apply(self):
        entries = self.selected()
        if not entries or not self.current_account():
            return
        action = self.action.currentText()
        changes = None
        if action == "Set status":
            value, ok = QInputDialog.getItem(self, "List status", f"Status for {len(entries)} titles",
                ["CURRENT", "PLANNING", "COMPLETED", "PAUSED", "DROPPED", "REPEATING"], editable=False)
            if ok: changes = {"status": value}
        elif action == "Set personal score":
            value, ok = QInputDialog.getInt(self, "Personal score", "AniList score (0–100)", 0, 0, 100)
            if ok: changes = {"score": value}
        elif action == "Remove from AniList":
            if QMessageBox.question(self, "Remove selected titles?",
                f"Remove {len(entries)} selected titles from AniList? Recorded local activity is retained. "
                "Remote removal has no automatic Undo.") == QMessageBox.Yes:
                changes = {"remove": True}
        elif action == "Assign collection":
            self.assign_collection(entries); return
        else:
            if action == "Set local tags":
                value, ok = QInputDialog.getText(self, "Local tags", "Replace tags with comma-separated names (blank clears)")
                if not ok: return
                changes = {"local_tags": [tag.strip() for tag in value.split(",") if tag.strip()]}
            elif action == "Set priority":
                value, ok = QInputDialog.getInt(self, "Priority", "Priority (0–5)", 0, 0, 5)
                if not ok: return
                changes = {"priority": value}
            else:
                changes = {"favorite": action == "Favorite"}
            self.write(lambda: {"undo": self.service().local_batch([e["media_key"] for e in entries], changes)})
            return
        if changes:
            self.write(lambda: {"batch": self.service().stage(entries, changes, confirmed_removal=action == "Remove from AniList")})

    def undo_local(self):
        if self.undo_id:
            identity = self.undo_id
            self.write(lambda: (self.service().undo_local(identity) or {}))

    def undo_remote(self):
        if not self.last_batch:
            self.notice.setText("No remote batch from this editor session."); return
        batch = self.last_batch
        def work():
            editor = self.service()
            rows = Organization(editor.store).documents("library_edits")
            selected = [row for row in rows if row["body"].get("batch") == batch and row["body"].get("state") == "done"]
            if not selected:
                raise ValueError("Wait for this batch to be confirmed before Undo.")
            return {"batch": editor.undo_remote_batch(selected)}
        self.write(work)

    def batch_result(self, result):
        if result.get("generation") != self.generation or not self.current_account():
            return
        self.notice.setText(result.get("error") or
            f"{len(result.get('done', []))} confirmed · {result.get('conflicts', 0)} conflicts · "
            f"{result.get('failed', 0)} queued for retry. Use Pending changes to review.")

    def pending(self):
        from .library_pending import LibraryPendingDialog
        dialog = LibraryPendingDialog(self.owner)
        dialog.exec(); dialog.deleteLater()

    def save_filter(self):
        name, ok = QInputDialog.getText(self, "Save filter", "Name")
        if ok and name.strip():
            name = name.strip()[:120]
            value = {"search": self.search.text(), "kind": self.kind.currentText(),
                     "status": self.status.currentText(), "sort": self.sort.currentText(), "mode": self.mode.currentText()}
            self.write(lambda: (self.service().store.put("library_filters", name, value) and {}))

    def restore_filter(self, *_):
        value = self.saved.currentData()
        if isinstance(value, dict):
            self.search.setText(value.get("search", ""))
            for key in ("kind", "status", "sort", "mode"):
                getattr(self, key).setCurrentText(value.get(key, ""))

    def assign_collection(self, entries):
        # Load collection choices through the same bounded worker as other actions.
        from .collection_assignment import assign_collection
        assign_collection(self, entries)
