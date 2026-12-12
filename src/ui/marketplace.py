"""Account-bound Extensions marketplace, with separate capability/review dialogs."""
import threading
import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QHeaderView,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QTabBar, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QScrollArea, QPlainTextEdit,
)

from .workspace_widgets import AccountDialog
from .tasks import LatestTask
from ..core.integrations import IntegrationManager, version


class ExtensionDetailsDialog(AccountDialog):
    def __init__(self, market, row):
        super().__init__(market.owner, row["package"]["name"])
        self.market, self.row = market, row
        package = row["package"]
        self.notice.setText(row["health"])
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QScrollArea.NoFrame)
        content = QWidget(); content.setObjectName("surfaceContent")
        details = QVBoxLayout(content); details.setContentsMargins(0, 0, 8, 0)
        scroll.setWidget(content); self.body.addWidget(scroll, 1)
        information = QLabel(
            package["description"]+"\n\n"+
            f"Author: {package['author']} · License: {package['license']}\n"+
            f"Domains / inherited matchers: {', '.join(package['hosts'])}\n"+
            f"Capability: {package['kind']}\n"+
            ("Trusted native adapter · implementation updates require a desktop update.\n"
             if package["kind"] == "trusted-adapter" else "Declarative data · no scripts, shell or arbitrary network access.\n")+
            f"Application: {package['min_app']}–{package['max_app']}\n"+
            f"Browser bridge: ≥ {package['min_extension']}\n"+
            f"Evidence: {row['reviewed']}\n"+
            f"SHA-256: {row.get('package_sha256', row['digest'])}\n"+
            f"Installed: {row['installed_version']}")
        information.setTextFormat(Qt.PlainText); information.setWordWrap(True)
        information.setTextInteractionFlags(Qt.TextSelectableByMouse)
        details.addWidget(information)
        if package["kind"] == "anime-sdk":
            permissions = package["rules"]["manifest"]["permissions"]
            text = QLabel("Permissions: "+", ".join(permissions["capabilities"])+
                          "\nEmbedded player domains: "+", ".join(permissions.get("embedded_domains", [])))
            text.setTextFormat(Qt.PlainText); text.setWordWrap(True); details.addWidget(text)
        self.versions = QComboBox(); self.versions.setAccessibleName("Extension version")
        for target in row["versions"]:
            self.versions.addItem(target)
        self.versions.setCurrentText(package["version"])
        details.addWidget(self.versions)
        if row["is_installed"]:
            priority_bar = QHBoxLayout()
            self.priority = QSpinBox(); self.priority.setRange(-10000, 10000)
            self.priority.setAccessibleName("Extension priority (lower first)")
            self.priority.setValue(market.manager().preferences()["priorities"].get(package["id"], 0))
            priority_bar.addWidget(QLabel("Priority override (lower first)")); priority_bar.addWidget(self.priority)
            save_priority = QPushButton("Apply"); save_priority.clicked.connect(
                lambda: self.configure("priority", self.priority.value()))
            reset_priority = QPushButton("Restore default"); reset_priority.clicked.connect(lambda: self.configure("priority", None))
            priority_bar.addWidget(save_priority); priority_bar.addWidget(reset_priority); details.addLayout(priority_bar)
            host_bar = QHBoxLayout()
            self.host = QLineEdit(); self.host.setPlaceholderText("Exact host for preferred Extension")
            self.host.setAccessibleName("Preferred extension host")
            host_bar.addWidget(self.host, 1)
            prefer = QPushButton("Prefer for host"); prefer.clicked.connect(lambda: self.configure("prefer", self.host.text()))
            unprefer = QPushButton("Clear preference"); unprefer.clicked.connect(lambda: self.configure("unprefer", self.host.text()))
            host_bar.addWidget(prefer); host_bar.addWidget(unprefer); details.addLayout(host_bar)
            if package["kind"] == "anime-sdk":
                self.settings = QPlainTextEdit(json.dumps(row["installed"].get("settings", {}), indent=2))
                self.settings.setAccessibleName("Extension settings JSON")
                self.settings.setMaximumHeight(130); details.addWidget(self.settings)
                save_settings = QPushButton("Validate and save settings")
                save_settings.clicked.connect(lambda: self.configure("settings", self.settings.toPlainText()))
                details.addWidget(save_settings)
        runtime = market.owner.controller.integrations
        conflict = runtime.last_conflict if runtime.account == market.account else None
        if conflict and package["id"] in conflict["candidates"]:
            diagnostic = QLabel("Latest overlap: "+", ".join(conflict["candidates"])+"\nSelected: "+conflict["winner"])
            diagnostic.setTextFormat(Qt.PlainText); diagnostic.setWordWrap(True); details.addWidget(diagnostic)
        details.addStretch()
        for actions in (
                (("Install / Update", "install"), ("Enable", "enable"), ("Disable", "disable")),
                (("Uninstall", "uninstall"), ("Reinstall", "reinstall"), ("Rollback", "rollback"),
                 ("Cancel queued update", "cancel-update"))):
            bar = QHBoxLayout()
            for label, command in actions:
                button = QPushButton(label)
                button.setEnabled((command == "install" and not row.get("unavailable")) or
                                  (command != "install" and row["is_installed"]))
                button.clicked.connect(lambda checked=False, c=command: self.perform(c))
                bar.addWidget(button)
            self.body.addLayout(bar)

    def perform(self, command):
        if not self.current_account():
            return
        self.market.run(command, self.row, self.versions.currentText())
        self.accept()

    def configure(self, command, value):
        if not self.current_account():
            return
        identity = self.row["package"]["id"]
        def work():
            manager = self.market.manager()
            if command == "settings":
                from anipresence_sdk.validation import read_json
                manager.configure_settings(identity, read_json(value))
            elif command == "priority":
                manager.priority(identity, value)
            else:
                manager.prefer(value.strip().lower(), identity if command == "prefer" else None)
            return {"rows": self.market.catalogue_rows(), "message": "Extension preferences saved."}
        self.market.submit(work)
        self.accept()


