"""Review durable progress updates without silently overwriting remote changes."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QHBoxLayout, QMessageBox

from .workspace_widgets import AccountDialog
from ..core.anime_sync import AnimeSyncQueue
from ..core.private_store import RevisionConflict


class SyncQueueDialog(AccountDialog):
    def __init__(self, owner):
        super().__init__(owner, "Pending AniList updates")
        self.rows = QListWidget()
        self.rows.setWordWrap(True)
        self.body.addWidget(self.rows, 1)
        actions = QHBoxLayout()
        for label, callback in (("Refresh", self.refresh), ("Retry eligible updates", self.retry),
                                ("Cancel selected update", self.cancel), ("Close", self.accept)):
            actions.addWidget(self.button(label, callback))
        self.body.addLayout(actions)
        self.refresh()

    def queue(self):
        return AnimeSyncQueue(self.owner.controller.reading_tracker.path, self.account)

    def refresh(self):
        if not self.current_account():
            return
        self.rows.clear()
        rows = self.queue().rows() if self.account else []
        self.notice.setText(
            "Pending playback survives restarts. Conflicts stay paused: refresh AniList and review "
            "the title before editing progress or cancelling the outdated update."
            if rows else "No pending anime updates for this account.")
        for row in rows:
            item = QListWidgetItem(f"{row['body']['title']} · Episode {row['body']['episode']}\n"
                                   f"{row['state'].title()} · {row['error'] or 'Waiting to synchronize'}")
            item.setData(Qt.UserRole, row)
            self.rows.addItem(item)

    def retry(self):
        if self.current_account():
            self.owner.controller.retry_anilist_sync()
            self.notice.setText("Retry requested. Conflicts require review and are not overwritten.")

    def cancel(self):
        item = self.rows.currentItem()
        if not item or not self.current_account():
            return
        row = item.data(Qt.UserRole)
        if QMessageBox.question(self, "Cancel pending update?",
                                "Keep recorded watch history and cancel this pending AniList update? "
                                "An already-sent request may still finish."
                                ) != QMessageBox.Yes or not self.current_account():
            return
        try:
            self.queue().cancel(row["identity"], row["revision"])
            self.refresh()
            self.owner.controller._emit_sync_status()
        except RevisionConflict as exc:
            self.notice.setText(str(exc))


def open_sync_queue(owner):
    dialog = SyncQueueDialog(owner)
    dialog.exec()
    dialog.deleteLater()
