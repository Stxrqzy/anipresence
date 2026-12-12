"""Backup preview and additive restore using the shared controller's storage lock."""
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFileDialog, QCheckBox
from .tasks import LatestTask
from .polish import controls_qss
from ..core.backup import read_backup, summary


class BackupDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner; self.manifest = None
        self.setWindowTitle("Backup & Restore"); self.resize(570, 340)
        self.setStyleSheet(controls_qss(owner._applied_theme, owner.cfg.data.accent))
        body = QVBoxLayout(self)
        info = QLabel("Back up local profiles, anime workspace records and history.\n"
                      "Credentials, pending sync jobs, caches and external font/theme image files are excluded.\n\n"
                      "Restore adds missing records. Legacy reading data stays in a separate recovery archive; "
                      "preferences can be restored separately.")
        info.setWordWrap(True); body.addWidget(info)
        self.preferences = QCheckBox("Restore appearance and workspace preferences"); self.preferences.setChecked(True)
        body.addWidget(self.preferences)
        self.notice = QLabel(); self.notice.setWordWrap(True); body.addWidget(self.notice)
        row = QHBoxLayout()
        self.export_button = QPushButton("Create backup"); self.export_button.clicked.connect(self.export)
        self.inspect_button = QPushButton("Inspect backup"); self.inspect_button.clicked.connect(self.inspect)
        self.restore_button = QPushButton("Restore missing records"); self.restore_button.clicked.connect(self.restore)
        self.restore_button.setEnabled(False)
        for button in (self.export_button, self.inspect_button, self.restore_button):
            row.addWidget(button)
        body.addLayout(row)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)

    def run(self, operation, work):
        if self.task.running:
            return
        for button in (self.export_button, self.inspect_button, self.restore_button):
            button.setEnabled(False)
        self.notice.setText("Working with local data…")
        self.task.submit(operation, work)

    def export(self):
        filename, _ = QFileDialog.getSaveFileName(self, "Create backup", "anipresence-backup.anipresence",
                                                 "AniPresence backup (*.anipresence)")
        if filename:
            self.run("export", lambda: self.owner.controller.export_backup(filename))

    def inspect(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Inspect backup", "", "AniPresence backup (*.anipresence)")
        if filename:
            self.manifest = None
            self.run("inspect", lambda: {"manifest": read_backup(filename)})

    def restore(self):
        if self.manifest is not None:
            manifest, prefs = self.manifest, self.preferences.isChecked()
            self.run("restore", lambda: self.owner.controller.restore_backup(manifest, prefs))

    def loaded(self, operation, result):
        self.export_button.setEnabled(True); self.inspect_button.setEnabled(True)
        if result.get("error"):
            self.notice.setText(result["error"])
        elif operation == "inspect":
            self.manifest = result["manifest"]
            counts = summary(self.manifest)
            self.notice.setText(f"Validated schema 2 · {counts['documents']} private records · "
                                f"{counts['histories']} history files.\n"
                                f"Recovery archive: {counts['archived_documents']} legacy records, "
                                f"{counts['archived_sessions']} legacy sessions.")
        elif operation == "export":
            self.notice.setText(f"Backup saved · {result['documents']} private records · {result['histories']} history files.")
        else:
            self.notice.setText(f"Restored {result['inserted']} records and {result['histories']} history files. "
                                f"Kept {result['skipped']} existing records/files."
                                + (f"\nRecovery archive: {result['recovery_archive']}" if result.get("recovery_archive") else ""))
            owner = self.owner
            owner._populate_anilist_accounts(); owner._load_toggles_from_config(); owner._apply_stylesheet()
            owner._on_library_loaded({"username": owner.controller.active_anilist_account,
                                     "sections": owner.controller.watchlog.anilist_sections()})
        self.restore_button.setEnabled(self.manifest is not None)