class MarketplaceDialog(AccountDialog):
    def __init__(self, owner):
        super().__init__(owner, "Extensions")
        self.notice.setText("Official adapters and community Extensions")
        self.resize(1020, 760)
        self.rows = []
        self.sequence = 0
        self.cancel = threading.Event()
        self.actions = []
        self.children_dialogs = []
        navigation = QHBoxLayout()
        self.tabs = QTabBar(); self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        for title in ("Discover", "Installed", "Updates", "Developer"):
            self.tabs.addTab(title)
        navigation.addWidget(self.tabs, 1)
        self.create = QPushButton("Create Extension")
        self.create.setObjectName("primaryAction"); self.create.clicked.connect(self.create_extension)
        navigation.addWidget(self.create); self.body.addLayout(navigation)
        self.featured = QWidget(); cards = QHBoxLayout(self.featured); cards.setContentsMargins(0, 4, 0, 4)
        for title, description, identity in (
                ("Crunchyroll", "Official native adapter", "official-crunchyroll"),
                ("HiAnime", "Aliases and episode detection", "official-hianime"),
                ("Your custom sites", "Use your existing site settings", "official-custom-sites")):
            card = QPushButton(title+"\n"+description)
            card.setMinimumHeight(72)
            card.clicked.connect(lambda checked=False, key=identity: self.open_identity(key))
            cards.addWidget(card, 1)
        self.body.addWidget(self.featured)
        bar = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search Extensions, domains or authors…")
        self.filter = QComboBox(); self.filter.addItems(["All Extensions", "Official", "Community", "Development", "Enabled", "Disabled"])
        self.sort = QComboBox(); self.sort.addItems(["Name", "Recently installed", "Status"])
        bar.addWidget(self.search, 1); bar.addWidget(self.filter); bar.addWidget(self.sort)
        self.body.addLayout(bar)
        self.update_bar = QWidget(); update_layout = QVBoxLayout(self.update_bar); update_layout.setContentsMargins(0, 0, 0, 0)
        preferences = QHBoxLayout(); updates = QHBoxLayout()
        update_layout.addLayout(preferences); update_layout.addLayout(updates)
        self.channel = QComboBox(); self.channel.addItems(["stable", "preview"])
        self.channel.setAccessibleName("Extension update channel")
        self.defer = QCheckBox("Activate after playback"); self.defer.setChecked(True)
        self.automatic = QCheckBox("Automatic updates")
        self.check_updates = QPushButton("Check registries"); self.check_updates.clicked.connect(self.check_registries)
        self.update_all_button = QPushButton("Update all"); self.update_all_button.clicked.connect(self.update_all)
        self.cancel_button = QPushButton("Cancel"); self.cancel_button.clicked.connect(self.cancel.set)
        self.save_updates = QPushButton("Save preferences"); self.save_updates.clicked.connect(self.save_update_preferences)
        for widget in (self.channel, self.automatic, self.defer, self.save_updates):
            preferences.addWidget(widget)
        preferences.addStretch()
        for widget in (self.check_updates, self.update_all_button, self.cancel_button):
            updates.addWidget(widget)
        updates.addStretch()
        self.body.addWidget(self.update_bar)
        self.developer_bar = QWidget(); developer = QHBoxLayout(self.developer_bar); developer.setContentsMargins(0, 0, 0, 0)
        developer.addWidget(QLabel("AniPresence Plugin SDK · local projects and fixture testing"), 1)
        self.studio = QPushButton("Open Developer Studio"); self.studio.clicked.connect(self.open_studio)
        developer.addWidget(self.studio); self.body.addWidget(self.developer_bar)
        self.list = QTableWidget(0, 5)
        self.list.setHorizontalHeaderLabels(["Extension", "Publisher / author", "Version", "Status", "Type"])
        self.list.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.list.setShowGrid(False); self.list.verticalHeader().hide()
        self.list.horizontalHeader().setMinimumSectionSize(100)
        self.list.horizontalHeader().setMaximumSectionSize(300)
        self.list.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.list.verticalHeader().setDefaultSectionSize(44)
        self.list.setWordWrap(False)
        for column in range(1, 5):
            self.list.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeToContents)
        self.list.setAccessibleName("Extensions catalogue")
        self.list.itemActivated.connect(lambda *_: self.open_details())
        self.body.addWidget(self.list, 1)
        footer = QHBoxLayout()
        self.count = QLabel(); footer.addWidget(self.count, 1)
        details = QPushButton("View details"); details.clicked.connect(self.open_details)
        reload_button = QPushButton("Reload"); reload_button.clicked.connect(self.refresh)
        footer.addWidget(reload_button); footer.addWidget(details); self.body.addLayout(footer)
        self.actions = [self.create, self.check_updates, self.update_all_button, self.save_updates, reload_button, details, self.studio]
        self.tabs.currentChanged.connect(self.render)
        self.search.textChanged.connect(self.render)
        self.filter.currentIndexChanged.connect(self.render)
        self.sort.currentIndexChanged.connect(self.render)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.render()
        self.refresh()

    def manager(self):
        runtime = self.owner.controller.integrations
        return IntegrationManager(self.owner.controller.private_path, self.account,
                                  app_version=runtime.app_version, extension_version=runtime.extension_version)

    def catalogue_rows(self):
        from datetime import datetime
        manager = self.manager()
        rows = manager.available()
        runtime = self.owner.controller.integrations
        health = dict(runtime.health) if runtime.account == self.account else {}
        failures = dict(runtime.errors) if runtime.account == self.account else {}
        for row in rows:
            identity = row["package"]["id"]
            row["versions"] = sorted([target for key, target in manager.catalogue if key == identity], key=version, reverse=True)
            if not row["versions"]:
                row["versions"] = [row["package"]["version"]]
            if identity in failures and row["health"].startswith("Enabled"):
                row["health"] = "Needs attention · "+failures[identity]
            elif identity in health and row["health"].startswith("Enabled"):
                row["health"] = "Enabled · matched "+datetime.fromtimestamp(health[identity]).strftime("%H:%M")
            if (row.get("installed") or {}).get("pending"):
                row["health"] += " · update queued"
        if manager.remote:
            existing = {row["package"]["id"]: row for row in rows}
            for source, definition in manager.remote.sources.items():
                if definition["channel"] != manager.update_preferences()["channel"]:
                    continue
                try:
                    listing = manager.remote.listing(source)
                except ValueError:
                    continue
                for record in listing["packages"]:
                    identity = record["id"]
                    previous = existing.get(identity)
                    # A verified but incompatible release must not replace the
                    # compatible details row and trigger another automatic fetch.
                    if (identity, record["version"]) in manager.catalogue:
                        continue
                    if previous and (previous.get("source") != source or
                                     version(previous["package"]["version"]) >= version(record["version"])):
                        continue
                    raw = {"package": {"id": identity, "name": identity, "version": record["version"],
                            "description": "Download verified package metadata to inspect capabilities and compatibility.",
                            "author": record["publisher"], "hosts": [], "kind": "anime-sdk"},
                           "installed": previous["installed"] if previous else None,
                           "installed_version": previous["installed_version"] if previous else "No",
                           "is_installed": bool(previous and previous["is_installed"]),
                           "update_available": bool(previous and previous["is_installed"]),
                           "health": "Expired catalogue · display only" if listing["expired"] else "Signed metadata · fetch details",
                           "reviewed": "Signed registry · "+record["publisher"], "source": source,
                           "digest": record["sha256"], "package_sha256": record["sha256"],
                           "remote_only": True, "versions": [record["version"]]}
                    if previous:
                        rows.remove(previous)
                    rows.append(raw); existing[identity] = raw
        return rows

    def refresh(self):
        if self.task.running or not self.current_account():
            return
        self.submit(lambda: {"rows": self.catalogue_rows(), "preferences": self.manager().update_preferences()})

    def save_update_preferences(self):
        channel, defer, automatic = self.channel.currentText(), self.defer.isChecked(), self.automatic.isChecked()
        def work():
            manager = self.manager()
            manager.configure_updates(channel=channel, defer_playback=defer, automatic=automatic)
            self.owner.controller.extension_updates.wake()
            return {"preferences": manager.update_preferences(), "rows": self.catalogue_rows(),
                    "message": "Extension update preferences saved for this account."}
        self.submit(work)

    def submit(self, work):
        if self.task.running or not self.current_account():
            return
        self.cancel.clear()
        self.sequence += 1
        for button in self.actions:
            button.setEnabled(False)
        self.task.submit(self.sequence, work)

    def loaded(self, sequence, result):
        if sequence != self.sequence or not self.current_account():
            return
        for button in self.actions:
            button.setEnabled(True)
        if result.get("review"):
            review = result["review"]
            text = "\n".join(field+": "+", ".join(values) for field, values in review["changes"].items() if values)
            answer = QMessageBox.question(self, "Review extension permissions",
                review["id"]+"\n\n"+text+"\n\nPackage SHA-256:\n"+review["digest"]+"\n\nAllow these additions?")
            if answer == QMessageBox.Yes:
                self.run("install", review["row"], review["target"], review["digest"])
            return
        if result.get("error"):
            self.notice.setText(result["error"])
            return
        if "preferences" in result:
            self.channel.setCurrentText(result["preferences"]["channel"])
            self.defer.setChecked(result["preferences"]["defer_playback"])
            self.automatic.setChecked(result["preferences"]["automatic"])
        if "rows" in result:
            self.rows = result["rows"]
            self.render()
        if result.get("details"):
            self.open_details(result["details"])
        if result.get("message"):
            self.notice.setText(result["message"])
        self.owner.controller.integrations.checked = 0

    def selected(self):
        item = self.list.item(self.list.currentRow(), 0)
        return item.data(Qt.UserRole) if item else None

    def render(self, *_):
        row = self.selected()
        identity = row["package"]["id"] if row else None
        self.list.setRowCount(0)
        tab = self.tabs.tabText(self.tabs.currentIndex())
        self.featured.setVisible(tab == "Discover")
        self.update_bar.setVisible(tab == "Updates")
        self.developer_bar.setVisible(tab == "Developer")
        query, category = self.search.text().casefold(), self.filter.currentText()
        rows = []
        for row in self.rows:
            package, installed = row["package"], row["installed"]
            if query not in " ".join([package["name"], package["description"], package["author"], *package["hosts"]]).casefold():
                continue
            if tab == "Installed" and not row["is_installed"]:
                continue
            if tab == "Updates" and not row["update_available"] and not (installed or {}).get("pending"):
                continue
            if tab == "Developer" and not row.get("development"):
                continue
            official = row.get("official") or package["kind"] == "trusted-adapter"
            if category == "Official" and not official:
                continue
            if category == "Community" and (official or row.get("development")):
                continue
            if category == "Development" and not row.get("development"):
                continue
            if category == "Enabled" and not (installed or {}).get("enabled"):
                continue
            if category == "Disabled" and (not installed or installed.get("enabled")):
                continue
            rows.append(row)
        key = (lambda row: -(row["installed"] or {}).get("installed_at", 0)) if self.sort.currentText() == "Recently installed" else (
            (lambda row: row["health"]) if self.sort.currentText() == "Status" else lambda row: row["package"]["name"].casefold())
        for row in sorted(rows, key=key):
            package = row["package"]
            index = self.list.rowCount(); self.list.insertRow(index)
            kind = ("Official · desktop" if package["kind"] == "trusted-adapter" else
                    "Development" if row.get("development") else "Signed" if row.get("source") else "Bundled")
            for column, text in enumerate((package["name"], row.get("publisher", package["author"]),
                                           package["version"], row["health"], kind)):
                display = "Enabled" if column == 3 and text == "Enabled · awaiting a matching page" else text
                item = QTableWidgetItem(display)
                item.setToolTip(text)
                if column == 0:
                    item.setData(Qt.UserRole, row)
                self.list.setItem(index, column, item)
            if package["id"] == identity:
                self.list.selectRow(index)
        if self.list.currentRow() < 0 and self.list.rowCount():
            self.list.selectRow(0)
        messages = {"Updates": "No updates in this view. Check registries to refresh.",
                    "Developer": "Open Developer Studio to import a local project.",
                    "Installed": "No installed Extensions match these filters."}
        self.count.setWordWrap(True)
        self.count.setText(f"{len(rows)} Extensions" if rows else messages.get(tab, "No matching Extensions"))

    def open_identity(self, identity):
        row = next((row for row in self.rows if row["package"]["id"] == identity), None)
        if row:
            self.open_details(row)

    def open_details(self, row=None):
        row = row if isinstance(row, dict) else self.selected()
        if row and row.get("remote_only"):
            identity, target, source = row["package"]["id"], row["package"]["version"], row["source"]
            def work():
                manager = self.manager()
                record = manager.download(source, identity, target, self.cancel)
                details = dict(row, **record, remote_only=False)
                try:
                    manager.trusted(record["package"])
                    details["health"] = "Signed package · compatible"
                except ValueError as exc:
                    details.update(health=str(exc), unavailable=True)
                return {"rows": self.catalogue_rows(), "details": details}
            self.submit(work)
            return
        if row and self.current_account():
            dialog = ExtensionDetailsDialog(self, row)
            self.children_dialogs.append(dialog)
            dialog.setAttribute(Qt.WA_DeleteOnClose)
            dialog.finished.connect(lambda *_: self.children_dialogs.remove(dialog) if dialog in self.children_dialogs else None)
            dialog.show()

    def run(self, command, row=None, target=None, approved_digest=None):
        row = row or self.selected()
        if not row or self.task.running or not self.current_account():
            return
        identity = row["package"]["id"]
        target = target or row["package"]["version"]
        defer = self.defer.isChecked() and self.owner.controller._current is not None
        def work():
            from ..core.extension_registry import PermissionReview, checkpoint
            manager = self.manager()
            checkpoint(self.cancel)
            try:
                if command == "install":
                    manager.install(identity, target, approved_digest=approved_digest, cancel=self.cancel, defer=defer)
                else:
                    manager.action(identity, command)
            except PermissionReview as exc:
                return {"review": {"id": identity, "target": target, "digest": exc.digest, "changes": exc.changes, "row": row}}
            return {"rows": self.catalogue_rows(), "message": command.title()+" completed. Detection reloads on its next tick."}
        self.submit(work)

    def check_registries(self):
        channel, defer, automatic = self.channel.currentText(), self.defer.isChecked(), self.automatic.isChecked()
        def work():
            manager = self.manager()
            manager.configure_updates(channel=channel, defer_playback=defer, automatic=automatic)
            self.owner.controller.extension_updates.wake()
            if not manager.remote:
                return {"rows": self.catalogue_rows(),
                        "message": "No signed registry is configured. Official and installed Extensions remain available offline."}
            for identity, source in manager.remote.sources.items():
                if source["channel"] == channel:
                    manager.refresh_registry(identity, self.cancel)
            return {"rows": self.catalogue_rows(), "message": "Signed catalogues refreshed. Use Update all for installed Extensions."}
        self.submit(work)

    def update_all(self):
        channel, defer, automatic = self.channel.currentText(), self.defer.isChecked(), self.automatic.isChecked()
        def work():
            manager = self.manager()
            manager.configure_updates(channel=channel, defer_playback=defer, automatic=automatic)
            self.owner.controller.extension_updates.wake()
            result = manager.update_all(self.cancel, defer=lambda: defer and self.owner.controller._current is not None)
            return {"rows": self.catalogue_rows(), "message":
                    f"{len(result['updated'])} updated or queued · {len(result['review'])} need permission review · "
                    f"{len(result['failed'])} failed"+(" · cancelled" if result["cancelled"] else "")}
        self.submit(work)

    def create_extension(self):
        from .extension_studio import CreateExtensionDialog
        dialog = CreateExtensionDialog(self.owner)
        if dialog.exec() and dialog.project:
            self.open_studio(dialog.project)
        dialog.deleteLater()

    def open_studio(self, project=None):
        from .extension_studio import ExtensionStudioDialog
        dialog = ExtensionStudioDialog(self.owner, project if not isinstance(project, bool) else None)
        self.children_dialogs.append(dialog)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        def closed(*_):
            if dialog in self.children_dialogs:
                self.children_dialogs.remove(dialog)
            self.refresh()
        dialog.finished.connect(closed)
        dialog.show()

    def reject(self):
        self.cancel.set()
        self.task.cancel_pending()
        for dialog in list(self.children_dialogs):
            dialog.reject()
        super().reject()
