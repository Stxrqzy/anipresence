"""Account-bound local SDK tooling, using the same validators as the public CLI."""
import json
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QTabWidget, QVBoxLayout, QWidget, QScrollArea,
)

from .community import resources
from .tasks import LatestTask
from .workspace_widgets import AccountDialog
from ..core.integrations import IntegrationManager


class CreateExtensionDialog(AccountDialog):
    def __init__(self, owner):
        super().__init__(owner, "Create Extension")
        self.notice.setText("Generate a local project with the AniPresence Plugin SDK. Nothing is uploaded.")
        self.project = None
        form = QFormLayout()
        self.identity = QLineEdit("my-anime-extension")
        self.domain = QLineEdit("anime.example.com")
        self.template = QComboBox()
        from anipresence_sdk.templates import TEMPLATES
        self.template.addItems(TEMPLATES)
        self.directory = QLineEdit()
        self.directory.setPlaceholderText("Choose the parent folder for your new project")
        browse = QPushButton("Choose folder…")
        browse.clicked.connect(self.choose_directory)
        folder = QHBoxLayout(); folder.addWidget(self.directory, 1); folder.addWidget(browse)
        form.addRow("Extension ID", self.identity)
        form.addRow("Exact site domain", self.domain)
        form.addRow("Template", self.template)
        form.addRow("Parent folder", folder)
        self.body.addLayout(form)
        note = QLabel("Includes manifest, rules, icon, documentation, license, changelog, fixtures and PR checks.")
        note.setWordWrap(True); self.body.addWidget(note)
        self.body.addWidget(resources(self, "Templates & developer resources"))
        self.body.addStretch()
        self.create = QPushButton("Create local project")
        self.create.setObjectName("primaryAction")
        self.create.clicked.connect(self.generate)
        self.body.addWidget(self.create)
        self.task = LatestTask(self); self.task.completed.connect(self.created)

    def choose_directory(self):
        value = QFileDialog.getExistingDirectory(self, "New project parent folder")
        if value:
            self.directory.setText(value)

    def generate(self):
        if self.task.running or not self.current_account():
            return
        from anipresence_sdk.templates import create
        from anipresence_sdk.trust import ID
        identity = self.identity.text().strip()
        parent = Path(self.directory.text().strip())
        if not ID.fullmatch(identity) or not self.directory.text().strip() or not parent.is_dir():
            self.notice.setText("Choose a valid extension ID and an existing parent folder.")
            return
        template, domain = self.template.currentText(), self.domain.text().strip()
        self.create.setEnabled(False)
        self.task.submit(self.generation, lambda: create(parent / identity, template, identity, domain))

    def created(self, generation, result):
        if not self.current_account() or generation != self.generation:
            return
        self.create.setEnabled(True)
        if result.get("error"):
            self.notice.setText(result["error"])
            return
        self.project = Path(result["path"])
        self.accept()


