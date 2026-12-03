"""Account-bound registry browser and transactional integration management."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QComboBox, QListWidget, QListWidgetItem, QHBoxLayout, QPushButton, QLabel
from .workspace_widgets import AccountDialog
from .tasks import LatestTask
from ..core.integrations import IntegrationManager, version


class MarketplaceDialog(AccountDialog):
    def __init__(self, owner):
        super().__init__(owner, "Integration Marketplace")
        self.notice.setText("Reviewed declarative detectors · catalogue bundled with app updates · works offline")
        self.rows = []; self.sequence = 0
        bar = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search names, descriptions or hosts…")
        self.filter = QComboBox(); self.filter.addItems(["All integrations", "Installed", "Anime", "Reading", "Updates"])
        bar.addWidget(self.search, 1); bar.addWidget(self.filter); self.body.addLayout(bar)
        self.list = QListWidget(); self.list.setWordWrap(True); self.body.addWidget(self.list, 1)
        self.details = QLabel("Select an integration to view capabilities and trust details.")
        self.details.setWordWrap(True); self.details.setTextFormat(Qt.PlainText); self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.body.addWidget(self.details)
        self.versions = QComboBox(); self.versions.setAccessibleName("Reviewed package version"); self.body.addWidget(self.versions)
        self.actions = []
        for pairs in ((("Install / Update", "install"), ("Enable", "enable"), ("Disable", "disable"), ("Uninstall", "uninstall")),
                      (("Reinstall", "reinstall"), ("Reset settings", "reset"), ("Rollback", "rollback"))):
            row = QHBoxLayout()
            for label, command in pairs:
                button = QPushButton(label); button.clicked.connect(lambda checked=False, c=command: self.run(c))
                row.addWidget(button); self.actions.append(button)
            self.body.addLayout(row)
        self.search.textChanged.connect(self.render); self.filter.currentIndexChanged.connect(self.render)
        self.list.currentItemChanged.connect(self.selected)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.refresh()

    def manager(self):
        return IntegrationManager(self.owner.controller.reading_tracker.path, self.account)

    def catalogue_rows(self):
        from datetime import datetime
        rows = self.manager().available()
        runtime = self.owner.controller.integrations
        health = dict(runtime.health) if runtime.account == self.account else {}
        for row in rows:
            stamp = health.get(row["package"]["id"])
            if stamp and row["health"].startswith("Enabled"):
                row["health"] = "Enabled · last rule match "+datetime.fromtimestamp(stamp).strftime("%H:%M:%S")
        return rows

    def refresh(self):
        self.sequence += 1
        self.task.submit(self.sequence, lambda: {"rows": self.catalogue_rows()})

    def loaded(self, sequence, result):
        if sequence != self.sequence or not self.current_account(): return
        for button in self.actions: button.setEnabled(True)
        if result.get("error"):
            self.notice.setText(result["error"]); return
        self.rows = result["rows"]; self.render()
        if result.get("message"): self.notice.setText(result["message"])
        self.owner.controller.integrations.checked = 0

    def render(self):
        selected = self.list.currentItem()
        identity = selected.data(Qt.UserRole)["package"]["id"] if selected else None
        self.list.clear()
        query, category = self.search.text().casefold(), self.filter.currentText()
        for row in self.rows:
            package, installed = row["package"], row["installed"]
            if query not in " ".join([package["name"], package["description"], *package["hosts"]]).casefold(): continue
            if category == "Installed" and not row["is_installed"]: continue
            if category == "Anime" and package["kind"] != "anime-title": continue
            if category == "Reading" and package["kind"] != "reading-query": continue
            if category == "Updates" and not row["update_available"]: continue
            item = QListWidgetItem(f"{package['name']} · {package['version']}\n{row['health']}")
            item.setData(Qt.UserRole, row); self.list.addItem(item)
            if package["id"] == identity: self.list.setCurrentItem(item)
        if not self.list.currentItem() and self.list.count(): self.list.setCurrentRow(0)

    def selected(self, *_):
        item = self.list.currentItem(); self.versions.clear()
        if not item:
            self.details.setText("No matching integrations."); return
        row = item.data(Qt.UserRole); p = row["package"]
        installed = row["installed"]
        self.details.setText(f"{p['description']}\n\nAuthor: {p['author']} · License: {p['license']}\n"
            f"Hosts: {', '.join(p['hosts'])}\nCapability: {p['kind']} · no network, files or executable code\n"
            f"App: {p['min_app']}–{p['max_app']} · Extension ≥ {p['min_extension']}\n"
            f"Review: {row['reviewed']}\nSHA-256: {row['digest']}\n"
            f"Installed: {row['installed_version']} · {row['health']}")
        for identity, ver in sorted(self.manager().catalogue, key=lambda k: version(k[1]), reverse=True):
            if identity == p["id"]: self.versions.addItem(ver)

    def run(self, command):
        item = self.list.currentItem()
        if not item or self.task.running or not self.current_account(): return
        identity = item.data(Qt.UserRole)["package"]["id"]; target = self.versions.currentText()
        self.sequence += 1
        for button in self.actions: button.setEnabled(False)
        def work():
            manager = self.manager()
            if command == "install": manager.install(identity, target)
            else: manager.action(identity, command)
            return {"rows": self.catalogue_rows(), "message": f"{command.title()} completed. Detection reloads on its next tick."}
        self.task.submit(self.sequence, work)
