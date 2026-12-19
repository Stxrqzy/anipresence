"""Account-bound local SDK tooling, using the same validators as the public CLI."""
import json
import threading
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QTabWidget, QVBoxLayout, QWidget, QScrollArea,
)

from .community import resources
from .extension_builder import BuilderPage
from .extension_catalogue import palette, prepare_popups, workspace_styles
from .tasks import LatestTask
from .workspace_widgets import AccountDialog
from ..browser.sites import BRIDGE_VERSION
from ..core.integrations import IntegrationManager


class _StudioDialog(AccountDialog):
    def refresh_style(self):
        super().refresh_style()
        ink = palette(self.owner)
        self.setStyleSheet(self.styleSheet() + workspace_styles(ink) + f"""
            QTabWidget::pane, QScrollArea {{ border:none; background:transparent; }}
            QTabBar::tab {{ color:{ink['muted'].name()}; padding:9px 14px;
                border:none; border-radius:17px; margin-right:4px; }}
            QTabBar::tab:selected {{ background:{ink['surface'].name()}; color:{ink['highlight'].name()}; }}
        """)


class CreateExtensionDialog(_StudioDialog):
    def __init__(self, owner):
        super().__init__(owner, "Create Extension")
        self.notice.setText("Generate a local project with the AniPresence Plugin SDK. Nothing is uploaded.")
        self.project = None
        form = QFormLayout()
        self.identity = QLineEdit("my-anime-extension")
        self.name = QLineEdit()
        self.name.setPlaceholderText("Display name (defaults to the extension ID)")
        self.author = QLineEdit()
        self.author.setPlaceholderText("Publisher name")
        self.domain = QLineEdit("anime.example.com")
        self.watch_path = QLineEdit("/watch/")
        self.embedded = QLineEdit()
        self.embedded.setPlaceholderText("Optional exact player host")
        self.template = QComboBox()
        from anipresence_sdk.templates import TEMPLATES
        self.template.addItems(TEMPLATES)
        self.template.setCurrentText("html5")
        self.template.currentTextChanged.connect(self.template_changed)
        self.directory = QLineEdit()
        self.directory.setPlaceholderText("Choose the parent folder for your new project")
        browse = QPushButton("Choose folder…")
        browse.clicked.connect(self.choose_directory)
        folder = QHBoxLayout(); folder.addWidget(self.directory, 1); folder.addWidget(browse)
        form.addRow("Extension ID", self.identity)
        form.addRow("Display name", self.name)
        form.addRow("Author", self.author)
        form.addRow("Exact site domain", self.domain)
        form.addRow("Template", self.template)
        form.addRow("Watch path starts with", self.watch_path)
        form.addRow("Embedded player", self.embedded)
        form.addRow("Parent folder", folder)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        fields = QWidget(); fields.setLayout(form); scroll.setWidget(fields)
        self.body.addWidget(scroll, 1)
        note = QLabel("Use html5 for the visual picker and playback clock. Enter the watch path from an episode URL, "
                      "e.g. /episodes/. Other templates use their own page filters and permissions.")
        note.setWordWrap(True); self.body.addWidget(note)
        self.body.addWidget(resources(self, "Templates & developer resources"))
        self.body.addStretch()
        self.create = QPushButton("Create local project")
        self.create.setObjectName("primaryAction")
        self.create.clicked.connect(self.generate)
        self.body.addWidget(self.create)
        self.task = LatestTask(self); self.task.completed.connect(self.created)
        prepare_popups(self)

    def template_changed(self, template):
        self.watch_path.setEnabled(template == "html5")
        self.embedded.setEnabled(template == "html5")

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
        options = {"display_name": self.name.text().strip() or identity, "author": self.author.text().strip(),
                   "watch_path": self.watch_path.text().strip(), "embedded_domain": self.embedded.text().strip()}
        self.create.setEnabled(False)
        self.task.submit(self.generation, lambda: create(parent / identity, template, identity, domain, **options))

    def created(self, generation, result):
        if not self.current_account() or generation != self.generation:
            return
        self.create.setEnabled(True)
        if result.get("error"):
            self.notice.setText(result["error"])
            return
        self.project = Path(result["path"])
        self.accept()


