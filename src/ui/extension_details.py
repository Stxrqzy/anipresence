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

from .community import resources
from .extension_catalogue import LEGACY, domains, kind, status, summary
from .marketplace import button, label, stamp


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
        state = status(row)
        self.notice = self.paragraph(row["health"] if row["health"].startswith(state) else state+"   ·   "+row["health"])
        if identity in LEGACY:
            self.paragraph(summary(row))
        self.paragraph(package["description"])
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
        if (not row.get("unavailable") and not row.get("development") and not installed.get("pending")
                and (not installed or row["update_available"] or self.versions.count() > 1)):
            actions.append(("Install" if not installed else "Update" if row["update_available"] else "Install version", "install"))
        if installed:
            actions.extend([("Disable", "disable") if installed.get("enabled") else ("Enable", "enable"),
                            ("Uninstall", "uninstall")])
            if not row.get("unavailable") and not row.get("development") and not row.get("source"):
                actions.append(("Reinstall", "reinstall"))
            if installed.get("previous") and not installed.get("pending"):
                actions.append(("Rollback", "rollback"))
            if installed.get("pending"):
                actions.append(("Cancel queued update", "cancel-update"))
        for i, (title_text, command) in enumerate(actions):
            controls.addWidget(button(title_text, lambda checked=False, c=command: self.perform(c), i == 0), i//2, i%2)
        if row.get("development"):
            self.layout_box.addWidget(button("Open Developer Studio", lambda: page.open_studio(row.get("folder"))))
            if row.get("folder"):
                self.layout_box.addWidget(button("Validate and run fixtures", lambda: page.validate_project(row)))
                if installed:
                    self.layout_box.addWidget(button("Reload imported project", lambda: page.validate_project(row, True)))
        elif row.get("source") or row.get("official"):
            controls.addWidget(button("Check for Updates", lambda: page.check_registries(row)), len(actions)//2, len(actions)%2)
        self.diagnostics = self.section("Diagnostics")
        failure = row.get("last_error")
        self.paragraph(f"Last attempt: {stamp(row.get('attempted'))}\nLast extraction: {stamp(row.get('matched'))}\n"
                       + ("Last error: "+stamp(failure[0])+" · "+failure[1] if failure else "No recorded adapter errors.")
                       + "\nSession only. A match does not verify playback or AniList synchronization.")
        runtime = page.owner.controller.integrations
        conflict = runtime.last_conflict if runtime.account == page.account and not page.owner.controller.privacy.active() else None
        if conflict and identity in conflict["candidates"]:
            self.paragraph("Latest overlap: "+", ".join(conflict["candidates"])+"\nSelected: "+conflict["winner"])
        if installed.get("enabled"):
            self.layout_box.addWidget(button("Test Detection", lambda: page.test_detection(row)), 0, Qt.AlignmentFlag.AlignLeft)
        self.layout_box.addWidget(resources(self, "Report an issue or request support"), 0, Qt.AlignmentFlag.AlignLeft)
        self.section("Compatibility & permissions")
        self.paragraph(f"Domains / host families: {', '.join(domains(package))}\n"
                       f"AniPresence {package['min_app']} – {package['max_app']}  ·  Bridge ≥ {package['min_extension']}\n"
                       f"Installed: {row['installed_version']}  ·  {stamp(installed.get('installed_at'))}\n"
                       f"License: {package['license']}  ·  Evidence: {row['reviewed']}")
        if row.get("development"):
            self.paragraph(row.get("validation", "Imported snapshot")+"  ·  Last import: "+stamp(row.get("validated_at")))
        if package["kind"] == "anime-sdk":
            permissions = package["rules"]["manifest"]["permissions"]
            self.paragraph("Declarative rules · "+", ".join(permissions["capabilities"])+
                           "\nEmbedded player domains: "+(", ".join(permissions.get("embedded_domains", [])) or "None"))
        else:
            self.paragraph("Reads matching tab URL, title and playback state. Site metadata where exposed. "
                           "No player control permission is granted by this adapter.")
        self.paragraph("SHA-256: "+row.get("package_sha256", row["digest"]))
        if row.get("changelog"):
            self.section("Changelog")
            self.paragraph(row["changelog"])
        if installed:
            self.settings = self.section("Configuration")
            self.layout_box.addWidget(button("Reset settings and disable", lambda: self.perform("reset")))
            if identity == "official-custom-sites":
                self.layout_box.addWidget(button("Edit custom sites", self.edit_custom_sites))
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

    def edit_custom_sites(self):
        owner = self.page.owner
        owner._navigate(owner._settings_tab_index)
        owner.settings_search.clear()
        owner._custom_sites_section.expand()
        owner._settings_page.ensureWidgetVisible(owner.custom_host_edit)
        owner.custom_host_edit.setFocus()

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
