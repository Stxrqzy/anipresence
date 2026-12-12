"""Review/cancel durable remote batches; conflict retry never forces a write."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QHBoxLayout, QMessageBox
from .workspace_widgets import AccountDialog
from .tasks import LatestTask
from ..core.private_store import PrivateStore
from ..core.library_editor import LibraryEditor
from ..core.organization import Organization, is_anime_entry


class LibraryPendingDialog(AccountDialog):
    def __init__(self, owner):
        super().__init__(owner, "Library changes")
        self.path = owner.controller.private_path
        self.results = QListWidget(); self.results.setWordWrap(True); self.body.addWidget(self.results, 1)
        row = QHBoxLayout()
        for label, callback in (("Refresh", self.refresh), ("Retry eligible", self.retry),
                                ("Cancel selected", self.cancel), ("Close", self.accept)):
            row.addWidget(self.button(label, callback))
        self.body.addLayout(row)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.refresh()

    def refresh(self):
        if self.current_account():
            self.task.submit(self.generation, lambda: {"rows": Organization(
                PrivateStore(self.path, self.account)).documents("library_edits")})

    def loaded(self, token, result):
        if token != self.owner.controller._account_generation:
            return
        self.results.clear()
        self.notice.setText(result.get("error") or "Pending changes survive restarts. Conflicts stay paused; refresh AniList and prepare a new batch after review.")
        for row in result.get("rows", []):
            body = row["body"]
            if not is_anime_entry(body):
                continue
            item = QListWidgetItem(f"{body['title']} · {body['state']}\n{body['changes']}")
            item.setData(Qt.UserRole, row); self.results.addItem(item)

    def retry(self):
        if self.current_account():
            self.owner.controller.retry_library_mutations()

    def cancel(self):
        item = self.results.currentItem()
        if not item or not self.current_account() or self.task.running:
            return
        row = item.data(Qt.UserRole)
        if row["body"]["state"] not in {"pending", "conflict"}:
            return
        if QMessageBox.question(self, "Cancel pending change?",
            "Cancel this update? An already-sent request may still finish.") != QMessageBox.Yes:
            return
        def work():
            editor = LibraryEditor(PrivateStore(self.path, self.account), self.account)
            editor.settle(row, "cancelled")
            return {"rows": Organization(editor.store).documents("library_edits")}
        self.task.submit(self.generation, work)
