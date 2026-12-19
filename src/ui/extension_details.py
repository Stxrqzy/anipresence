"""Focused extension review and management inside the main page stack."""
import json

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .community import LINKS, open_resource, resources
from .extension_catalogue import LEGACY, domains, kind, prepare_popups, snapshot_only, status, summary
from .extension_health import guidance, health_state, stamp, timeline
from .marketplace import button, label


class ExtensionDetails(QScrollArea):
    def __init__(self, page, row):
        super().__init__()
        self.page, self.row = page, row
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        content = QWidget()
        content.setObjectName("surfaceContent")
        self.layout_box = QVBoxLayout(content)
        self.layout_box.setContentsMargins(2, 4, 12, 12)
        self.layout_box.setSpacing(12)
        self.setWidget(content)
        self.back_button = button("‹  Back to "+page.tabs.tabText(page.tab), page.back)
        self.layout_box.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignLeft)
        package = row["package"]
        installed = row["installed"] or {}
        identity = package["id"]
        title = QHBoxLayout()
        image = label()
        image.setPixmap(row["art"].pixmap(54, 54))
        title.addWidget(image)
        name = label(package["name"]+"\n"+kind(row)+"  ·  "+package["author"]+"  ·  "+package["version"], "sectionName")
        name.setWordWrap(True)
        title.addWidget(name, 1)
        self.layout_box.addLayout(title)
        self.notice = self.paragraph("")
        if identity in LEGACY:
            self.paragraph(summary(row))
        self.paragraph(package["description"])
        self.paragraph("Extension ID: "+identity)
        if row.get("publisher") and row["publisher"] != package["author"]:
            self.paragraph("Publisher: "+row["publisher"])
        self.versions = QComboBox()
        self.versions.setAccessibleName("Extension version")
        self.versions.addItems(row["versions"])
        self.versions.setCurrentText(package["version"])
        self.versions.textActivated.connect(self.review_version)
        self.layout_box.addWidget(self.versions)
        self.versions.setVisible(len(row["versions"]) > 1)
        controls = QGridLayout()
        controls.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.layout_box.addLayout(controls)
        actions = []
        if snapshot_only(row):
            actions.append(("Remove snapshot", "uninstall"))
        if (not row.get("unavailable") and not row.get("development") and not installed.get("pending")
                and package["version"] != row["installed_version"]):
            actions.append(("Restore" if not installed else "Update" if row["update_available"] else "Install version", "install"))
        if installed:
            actions.extend([("Disable", "disable") if installed.get("enabled") else ("Enable", "enable"),
                            ("Uninstall", "uninstall")])
            if (not row.get("unavailable") and not row.get("development") and not installed.get("pending")
                    and package["version"] == row["installed_version"]):
                actions.append(("Reinstall", "reinstall"))
            if installed.get("previous") and not installed.get("pending"):
                actions.append(("Rollback", "rollback"))
            if installed.get("pending"):
                actions.append(("Cancel queued update", "cancel-update"))
        for i, (title_text, command) in enumerate(actions):
            controls.addWidget(button(title_text, lambda checked=False, c=command: self.perform(c), i == 0), i//2, i%2)
        if row.get("update_target") and not installed.get("pending"):
            self.layout_box.addWidget(button("Review update to "+row["update_target"], lambda: page.review_update(row)))
        if row.get("development"):
            self.layout_box.addWidget(button("Open Developer Studio", lambda: page.open_studio(row.get("folder"))))
            if row.get("folder"):
                self.layout_box.addWidget(button("Validate and run fixtures", lambda: page.validate_project(row)))
                if installed:
                    self.layout_box.addWidget(button("Reload imported project", lambda: page.validate_project(row, True)))
        elif row.get("source") or row.get("official"):
            controls.addWidget(button("Check for Updates", lambda: page.check_registries(row)), len(actions)//2, len(actions)%2)
        self.diagnostics = self.section("Diagnostics")
        self.diagnostic_text = self.paragraph("")
        self.test = button("Test Detection", lambda: page.test_detection(row))
        self.test.setToolTip("Use open Bridge video reports. Does not change playback, tracking or presence.")
        self.copy = button("Copy Diagnostics", lambda: page.copy_diagnostics(row))
        self.copy.setEnabled(not page.private())
        diagnostic_controls = QGridLayout()
        diagnostic_controls.setAlignment(Qt.AlignmentFlag.AlignLeft)
        diagnostic_controls.addWidget(self.test, 0, 0)
        diagnostic_controls.addWidget(self.copy, 0, 1)
        report = "Report a broken community extension" if row.get("source") else "Report an app or bundled adapter issue"
        diagnostic_controls.addWidget(button("Report Issue", lambda: open_resource(self, LINKS[report])), 1, 0)
        diagnostic_controls.addWidget(resources(self, "Get Help"), 1, 1)
        self.restart = button("Restart Extension", lambda: page.restart_extension(identity))
        self.restart.setEnabled(bool(installed.get("enabled")) and not page.private())
        self.export = button("Export Diagnostics…", lambda: page.export_diagnostics(row))
        self.export.setEnabled(not page.private())
        diagnostic_controls.addWidget(self.restart, 2, 0)
        diagnostic_controls.addWidget(self.export, 2, 1)
        self.layout_box.addLayout(diagnostic_controls)
        self.refresh_diagnostics()
        self.section("Compatibility & permissions")
        runtime = page.owner.controller.integrations
        self.paragraph(f"Domains / host families: {', '.join(domains(package))}\n"
                       f"AniPresence {package['min_app']} – {package['max_app']}  ·  Bridge ≥ {package['min_extension']}\n"
                       f"Desktop: {runtime.app_version}  ·  Bundled Bridge: {runtime.extension_version}\n"
                       f"Installed: {row['installed_version']}  ·  {stamp(installed.get('installed_at'))}\n"
                       f"License: {package['license']}  ·  Evidence: {row['reviewed']}")
        if row.get("source"):
            self.paragraph("Registry: "+row["source"])
        if installed.get("previous"):
            self.paragraph("Rollback version: "+installed["previous"]["version"])
        if installed.get("pending"):
            self.paragraph("Queued version: "+installed["pending"]["package"]["version"])
        if row.get("development"):
            self.paragraph(row.get("validation", "Imported snapshot")+"  ·  Last import: "+stamp(row.get("validated_at")))
        if package["kind"] == "anime-sdk":
            permissions = package["rules"]["manifest"]["permissions"]
            self.paragraph("Declarative rules · "+", ".join(permissions["capabilities"])+
                           "\nEmbedded player domains: "+(", ".join(permissions.get("embedded_domains", [])) or "None"))
        elif package["kind"] == "anime-title":
            self.paragraph("Reads the page title and URL on the exact HTTPS hosts listed above.")
        else:
            self.paragraph("Reads matching tab URL, title and playback state. Site metadata where exposed. "
                           "No player control permission is granted by this adapter.")
        self.paragraph(("Package SHA-256: " if row.get("package_sha256") else "Descriptor SHA-256: ")
                       +(row.get("package_sha256") or row["digest"]))
        if row.get("changelog"):
            self.section("Changelog")
            self.paragraph(row["changelog"])
        if installed:
            self.settings = self.section("Configuration")
            self.layout_box.addWidget(button("Reset settings and disable", lambda: self.perform("reset")))
            self.paragraph("Priority override · lower values run first")
            self.priority = QSpinBox()
            self.priority.setAccessibleName("Extension priority")
            self.priority.setRange(-10000, 10000)
            self.priority.setValue(row.get("priority") or 0)
            priority = QHBoxLayout()
            priority.addWidget(self.priority)
            priority.addWidget(button("Apply", lambda: self.configure("priority", self.priority.value())))
            priority.addWidget(button("Restore default", lambda: self.configure("priority", None)))
            self.layout_box.addLayout(priority)
            if row.get("preferred"):
                self.paragraph("Preferred for: "+", ".join(row["preferred"]))
            self.host = QLineEdit()
            self.host.setPlaceholderText("Exact host, e.g. www.example.com")
            self.host.setAccessibleName("Preferred extension host")
            self.layout_box.addWidget(self.host)
            host = QHBoxLayout()
            host.addWidget(button("Prefer for host", lambda: self.configure("prefer", self.host.text())))
            host.addWidget(button("Clear preference", lambda: self.configure("unprefer", self.host.text())))
            self.layout_box.addLayout(host)
            if package["kind"] == "anime-sdk":
                editor = QPlainTextEdit(json.dumps(installed.get("settings", {}), indent=2))
                editor.setAccessibleName("Extension settings JSON")
                editor.setMinimumHeight(125)
                self.layout_box.addWidget(editor)
                self.layout_box.addWidget(button("Validate and save settings",
                                                 lambda: self.configure("settings", editor.toPlainText())))
        self.layout_box.addStretch()
        prepare_popups(self)

    def refresh_diagnostics(self):
        row = self.row
        self.test.setEnabled(bool(self.page.can_test(row)))
        state = status(row)
        detail = health_state(row) if row["health"].startswith("Enabled") else row["health"]
        self.notice.setText(detail if detail.startswith(state) else state+"   ·   "+detail)
        if snapshot_only(row):
            self.notice.setText("Not installed · Saved development snapshot")
            text = "Import the project again to use it. Removing the snapshot keeps your original files."
        elif not row["is_installed"]:
            text = "Restore this extension to start detection."
        elif row.get("private") or self.page.private():
            text = "Session diagnostics are hidden in private modes."
        else:
            text = f"{health_state(row)} · {guidance(row, include_check=False)}\n{timeline(row)}\nCurrent session only."
            owner = self.page.owner
            sample = owner.controller.integrations.extracted(self.page.account, row["package"]["id"])
            if sample:
                text += "\nLast extraction: " + sample
        self.diagnostic_text.setText(text)

    def section(self, title):
        heading = label(title, "sectionName")
        self.layout_box.addWidget(heading)
        return heading

    def paragraph(self, text):
        widget = label(text, "muted")
        widget.setWordWrap(True)
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.layout_box.addWidget(widget)
        return widget

    def focus_section(self, name):
        QTimer.singleShot(0, self, lambda: self.ensureWidgetVisible(getattr(self, name)))

    def perform(self, command):
        self.page.run(command, self.row, self.row["package"]["version"])

    def review_version(self, target):
        current = self.row["package"]["version"]
        if target != current:
            self.versions.setCurrentText(current)
            self.page.review_version(self.row, target)

    def configure(self, command, value):
        page = self.page
        identity = self.row["package"]["id"]

        def work():
            manager = page.manager()
            if command == "settings":
                from anipresence_sdk.validation import read_json
                manager.configure_settings(identity, read_json(value))
            elif command == "priority":
                manager.priority(identity, value)
            else:
                manager.prefer(value.strip().lower(), identity if command == "prefer" else None)
            return {"rows": page.catalogue_rows(), "changed": True, "message": "Extension preferences saved."}

        page.submit(work)