class ExtensionStudioDialog(_StudioDialog):
    def __init__(self, owner, project=None):
        super().__init__(owner, "Developer Studio")
        self.notice.setText("Local declarative Extensions · shared CLI validation · no script execution")
        self.resize(1020, 850)
        self.project = None
        self.files = {}
        self.selected_file = None
        self.fingerprint = None
        self.sequence = 0
        self.cancel = threading.Event()
        self.live_capture = None
        self.picker_id = None
        self.picked = None
        self.runtime = None
        self.target_receipts = []
        self.picker_epoch = 0
        top = QHBoxLayout()
        self.location = QLineEdit(); self.location.setReadOnly(True)
        self.location.setPlaceholderText("Open an extension folder or package")
        top.addWidget(self.location, 1)
        top.addWidget(self.button("New…", self.create_project))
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
        self.editor_page = editor_page
        self.tabs.addTab(editor_page, "Advanced · JSON")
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
        self.targets.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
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
        self.inspection = inspection
        self.tabs.addTab(inspection, "Live inspection")
        self.results = QPlainTextEdit(); self.results.setReadOnly(True)
        self.results.setAccessibleName("Fixture and packaging results")
        self.tabs.addTab(self.results, "Tests")
        self.builder = BuilderPage(self)
        self.tabs.insertTab(0, self.builder, "Visual builder")
        self.tabs.setCurrentWidget(self.builder)
        self.targets.currentIndexChanged.connect(self.target_changed)
        self.tabs.currentChanged.connect(self.tab_changed)
        self.body.addWidget(self.tabs, 1)
        self.buttons = []
        for actions in (
                (("Save draft", self.save), ("Validate / Test", self.test), ("Import disabled", self.import_project)),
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
        prepare_popups(self)
        if project:
            self.load_project(Path(project))

    def manager(self):
        runtime = self.owner.controller.integrations
        return IntegrationManager(self.owner.controller.private_path, self.account,
                                  app_version=runtime.app_version, extension_version=runtime.extension_version)

    def reject(self):
        self.cancel.set()
        self.clear_targets()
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
            self.clear_targets()
            targets = result.pop("targets")
            service = self.owner.controller.extension_developer
            for target in targets:
                if not service.valid_capture(target, refresh=False):
                    continue
                self.target_receipts.append(target)
                for combo in (self.targets, self.builder.targets):
                    combo.addItem(target["title"]+" · "+target["url"], target["tab"])
            if not self.target_receipts:
                result["message"] = f"No matching tabs. Open the exact site, reload Bridge {BRIDGE_VERSION} and refresh the page, then retry."
        if "capture" in result:
            capture = result.pop("capture")
            if (not self.targets.currentData() or self.target() != (capture["tab"], capture["binding"])
                    or not self.owner.controller.extension_developer.valid_capture(capture, refresh=False)):
                self.notice.setText("Account, privacy or extension session changed. Capture again.")
                return
            self.live_capture = capture
            self.cancel_picker()
            self.live_preview.setPlainText(json.dumps(capture["fixture"], indent=2, ensure_ascii=False))
        if "picker_id" in result:
            identity = result.pop("picker_id")
            if result.pop("picker_epoch") != self.picker_epoch:
                self.owner.controller.extension_developer.cancel(identity)
                return
            self.picker_id = identity
            self.builder_pick = result.pop("builder_pick")
        if "files" in result:
            self.files = result.pop("files")
            self.fingerprint = result.pop("fingerprint")
            inspection = result.pop("inspection")
            self.inspector.setPlainText(json.dumps(inspection, indent=2, ensure_ascii=False))
            if result.pop("reload_editor", False):
                self.clear_targets()
                self.runtime = self.project_runtime()
                self.editor.document().setModified(False)
                selected = self.selected_file or "rules.json"
                self.file_choice.blockSignals(True)
                self.file_choice.clear()
                self.file_choice.addItems([name for name in sorted(self.files) if name.endswith(".json")])
                self.file_choice.setCurrentText(selected)
                self.file_choice.blockSignals(False)
                self.select_file(self.file_choice.currentText())
                self.builder.project_loaded(self.runtime, self.project.is_dir())
        if "tests" in result and not result["tests"]["passed"]:
            result["message"] = "Fixture checks failed. Open Tests for the rule checks and expected values."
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
        self.clear_targets()
        self.builder.setEnabled(False)
        self.builder.summary.setText("Loading project…")
        self.runtime = None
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

    def create_project(self):
        if self.task.running or not self.current_account() or self.unsaved_draft():
            return
        dialog = CreateExtensionDialog(self.owner)
        if dialog.exec() and dialog.project and self.current_account():
            self.load_project(dialog.project)
        dialog.deleteLater()

    def open_folder(self):
        if self.task.running or self.unsaved_draft():
            return
        folder = QFileDialog.getExistingDirectory(self, "Open extension project")
        if folder:
            self.load_project(Path(folder))

    def import_package(self):
        if self.task.running or self.unsaved_draft():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Inspect extension package", "", "Extension packages (*.apext)")
        if path:
            self.load_project(Path(path))

    def select_file(self, name):
        if name not in self.files:
            return
        if self.selected_file and self.editor.document().isModified() and name != self.selected_file:
            self.file_choice.blockSignals(True)
            self.file_choice.setCurrentText(self.selected_file)
            self.file_choice.blockSignals(False)
            self.notice.setText("Save or discard your draft before switching files.")
            return
        self.selected_file = name
        self.editor.setPlainText(self.files[name].decode("utf-8"))
        self.editor.setReadOnly(not self.project or not self.project.is_dir())
        self.editor.document().setModified(False)

    def discard_draft(self):
        self.select_file(self.selected_file)
        self.builder.reset()
        self.builder.show_mapping()
        self.notice.setText("Draft discarded. Showing saved rules.")

    def draft_rules(self):
        from anipresence_sdk.validation import read_json
        if self.editor.document().isModified():
            if self.selected_file != "rules.json":
                raise ValueError("Save your JSON changes before mapping fields.")
            return read_json(self.editor.toPlainText())
        return read_json(self.files["rules.json"])

    def set_rule_draft(self, rules):
        self.file_choice.setCurrentText("rules.json")
        self.editor.setPlainText(json.dumps(rules, indent=2, ensure_ascii=False))
        self.editor.document().setModified(True)

    def save(self):
        if not self.project or not self.project.is_dir() or not self.selected_file:
            return
        path, name = self.project, self.selected_file
        original = self.files
        reload = self.reload.isChecked()
        raw = self.editor.toPlainText().encode("utf-8")
        def work():
            from anipresence_sdk.packages import atomic_write, read_folder, validate_files
            from anipresence_sdk.validation import read_json
            from ..core.extension_registry import checkpoint
            files = read_folder(path)
            if any(files.get(key) != original[key] for key in ("manifest.json", "rules.json", name)):
                raise ValueError("The project changed on disk. Reopen it before saving.")
            # Validate the edited pair/fixture before replacing the local file.
            read_json(raw, 512000 if name.startswith("fixtures/") else 128000)
            files[name] = raw; validate_files(files)
            checkpoint(self.cancel)
            atomic_write(path / name, raw)
            if reload:
                try:
                    self.manager().import_development(path, cancel=self.cancel, reload=True)
                except ValueError as exc:
                    return dict(self.inspect_project(path, True), message="Saved locally; previous active version retained: "+str(exc))
            return dict(self.inspect_project(path, True), message=(
                "Saved and reloaded. Find tabs again after the next Bridge report." if reload
                else "Saved locally. Import disabled and enable again to preview these rules on the site."))
        self.submit(work)

    def test(self):
        if not self.project:
            return
        self.tabs.setCurrentWidget(self.results)
        if self.editor.document().isModified() and self.selected_file:
            from anipresence_sdk.testing import run
            files = dict(self.files)
            files[self.selected_file] = self.editor.toPlainText().encode("utf-8")
            self.submit(lambda: {"tests": run(files), "message": "Checked the unsaved draft against project fixtures."})
        else:
            path = self.project
            self.submit(lambda: self.inspect_project(path, True))

    def unsaved_draft(self):
        if self.editor.document().isModified():
            self.notice.setText("Save or discard your draft first.")
            return True
        return False

    def saved_project(self):
        return bool(self.project and self.files) and not self.unsaved_draft()

    def import_project(self):
        if not self.saved_project():
            return
        path = self.project
        def work():
            from ..core.extension_registry import checkpoint
            checkpoint(self.cancel)
            result = self.manager().import_development(path, cancel=self.cancel)
            return dict(result, message="Imported disabled. Check the domains and permissions, then use Enable reviewed import.")
        self.submit(work)

    def enable_project(self):
        if not self.saved_project():
            return
        manifest, fingerprint = self.runtime.manifest, self.fingerprint
        identity = manifest["id"]
        def work():
            from ..core.extension_registry import checkpoint
            manager = self.manager()
            record = manager.catalogue.get((identity, manifest["version"]), {})
            installed = manager.installed().get(identity)
            if (not record.get("development") or record.get("package_sha256") != fingerprint
                    or not installed or installed["body"].get("origin") != "development"
                    or installed["body"].get("package") != record["package"]):
                raise ValueError("Import this exact folder disabled before enabling it.")
            # action() verifies against this manager's pinned catalogue and uses
            # the installed revision, even if another import races our review.
            checkpoint(self.cancel)
            manager.action(identity, "enable", expected_revision=installed["revision"])
            return {"message": "Enabled. Open an episode, wait for Bridge to report, then find tabs."}
        self.submit(work)

    def mode_changed(self, enabled):
        if not self.current_account():
            return
        try:
            self.manager().developer_mode(enabled)
            self.owner.controller.integrations.checked = 0
            if not enabled:
                self.clear_targets()
        except ValueError as exc:
            self.notice.setText(str(exc))

    def target(self):
        index = self.targets.currentIndex()
        return self.targets.currentData(), self.target_receipts[index]["binding"]

    def target_changed(self, index):
        self.builder.targets.setCurrentIndex(index)
        self.builder.reset()
        self.cancel_picker()
        self.live_capture = None
        self.live_preview.clear()

    def clear_targets(self):
        self.targets.clear()
        self.builder.targets.clear()
        self.target_receipts.clear()
        self.target_changed(-1)

    def tab_changed(self):
        if self.tabs.currentWidget() is not self.builder:
            self.builder.live.setChecked(False)
        elif self.runtime:
            self.builder.show_mapping()

    def watch_tick(self):
        if self.target_receipts:
            service = self.owner.controller.extension_developer
            if not service.valid_capture(self.target_receipts[self.targets.currentIndex()], refresh=False):
                self.clear_targets()
                self.notice.setText("Browser page or authorization changed. Find tabs again.")
                return
        self.builder.tick()
        if self.picked and not self.owner.controller.extension_developer.valid_capture(self.picked, refresh=False):
            self.cancel_picker()
            self.live_preview.clear()
        if self.live_capture and not self.owner.controller.extension_developer.valid_capture(self.live_capture, refresh=False):
            self.live_capture = None
            self.live_preview.clear()
        if self.picker_id:
            result = self.owner.controller.extension_developer.result(self.picker_id, refresh=False)
            if result["status"] != "waiting":
                builder_pick = self.builder_pick
                self.cancel_picker()
                if result["status"] == "picked":
                    self.picked = result
                    self.live_capture = None
                    self.live_preview.clear()
                    if builder_pick:
                        self.builder.show_pick(result)
                    else:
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
        generation = self.generation
        service = self.owner.controller.extension_developer
        def work():
            found = service.targets(runtime.manifest["id"], runtime.plan_id, generation)
            return {"targets": found, "message": "Choose a matching tab. Inspection stays local until you save a fixture."}
        self.submit(work)

    def capture_snapshot(self):
        if not self.targets.currentData():
            self.notice.setText("Find and select an authorized browser tab first."); return
        try:
            runtime = self.project_runtime()
        except ValueError as exc:
            self.notice.setText(str(exc)); return
        tab, binding = self.target()
        self.submit(lambda: {"capture": self.owner.controller.extension_developer.capture(
            runtime.manifest["id"], runtime.plan_id, tab, self.generation, binding=binding),
            "message": "Captured declared values. Review the redacted snapshot and expected result before saving."})

    def pick_element(self, *, builder=False):
        if not self.targets.currentData():
            self.notice.setText("Find and select an authorized browser tab first."); return
        try:
            runtime = self.project_runtime()
        except ValueError as exc:
            self.notice.setText(str(exc)); return
        tab, binding = self.target()
        field = self.builder.field.currentData() if builder else self.picked_field.currentText()
        attribute = self.builder.read.currentText() if builder else "text"
        self.cancel_picker()
        epoch = self.picker_epoch
        def work():
            from ..core.extension_registry import checkpoint
            checkpoint(self.cancel)
            service = self.owner.controller.extension_developer
            identity = service.start_picker(runtime.manifest["id"], runtime.plan_id, tab, self.generation,
                                            binding=binding, field=field, attribute=attribute)
            if self.cancel.is_set():
                service.cancel(identity)
                checkpoint(self.cancel)
            return {"picker_id": identity, "picker_epoch": epoch, "builder_pick": builder,
                    "message": "Click a public element in the selected browser tab. Escape cancels; authorization lasts 60 seconds."}
        self.submit(work)

    def cancel_picker(self):
        self.picker_epoch += 1
        if self.picker_id:
            self.owner.controller.extension_developer.cancel(self.picker_id)
        self.picker_id = None
        self.picked = None
        self.builder.clear_selection()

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
        self.set_rule_draft(rules)
        self.tabs.setCurrentWidget(self.editor_page)
        self.notice.setText("Selector added to the editor. Review and save the draft, then rerun fixtures.")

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
        if not self.saved_project() or self.task.running:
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
        if not self.saved_project() or self.task.running:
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