class ExtensionStudioDialog(AccountDialog):
    def __init__(self, owner, project=None):
        super().__init__(owner, "Developer Studio")
        self.notice.setText("Local declarative Extensions · shared CLI validation · no script execution")
        self.resize(920, 760)
        self.project = None
        self.files = {}
        self.selected_file = None
        self.fingerprint = None
        self.sequence = 0
        self.cancel = threading.Event()
        self.live_capture = None
        self.picker_id = None
        self.picked = None
        top = QHBoxLayout()
        self.location = QLineEdit(); self.location.setReadOnly(True)
        self.location.setPlaceholderText("Open an extension folder or package")
        top.addWidget(self.location, 1)
        self.open_button = QPushButton("Open folder…"); self.open_button.clicked.connect(self.open_folder)
        top.addWidget(self.open_button)
        package = QPushButton("Import package…"); package.clicked.connect(self.import_package)
        top.addWidget(package); self.body.addLayout(top)
        controls = QHBoxLayout()
        self.development = QCheckBox("Development mode for this account")
        self.development.setChecked(self.manager().preferences()["developer"])
        self.development.toggled.connect(self.mode_changed)
        self.watch = QCheckBox("Validate local changes")
        self.reload = QCheckBox("Hot reload imported project")
        self.reload.toggled.connect(lambda enabled: self.watch.setChecked(True) if enabled else None)
        controls.addWidget(self.development); controls.addWidget(self.watch); controls.addWidget(self.reload); controls.addStretch()
        self.body.addLayout(controls)
        self.tabs = QTabWidget()
        editor_page = QWidget(); editor_layout = QVBoxLayout(editor_page)
        self.file_choice = QComboBox(); self.file_choice.currentTextChanged.connect(self.select_file)
        editor_layout.addWidget(self.file_choice)
        self.editor = QPlainTextEdit(); self.editor.setAccessibleName("Extension JSON editor")
        editor_layout.addWidget(self.editor, 1)
        self.tabs.addTab(editor_page, "Project")
        self.inspector = QPlainTextEdit(); self.inspector.setReadOnly(True)
        self.inspector.setAccessibleName("Validated extension manifest and collection plan")
        self.tabs.addTab(self.inspector, "Inspector")
        live = QWidget(); live_layout = QVBoxLayout(live)
        live_note = QLabel("Import and enable this exact project, then choose a matching browser tab. "
                          "Capture includes only declared values; URL queries and fragments are removed. "
                          "Review page text and paths before saving a fixture.")
        live_note.setWordWrap(True); live_layout.addWidget(live_note)
        target_bar = QHBoxLayout()
        self.targets = QComboBox(); self.targets.setAccessibleName("Authorized browser tab")
        target_bar.addWidget(self.targets, 1)
        refresh_targets = QPushButton("Find matching tabs"); refresh_targets.clicked.connect(self.find_targets)
        target_bar.addWidget(refresh_targets); live_layout.addLayout(target_bar)
        live_bar = QHBoxLayout()
        for title, callback in (("Capture snapshot", self.capture_snapshot), ("Pick an element", self.pick_element),
                                ("Cancel picker", self.cancel_picker), ("Save fixture…", self.save_fixture)):
            button = QPushButton(title); button.clicked.connect(callback); live_bar.addWidget(button)
        live_layout.addLayout(live_bar)
        field_bar = QHBoxLayout()
        self.picked_field = QComboBox(); self.picked_field.addItems(["title", "episode", "episode_title", "anilist_id"])
        field_bar.addWidget(self.picked_field)
        apply_pick = QPushButton("Use picked selector in rules"); apply_pick.clicked.connect(self.apply_pick)
        field_bar.addWidget(apply_pick); live_layout.addLayout(field_bar)
        self.live_preview = QPlainTextEdit()
        self.live_preview.setAccessibleName("Review captured fixture or selected element")
        live_layout.addWidget(self.live_preview, 1)
        self.live_preview.setMinimumHeight(100)
        inspection = QScrollArea()
        inspection.setFrameShape(QScrollArea.NoFrame)
        inspection.setWidgetResizable(True)
        inspection.setWidget(live)
        self.tabs.addTab(inspection, "Live inspection")
        self.results = QPlainTextEdit(); self.results.setReadOnly(True)
        self.results.setAccessibleName("Fixture and packaging results")
        self.tabs.addTab(self.results, "Tests")
        self.body.addWidget(self.tabs, 1)
        self.buttons = []
        for actions in (
                (("Save JSON", self.save), ("Validate / Test", self.test), ("Import disabled", self.import_project)),
                (("Package…", self.package), ("Open in default editor", self.external_editor),
                 ("Open project folder", self.external_folder)),
                (("Prepare submission…", self.prepare_submission),)):
            bar = QHBoxLayout()
            for title, callback in actions:
                button = QPushButton(title); button.clicked.connect(callback); bar.addWidget(button)
                self.buttons.append(button)
            if len(actions) == 1:
                bar.addWidget(resources(self, "Submit & developer resources"))
            self.body.addLayout(bar)
        self.task = LatestTask(self); self.task.completed.connect(self.completed)
        self.timer = QTimer(self); self.timer.setInterval(1500); self.timer.timeout.connect(self.watch_tick)
        self.timer.start()
        if project:
            self.load_project(Path(project))

    def manager(self):
        runtime = self.owner.controller.integrations
        return IntegrationManager(self.owner.controller.private_path, self.account,
                                  app_version=runtime.app_version, extension_version=runtime.extension_version)

    def reject(self):
        self.cancel.set()
        self.cancel_picker()
        self.live_capture = None
        self.live_preview.clear()
        self.timer.stop()
        self.task.cancel_pending()
        super().reject()

    def submit(self, work):
        if self.task.running or not self.current_account():
            return
        self.sequence += 1
        for button in self.buttons:
            button.setEnabled(False)
        self.task.submit(self.sequence, work)

    def completed(self, sequence, result):
        if self.cancel.is_set() or sequence != self.sequence or not self.current_account():
            return
        for button in self.buttons:
            button.setEnabled(True)
        if result.get("error"):
            self.notice.setText(result["error"])
            return
        if result.get("unchanged"):
            return
        if "targets" in result:
            self.targets.clear()
            for target in result.pop("targets"):
                self.targets.addItem(target["title"]+" · "+target["url"], target["tab"])
        if "capture" in result:
            capture = result.pop("capture")
            if not self.owner.controller.extension_developer.valid_capture(capture, refresh=False):
                self.notice.setText("Account, privacy or extension session changed. Capture again.")
                return
            self.live_capture = capture
            self.live_preview.setPlainText(json.dumps(capture["fixture"], indent=2, ensure_ascii=False))
        if "picker_id" in result:
            self.picker_id = result.pop("picker_id")
        if "files" in result:
            self.files = result.pop("files")
            self.fingerprint = result.pop("fingerprint")
            self.inspector.setPlainText(json.dumps(result.pop("inspection"), indent=2, ensure_ascii=False))
            if result.pop("reload_editor", False):
                self.file_choice.blockSignals(True)
                self.file_choice.clear()
                self.file_choice.addItems([name for name in sorted(self.files) if name.endswith(".json")])
                self.file_choice.blockSignals(False)
                self.select_file(self.file_choice.currentText())
        self.results.setPlainText(json.dumps(result, indent=2, ensure_ascii=False))
        self.notice.setText(result.get("message", "Validation completed. Fixture results are synthetic, not live certification."))
        self.owner.controller.integrations.checked = 0

    @staticmethod
    def inspect_project(path, reload_editor=False):
        from anipresence_sdk.__main__ import load
        from anipresence_sdk.packages import build, validate_files
        from anipresence_sdk.runtime import Runtime
        from anipresence_sdk.testing import run
        import hashlib
        files = load(path)
        manifest, rules = validate_files(files)
        return {"files": files, "fingerprint": hashlib.sha256(build(files)).hexdigest(),
                "inspection": {"manifest": manifest, "collection_plan": Runtime(manifest, rules).collection_plan(),
                               "trust": "Local project; publisher identity is not verified"},
                "tests": run(files), "reload_editor": reload_editor}

    def load_project(self, path):
        if self.task.running:
            return
        self.cancel_picker()
        self.live_capture = None
        self.live_preview.clear()
        self.targets.clear()
        self.files = {}
        self.selected_file = None
        self.fingerprint = None
        self.file_choice.clear()
        self.editor.clear()
        self.inspector.clear()
        self.results.clear()
        self.reload.setChecked(False)
        self.watch.setChecked(False)
        self.project = path.resolve()
        self.location.setText(str(self.project))
        self.submit(lambda: self.inspect_project(path, True))

    def open_folder(self):
        if self.task.running:
            return
        folder = QFileDialog.getExistingDirectory(self, "Open extension project")
        if folder:
            self.load_project(Path(folder))

    def import_package(self):
        if self.task.running:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Inspect extension package", "", "Extension packages (*.apext)")
        if path:
            self.load_project(Path(path))

    def select_file(self, name):
        if name not in self.files:
            return
        self.selected_file = name
        self.editor.setPlainText(self.files[name].decode("utf-8"))
        self.editor.setReadOnly(not self.project or not self.project.is_dir())
        self.editor.document().setModified(False)

    def save(self):
        if not self.project or not self.project.is_dir() or not self.selected_file:
            return
        path, name = self.project, self.selected_file
        original = self.files[name]
        reload = self.reload.isChecked()
        raw = self.editor.toPlainText().encode("utf-8")
        def work():
            from anipresence_sdk.packages import atomic_write, read_folder, validate_files
            from anipresence_sdk.validation import read_json
            from ..core.extension_registry import checkpoint
            files = read_folder(path)
            if files.get(name) != original:
                raise ValueError("This file changed on disk. Reopen the project before saving.")
            # Validate the edited pair/fixture before replacing the local file.
            read_json(raw, 512000 if name.startswith("fixtures/") else 128000)
            files[name] = raw; validate_files(files)
            checkpoint(self.cancel)
            atomic_write(path / name, raw)
            if reload:
                try:
                    self.manager().import_development(path, cancel=self.cancel, reload=True)
                except ValueError as exc:
                    raise ValueError("Local JSON saved; previous active version retained: "+str(exc)) from exc
            return dict(self.inspect_project(path, True), message="Saved and validated local JSON.")
        self.submit(work)

    def test(self):
        if self.project:
            path = self.project
            self.submit(lambda: self.inspect_project(path))

    def import_project(self):
        if not self.project:
            return
        path = self.project
        def work():
            from ..core.extension_registry import checkpoint
            checkpoint(self.cancel)
            result = self.manager().import_development(path, cancel=self.cancel)
            return dict(result, message="Imported disabled. Enable this extension explicitly in Installed after reviewing its permissions.")
        self.submit(work)

    def mode_changed(self, enabled):
        if not self.current_account():
            return
        try:
            self.manager().developer_mode(enabled)
            self.owner.controller.integrations.checked = 0
        except ValueError as exc:
            self.notice.setText(str(exc))

    def watch_tick(self):
        if self.picked and not self.owner.controller.extension_developer.valid_capture(self.picked, refresh=False):
            self.picked = None
            self.live_preview.clear()
        if self.live_capture and not self.owner.controller.extension_developer.valid_capture(self.live_capture, refresh=False):
            self.live_capture = None
            self.live_preview.clear()
        if self.picker_id:
            result = self.owner.controller.extension_developer.result(self.picker_id, refresh=False)
            if result["status"] != "waiting":
                self.cancel_picker()
                if result["status"] == "picked":
                    self.picked = result
                    self.live_capture = None
                    self.live_preview.setPlainText(json.dumps(result, indent=2, ensure_ascii=False))
                    self.notice.setText("Selected element. Review the selector and match count before adding a rule.")
                else:
                    self.notice.setText("Element picker cancelled or its authorization expired.")
        if (not self.watch.isChecked() or not self.project or self.task.running
                or self.editor.document().isModified() or not self.current_account()):
            return
        # Same bounded validation as CLI dev; hot activation is separately opted in.
        path = self.project
        previous, reload = self.fingerprint, self.reload.isChecked()
        def work():
            result = self.inspect_project(path, True)
            if result["fingerprint"] == previous:
                return {"unchanged": True}
            if reload:
                self.manager().import_development(path, cancel=self.cancel, reload=True)
                result["message"] = "Validated changes activated for this imported development project."
            return result
        self.submit(work)

    def project_runtime(self):
        from anipresence_sdk.packages import validate_files
        from anipresence_sdk.runtime import Runtime
        manifest, rules = validate_files(self.files)
        return Runtime(manifest, rules)

    def find_targets(self):
        try:
            runtime = self.project_runtime()
        except ValueError as exc:
            self.notice.setText(str(exc)); return
        self.submit(lambda: {"targets": self.owner.controller.extension_developer.targets(
            runtime.manifest["id"], runtime.plan_id, self.generation),
            "message": "Choose a matching tab. Inspection stays local until you explicitly save a fixture."})

    def capture_snapshot(self):
        if not self.targets.currentData():
            self.notice.setText("Find and select an authorized browser tab first."); return
        try:
            runtime = self.project_runtime()
        except ValueError as exc:
            self.notice.setText(str(exc)); return
        tab = self.targets.currentData()
        self.submit(lambda: {"capture": self.owner.controller.extension_developer.capture(
            runtime.manifest["id"], runtime.plan_id, tab, self.generation),
            "message": "Captured declared values. Review the redacted snapshot and expected result before saving."})

    def pick_element(self):
        if not self.targets.currentData():
            self.notice.setText("Find and select an authorized browser tab first."); return
        try:
            runtime = self.project_runtime()
        except ValueError as exc:
            self.notice.setText(str(exc)); return
        tab = self.targets.currentData()
        self.cancel_picker()
        def work():
            from ..core.extension_registry import checkpoint
            checkpoint(self.cancel)
            service = self.owner.controller.extension_developer
            identity = service.start_picker(runtime.manifest["id"], runtime.plan_id, tab, self.generation)
            if self.cancel.is_set():
                service.cancel(identity)
                checkpoint(self.cancel)
            return {"picker_id": identity, "message": "Switch to the selected browser tab and click an element. Escape cancels; authorization lasts 60 seconds."}
        self.submit(work)

    def cancel_picker(self):
        if self.picker_id:
            self.owner.controller.extension_developer.cancel(self.picker_id)
        self.picker_id = None
        self.picked = None

    def apply_pick(self):
        if not self.picked or not self.current_account():
            return
        if not self.owner.controller.extension_developer.valid_capture(self.picked):
            self.picked = None; self.live_preview.clear(); return
        if self.editor.document().isModified():
            self.notice.setText("Save your current JSON edits before applying a picked selector."); return
        from anipresence_sdk.validation import read_json, validate
        rules = read_json(self.files["rules.json"])
        field = self.picked_field.currentText()
        rules[field] = [{"source": "selector", "key": self.picked["selector"]}] + rules.get(field, [])
        try:
            validate(read_json(self.files["manifest.json"]), rules)
        except ValueError as exc:
            self.notice.setText(str(exc)); return
        self.file_choice.setCurrentText("rules.json")
        self.editor.setPlainText(json.dumps(rules, indent=2, ensure_ascii=False))
        self.editor.document().setModified(True)
        self.tabs.setCurrentIndex(0)
        self.notice.setText("Selector added to the editor. Review and save JSON, then rerun fixtures.")

    def save_fixture(self):
        if not self.live_capture or self.task.running:
            return
        capture = self.live_capture
        if not self.owner.controller.extension_developer.valid_capture(capture):
            self.live_capture = None; self.live_preview.clear(); return
        suggested = str(self.project / "fixtures/live-capture.json") if self.project and self.project.is_dir() else "live-capture.json"
        output, _ = QFileDialog.getSaveFileName(self, "Save reviewed snapshot fixture", suggested, "Snapshot fixture (*.json)")
        if not output:
            return
        raw = self.live_preview.toPlainText().encode("utf-8")
        files = dict(self.files)
        def work():
            from anipresence_sdk.packages import FIXTURE_NAME, atomic_write
            from anipresence_sdk.testing import run
            from ..core.extension_registry import checkpoint
            name = "fixtures/"+Path(output).name
            if not FIXTURE_NAME.fullmatch(name):
                raise ValueError("Fixture names use lowercase letters, digits, hyphens or underscores")
            files[name] = raw
            tests = run(files)
            if not tests["passed"]:
                raise ValueError("Captured fixture must pass shared SDK validation before saving")
            ctrl = self.owner.controller
            with ctrl._history_lock:
                checkpoint(self.cancel)
                if not ctrl.extension_developer.valid_capture(capture):
                    raise ValueError("Account, privacy or extension session changed; capture again")
                atomic_write(output, raw)
            return {"path": output, "tests": tests, "message": "Saved reviewed snapshot fixture locally."}
        self.submit(work)

    def package(self):
        if not self.project or self.task.running:
            return
        output, _ = QFileDialog.getSaveFileName(self, "Package extension", "extension.apext", "Extension packages (*.apext)")
        if not output:
            return
        path = self.project
        def work():
            from anipresence_sdk.__main__ import load
            from anipresence_sdk.testing import run
            from anipresence_sdk.packages import atomic_write, build
            from ..core.extension_registry import checkpoint
            import hashlib
            files = load(path); tests = run(files)
            if not tests["passed"]:
                raise ValueError("All fixtures must pass before packaging")
            raw = build(files); checkpoint(self.cancel); atomic_write(output, raw)
            return {"path": output, "sha256": hashlib.sha256(raw).hexdigest(), "fixtures": tests["count"],
                    "message": "Packaged locally. Submit the project through the configured registry's reviewed PR process."}
        self.submit(work)

    def external_editor(self):
        if self.project and self.project.is_dir() and self.selected_file:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project / self.selected_file)))

    def prepare_submission(self):
        if not self.project or self.task.running:
            return
        parent = QFileDialog.getExistingDirectory(self, "Choose a parent folder for the local review handoff")
        if not parent:
            return
        path = self.project
        def work():
            from anipresence_sdk.__main__ import load
            from anipresence_sdk.submission import prepare
            from anipresence_sdk.packages import validate_files
            from ..core.extension_registry import checkpoint
            files = load(path)
            manifest, _ = validate_files(files)
            checkpoint(self.cancel)
            result = prepare(files, Path(parent) / (manifest["id"]+"-"+manifest["version"]+"-submission"))
            return dict(result, message="Prepared locally. Review SUBMISSION.md, then use Submit & developer resources "
                        "→ Submission guide to open a registry pull request. Nothing was uploaded.")
        self.submit(work)

    def external_folder(self):
        if self.project:
            folder = self.project if self.project.is_dir() else self.project.parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
