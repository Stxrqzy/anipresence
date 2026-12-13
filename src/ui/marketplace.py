"""Native, account-bound Extensions workspace. Registry access is always asynchronous."""
import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabBar,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..core.integrations import IntegrationManager, version
from .community import open_resource, resources
from .extension_catalogue import (
    LEGACY,
    CatalogueTable,
    FeaturedCard,
    artwork,
    domains,
    kind,
    palette,
    status,
)
from .modern import navigation_icon
from .tasks import LatestTask


def stamp(value):
    try:
        return datetime.fromtimestamp(value).strftime("%d %b %Y, %H:%M") if value else "Never"
    except (ValueError, TypeError, OverflowError, OSError):
        return "Unknown"


def label(text="", style=""):
    result = QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setObjectName(style)
    return result


def button(text, callback, primary=False):
    result = QPushButton(text)
    result.clicked.connect(callback)
    result.setObjectName("primaryAction" if primary else "extensionAction")
    result.setCursor(Qt.CursorShape.PointingHandCursor)
    return result


class ExtensionsPage(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setObjectName("extensionsPage")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.account = owner.controller.active_anilist_account
        self.generation = owner.controller._account_generation
        self.sequence = 0
        self.cancel = threading.Event()
        self.closed = False
        self.checking_desktop = False
        self.retry_action = self.refresh
        self.privacy_epoch = owner.controller.privacy.epoch
        self.rows = []
        self.states = [("", 0, 0, 0, None) for _ in range(4)]
        self.outer_offsets = [0] * 4
        self.tab = 0
        self.children_dialogs = []
        self.details = None
        self.loaded_once = False
        self.community_state = "unchecked"
        self.logs = []
        self.validation = {}
        self.task = LatestTask(self)
        self.task.completed.connect(self.loaded)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(180)
        self.save_timer.timeout.connect(self.save_update_preferences)
        self.body = QVBoxLayout(self)
        self.body.setSpacing(12)
        header = QHBoxLayout()
        header.setSpacing(13)
        self.symbol = label()
        header.addWidget(self.symbol)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label("Extensions", "pageName"))
        self.subtitle = label("Official adapters and community extensions.", "muted")
        self.subtitle.setWordWrap(True)
        titles.addWidget(self.subtitle)
        header.addLayout(titles, 1)
        self.help_button = resources(self, "Community")
        header.addWidget(self.help_button)
        self.create_button = button("Create Extension", self.create_extension, True)
        self.create_button.setAccessibleName("Create Extension")
        header.addWidget(self.create_button)
        self.body.addLayout(header)
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.setAccessibleName("Extension views")
        for title in ("Discover", "Installed", "Updates", "Developer"):
            self.tabs.addTab(title)
        self.body.addWidget(self.tabs)
        self.feedback = QWidget()
        feedback = QHBoxLayout(self.feedback)
        feedback.setContentsMargins(0, 0, 0, 0)
        self.notice = label("", "muted")
        self.notice.setWordWrap(True)
        feedback.addWidget(self.notice, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedSize(95, 6)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Extension operation in progress")
        feedback.addWidget(self.progress)
        self.retry = button("Retry", lambda: self.retry_action())
        self.cancel_button = button("Cancel", self.cancel.set)
        self.dismiss = button("Dismiss", self.feedback.hide)
        for widget in (self.retry, self.cancel_button, self.dismiss):
            feedback.addWidget(widget)
        self.feedback.hide()
        self.body.addWidget(self.feedback)
        self.stack = QStackedWidget()
        self.body.addWidget(self.stack, 1)
        self.browse = QScrollArea()
        self.browse.setFrameShape(QFrame.NoFrame)
        self.browse.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("surfaceContent")
        self.browse.setWidget(content)
        self.stack.addWidget(self.browse)
        self.pane = pane = QVBoxLayout(content)
        pane.setContentsMargins(0, 0, 0, 0)
        pane.setSpacing(12)
        self.featured = QWidget()
        feature = QVBoxLayout(self.featured)
        feature.setContentsMargins(0, 0, 0, 0)
        feature.addWidget(label("Featured", "sectionName"))
        cards = QHBoxLayout()
        cards.setSpacing(12)
        feature.addLayout(cards)
        self.cards = [FeaturedCard(self) for _ in range(3)]
        for card in self.cards:
            cards.addWidget(card, 1)
        pane.addWidget(self.featured)
        self.update_bar = QFrame()
        self.update_bar.setObjectName("panel")
        self.update_grid = QGridLayout(self.update_bar)
        self.update_grid.setContentsMargins(14, 10, 14, 10)
        self.channel = QComboBox()
        self.channel.addItems(["stable", "preview"])
        self.channel.setAccessibleName("Extension update channel")
        self.channel_label = label("Update channel")
        self.automatic = QCheckBox("Automatic updates")
        self.defer = QCheckBox("Defer during playback")
        self.defer.setChecked(True)
        self.defer.setToolTip("Queue signed updates until the current playback session ends.")
        self.check_updates = button("Check for Updates", self.check_registries)
        self.update_all_button = button("Update All", self.update_all, True)
        self.checked = label("Last checked: Never", "muted")
        self.checked.setWordWrap(True)
        pane.addWidget(self.update_bar)
        self.developer_bar = QWidget()
        self.dev_grid = QGridLayout(self.developer_bar)
        self.dev_grid.setContentsMargins(0, 0, 0, 0)
        self.studio = button("Open Developer Studio", self.open_studio)
        self.import_button = button("Import", self.import_project)
        self.docs = button("Offline SDK Guide", self.documentation)
        self.log_button = button("Logs", self.show_logs)
        pane.addWidget(self.developer_bar)
        self.count = label("", "sectionName")
        pane.addWidget(self.count)
        self.tools = QWidget()
        self.bar = QGridLayout(self.tools)
        self.bar.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search_icon = label()
        self.search_icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.search_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.search.setTextMargins(21, 0, 0, 0)
        search_layout = QHBoxLayout(self.search)
        search_layout.setContentsMargins(9, 0, 0, 0)
        search_layout.addWidget(self.search_icon)
        search_layout.addStretch()
        self.search.setAccessibleName("Search extensions, authors and domains")
        self.filter = QComboBox()
        self.filter.setAccessibleName("Filter extensions")
        self.filter.addItems(["All Extensions", "Official", "Community", "Development", "Enabled",
                              "Disabled", "Not installed", "Outdated", "Incompatible", "Malfunctioning", "Blocked"])
        self.sort = QComboBox()
        self.sort.setAccessibleName("Sort extensions")
        self.sort.addItems(["Name", "Recently installed", "Status", "Publisher"])
        self.reload_button = button("Refresh", self.refresh_view)
        pane.addWidget(self.tools)
        self.results = QStackedWidget()
        self.results.setMinimumHeight(128)
        self.list = CatalogueTable(self)
        self.results.addWidget(self.list)
        self.empty = QFrame()
        self.empty.setObjectName("panel")
        empty = QVBoxLayout(self.empty)
        empty.addStretch()
        self.empty_icon = label()
        self.empty_title = label("", "sectionName")
        self.empty_text = label("", "muted")
        self.empty_text.setWordWrap(True)
        for widget in (self.empty_icon, self.empty_title, self.empty_text):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.addWidget(widget)
        self.empty_action = button("Create Extension", self.create_extension, True)
        empty.addWidget(self.empty_action, 0, Qt.AlignmentFlag.AlignHCenter)
        self.community_action = button("Refresh Marketplace", self.check_registries, True)
        empty.addWidget(self.community_action, 0, Qt.AlignmentFlag.AlignHCenter)
        empty.addStretch()
        self.results.addWidget(self.empty)
        pane.addWidget(self.results, 1)
        self.tabs.currentChanged.connect(self.change_tab)
        self.search.textChanged.connect(self.filter_changed)
        self.filter.currentIndexChanged.connect(self.filter_changed)
        self.sort.currentIndexChanged.connect(self.filter_changed)
        self.channel.currentIndexChanged.connect(self.schedule_save)
        self.automatic.toggled.connect(self.schedule_save)
        self.defer.toggled.connect(self.schedule_save)
        for key, callback in (("Ctrl+F", self.focus_search), ("Escape", self.back), ("F5", self.refresh_view)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback)
        self.layout_mode = None
        self.apply_theme()
        self.arrange()
        self.refresh()
        self.populate()

    def current_account(self):
        return not self.closed and self.generation == self.owner.controller._account_generation

    def privacy_changed(self):
        epoch = self.owner.controller.privacy.epoch
        if epoch == self.privacy_epoch or not self.current_account():
            return
        self.privacy_epoch = epoch
        self.back()
        self.logs.clear()
        self.rows.clear()
        self.loaded_once = False
        self.populate()
        self.refresh()

    def apply_theme(self):
        self.ink = palette(self.owner)
        c = {key: color.name() for key, color in self.ink.items()}
        self.symbol.setPixmap(navigation_icon(9, c["highlight"]).pixmap(38, 38))
        self.create_button.setIcon(navigation_icon(8, "#ffffff"))
        self.create_button.setIconSize(QSize(18, 18))
        self.search.setPlaceholderText("Search extensions…")
        self.reload_button.setIcon(navigation_icon(12, c["muted"]))
        self.reload_button.setText("")
        for i, icon in enumerate((1, 9, 12, 11)):
            self.tabs.setTabIcon(i, navigation_icon(icon, c["muted"]))
        self.search_icon.setPixmap(navigation_icon(1, c["muted"]).pixmap(17, 17))
        self.setStyleSheet(f"""
            QWidget#extensionsPage QLabel {{ color:{c['text']}; background:transparent; border:none; padding:0; }}
            QWidget#extensionsPage QLabel#pageName {{ font-size:29px; font-weight:700; }}
            QWidget#extensionsPage QLabel#sectionName {{ font-size:18px; font-weight:650; }}
            QWidget#extensionsPage QLabel#muted {{ color:{c['muted']}; font-size:14px; }}
            QWidget#extensionsPage QTabBar {{ background:transparent; border-bottom:1px solid {c['edge']}; }}
            QWidget#extensionsPage QTabBar::tab {{ background:transparent; color:{c['muted']};
                font-size:15px; font-weight:600; margin:0 8px 0 0; padding:10px 12px;
                border:none; border-bottom:2px solid transparent; border-radius:0; }}
            QWidget#extensionsPage QTabBar::tab:selected {{ color:{c['highlight']}; border-bottom-color:{c['accent']}; }}
            QWidget#extensionsPage QTabBar::tab:hover {{ color:{c['text']}; }}
            QWidget#extensionsPage QFrame#panel, QWidget#extensionsPage QTableView {{
                background:{c['surface']}; border:1px solid {c['edge']}; border-radius:12px; }}
            QWidget#extensionsPage QHeaderView::section {{ background:{c['surface']}; color:{c['muted']};
                font-weight:600; padding:10px 12px; border:none; border-bottom:1px solid {c['edge']}; }}
            QWidget#extensionsPage QPushButton, QWidget#extensionsPage QComboBox, QWidget#extensionsPage QLineEdit {{
                min-height:{36 if self.owner.cfg.data.tv_mode or self.owner.cfg.data.touch_mode == 'always' else 30}px;
                padding:3px 12px; border-radius:9px; }}
            QWidget#extensionsPage QComboBox {{ padding-right:28px; }}
            QWidget#extensionsPage QPushButton#featuredCard {{ min-height:126px; max-height:126px; padding:0; }}
            QWidget#extensionsPage QPushButton:disabled {{ color:{c['muted']}; background:{c['surface']};
                border:1px solid {c['edge']}; }}
            QWidget#extensionsPage QPushButton:focus, QWidget#extensionsPage QTableView:focus,
            QWidget#extensionsPage QTabBar:focus, QWidget#extensionsPage QLineEdit:focus,
            QWidget#extensionsPage QComboBox:focus {{ border:1px solid {c['highlight']}; }}
        """)
        self.empty_icon.setPixmap(navigation_icon((1, 9, 10, 11)[self.tab], c["highlight"]).pixmap(46, 46))
        self.list.viewport().update()
        for card in self.cards:
            card.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def arrange(self):
        narrow = self.width() < 660
        short = self.height() < 535
        tiny = self.width() < 480
        mode = narrow, short, tiny, self.width() < 815
        if self.layout_mode != mode:
            self.layout_mode = mode
            self.body.setContentsMargins(4 if narrow else 14, 4 if short else 12, 4 if narrow else 14, 6)
            self.body.setSpacing(6 if short else 12)
            self.symbol.setVisible(not tiny)
            self.help_button.setText("Help" if narrow else "Community")
            self.create_button.setText("Create" if narrow else "Create Extension")
            self.subtitle.setVisible(not (short and tiny))
            for grid in (self.bar, self.dev_grid, self.update_grid):
                while grid.count():
                    grid.takeAt(0)
            self.bar.addWidget(self.search, 0, 0, 1, 3 if narrow else 1)
            for i, widget in enumerate((self.filter, self.sort, self.reload_button)):
                self.bar.addWidget(widget, int(narrow), i if narrow else i+1)
            self.bar.setColumnStretch(0, 1)
            for i, widget in enumerate((self.studio, self.import_button, self.docs, self.log_button)):
                self.dev_grid.addWidget(widget, i//2 if narrow else 0, i%2 if narrow else i)
            if self.width() < 815:
                self.update_grid.addWidget(self.channel_label, 0, 0)
                self.update_grid.addWidget(self.channel, 0, 1)
                self.update_grid.addWidget(self.automatic, 1, 0)
                self.update_grid.addWidget(self.defer, 1, 1)
                self.update_grid.addWidget(self.checked, 2, 0, 1, 2)
                self.update_grid.addWidget(self.check_updates, 3, 0)
                self.update_grid.addWidget(self.update_all_button, 3, 1)
            else:
                for i, widget in enumerate((self.channel_label, self.channel, self.automatic, self.defer)):
                    self.update_grid.addWidget(widget, 0, i)
                self.update_grid.addWidget(self.checked, 1, 0, 1, 2)
                self.update_grid.addWidget(self.check_updates, 1, 2)
                self.update_grid.addWidget(self.update_all_button, 1, 3)
        self.arrange_cards()

    def arrange_cards(self):
        self.featured.setVisible(self.tab == 0 and self.height() >= 535 and bool(self.cards[0].row))
        for i, card in enumerate(self.cards):
            card.setVisible(bool(card.row) and i < max(1, self.width()//265))

    def focus_search(self):
        self.back()
        if self.tools.isVisible():
            self.search.setFocus()
            self.search.selectAll()

    def change_tab(self, tab):
        self.back()
        old = self.selected()
        self.outer_offsets[self.tab] = self.browse.verticalScrollBar().value()
        self.states[self.tab] = (self.search.text(), self.filter.currentIndex(), self.sort.currentIndex(),
                                 self.list.verticalScrollBar().value(), old["package"]["id"] if old else None)
        self.tab = tab
        query, category, sort, offset, identity = self.states[tab]
        with QSignalBlocker(self.search), QSignalBlocker(self.filter), QSignalBlocker(self.sort):
            self.search.setText(query)
            self.filter.setCurrentIndex(category)
            self.sort.setCurrentIndex(sort)
        self.empty_icon.setPixmap(navigation_icon((1, 9, 10, 11)[tab], self.ink["highlight"].name()).pixmap(46, 46))
        if not self.task.running:
            self.feedback.hide()
        self.populate(offset, identity)
        self.browse.verticalScrollBar().setValue(self.outer_offsets[tab])

    def filter_changed(self, *_):
        self.populate(0)

    def refresh_view(self):
        if self.task.running or self.save_timer.isActive():
            return
        if self.tab in (0, 2):
            self.check_registries()
        else:
            self.refresh()

    def selected(self):
        return self.list.currentIndex().data(Qt.ItemDataRole.UserRole)

    def populate(self, offset=None, identity=None):
        tab = self.tab
        tip = "Refresh signed Marketplace" if tab in (0, 2) else "Refresh local catalogue and diagnostics"
        self.reload_button.setAccessibleName(tip)
        self.reload_button.setToolTip(tip)
        scroll = self.list.verticalScrollBar()
        if offset is None:
            offset = scroll.value()
            selected = self.selected()
            identity = selected["package"]["id"] if selected else None
        self.update_bar.setVisible(tab == 2)
        self.developer_bar.setVisible(tab == 3)
        query, category = self.search.text().strip().casefold(), self.filter.currentText()
        available, rows = [], []
        for row in self.rows:
            package, installed = row["package"], row["installed"]
            if tab == 1 and not row["is_installed"]:
                continue
            if tab == 2 and not (row["update_available"] or (installed or {}).get("pending")):
                continue
            if tab == 3 and not row.get("development"):
                continue
            available.append(row)
            if query not in " ".join([package["name"], package["id"], package["author"], package["description"],
                                       row.get("publisher", ""), *domains(package)]).casefold():
                continue
            allowed = ["All Extensions", kind(row), status(row)]
            if row["is_installed"]:
                allowed.append("Enabled" if installed.get("enabled") else "Disabled")
            else:
                allowed.append("Not installed")
            if category in allowed:
                rows.append(row)
        key = (lambda row: row["package"]["name"].casefold(),
               lambda row: -(row["installed"] or {}).get("installed_at", 0),
               status, lambda row: row.get("publisher", row["package"]["author"]).casefold())[self.sort.currentIndex()]
        rows.sort(key=key)
        self.list.catalogue.replace(rows, tab)
        self.list.arrange()
        if rows:
            index = next((i for i, row in enumerate(rows) if row["package"]["id"] == identity), 0)
            self.list.selectRow(index)
        total = len(available)
        community = tab == 0 and category == "Community"
        self.count.setText(("Community Marketplace" if community else "All Extensions", f"Installed Extensions ({total})",
                            f"Available Updates ({total})", f"Local Projects ({total})")[tab])
        self.count.setVisible(tab < 2 or total > 0)
        self.tools.setVisible(tab < 2 or total > 0)
        self.results.setCurrentWidget(self.list if rows else self.empty)
        self.empty_action.setVisible(tab == 3 and not total and self.loaded_once)
        community_empty = community and self.loaded_once and not any(kind(r) == "Community" for r in available)
        self.community_action.setVisible(community_empty and self.community_state != "unconfigured")
        if not rows:
            if not self.loaded_once:
                title, text = ("Loading extensions…", "") if self.task.running else ("Catalogue unavailable", "Refresh to try again.")
            elif community_empty:
                title, text = {
                    "unchecked": ("Community Marketplace", "Refresh to load the signed catalogue. Bundled adapters are under Official."),
                    "unconfigured": ("No registry for this channel", "Choose stable in Updates to browse community extensions."),
                    "expired": ("Catalogue expired", "Refresh to check for a signed renewal. Bundled adapters still work offline."),
                    "empty": ("No community extensions yet", "The signed catalogue is empty. Use Community to request a site or submit an extension."),
                    "available": ("No additional extensions", "No new community entries are available for this profile."),
                }[self.community_state]
            elif total:
                title, text = "No matching extensions", "Try another search or change the filter."
            else:
                title, text = (
                    ("No extensions available", "Refresh the local catalogue or check your registry connection."),
                    ("No installed extensions", "Explore the Discover tab to install an extension."),
                    ("No updates available", "No newer compatible versions in the current catalogue."),
                    ("No local extensions yet", "Create your first extension or import an existing project."),
                )[tab]
            self.empty_title.setText(title)
            self.empty_text.setText(text)
        self.update_all_button.setEnabled(not self.save_timer.isActive() and any(
            r.get("source") and not r.get("unavailable") and r["update_available"]
            and not (r["installed"] or {}).get("pending") for r in self.rows))
        featured = [r for r in rows if r["package"]["id"] not in LEGACY and not r.get("unavailable")
                    and not r.get("development") and not r.get("remote_only")]
        featured.sort(key=lambda r: (not r["update_available"], r["is_installed"], -r.get("matched", 0),
                                     r.get("rank", 999)))
        for i, card in enumerate(self.cards):
            card.bind(featured[i] if tab == 0 and i < len(featured) else None)
        self.arrange_cards()
        self.pane.activate()
        self.list.doItemsLayout()
        scroll.setValue(offset)

    def manager(self):
        runtime = self.owner.controller.integrations
        return IntegrationManager(self.owner.controller.private_path, self.account,
                                  app_version=runtime.app_version, extension_version=runtime.extension_version)

    def catalogue_rows(self, manager=None):
        manager = manager or self.manager()
        rows = manager.available()
        priorities = manager.preferences()["priorities"]
        from ..browser.official import packages
        order = {identity: index for index, identity in enumerate(packages())}
        runtime = self.owner.controller.integrations
        visible = (runtime.account == self.account and not self.owner.controller.privacy.active()
                   and not self.owner.cfg.data.privacy_mode)
        health = dict(runtime.health) if visible else {}
        failures = dict(runtime.errors) if visible else {}
        attempts = dict(runtime.attempts) if visible else {}
        errors = dict(runtime.last_errors) if visible else {}
        with manager.store.connect() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='development_artwork'").fetchone():
                for row in rows:
                    if row.get("development"):
                        art = db.execute("SELECT icon,changes FROM development_artwork WHERE owner=? AND identity=? AND digest=?",
                                         (manager.store.owner, row["package"]["id"], row.get("package_sha256"))).fetchone()
                        if art:
                            row.update(icon=art["icon"], changelog=art["changes"])
        versions: dict[str, dict[str, dict]] = {}
        for (key, target), record in manager.catalogue.items():
            versions.setdefault(key, {})[target] = record
        for row in rows:
            identity = row["package"]["id"]
            row.update(rank=order.get(identity, 999), priority=priorities.get(identity),
                       matched=health.get(identity, 0), attempted=attempts.get(identity), last_error=errors.get(identity))
            if row.get("development"):
                row["validation"] = self.validation.get(identity, f"{row['fixtures']} fixtures passed at import"
                                                       if row.get("fixtures") is not None else "Imported snapshot")
            if row.get("desktop_update"):
                row["changelog"] = "1.0.1 · Session diagnostics and revised detection rules. Included since AniPresence 4.0.1."
            elif row.get("official"):
                row["changelog"] = row["package"]["version"]+" · "+row["package"]["description"]
            candidates = versions.get(identity, {})
            row["versions"] = [row["package"]["version"]]
            if len(candidates) > 1:
                for target, candidate in candidates.items():
                    if target in row["versions"]:
                        continue
                    try:
                        manager.trusted(candidate["package"])
                    except ValueError:
                        continue
                    row["versions"].append(target)
                row["versions"].sort(key=version, reverse=True)
            if identity in failures and row["health"].startswith("Enabled"):
                row["health"] = "Needs attention · "+failures[identity]
            elif identity in health and row["health"].startswith("Enabled"):
                row["health"] = "Enabled · matched "+datetime.fromtimestamp(health[identity]).strftime("%H:%M")
            if (row.get("installed") or {}).get("pending"):
                row["health"] += " · update queued"
            current = candidates.get(row["installed_version"])
            if current and row["installed_version"] != row["package"]["version"]:
                row["current"] = dict(row, **current, versions=[row["installed_version"]], update_available=False)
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
                    if listing["expired"] and previous:
                        continue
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
                           "remote_only": True, "unavailable": listing["expired"], "versions": [record["version"]]}
                    if previous:
                        raw["current"] = previous.get("current", previous)
                        raw["icon"] = previous.get("icon")
                        if previous["is_installed"]:
                            raw["package"]["name"] = previous["package"]["name"]
                            raw["health"] = previous["health"]
                        rows.remove(previous)
                    rows.append(raw); existing[identity] = raw
        return rows

    def snapshot(self):
        manager = self.manager()
        state = (manager.store.get("workspace", "extension_update_state") or {}).get("body", {})
        preferences = manager.update_preferences()
        channel = preferences["channel"]
        checked = state.get("checked_at") if state.get("channel") == channel else None
        sources = [key for key, source in manager.remote.sources.items()
                   if source["channel"] == channel] if manager.remote else []
        listings = []
        for key in sources:
            try:
                listings.append(manager.remote.listing(key))
            except ValueError:
                continue
        community = ("unconfigured" if not sources else "unchecked" if len(listings) < len(sources)
                     else "expired" if any(item["expired"] for item in listings)
                     else "available" if any(item["packages"] for item in listings) else "empty")
        return {"rows": self.catalogue_rows(manager), "preferences": preferences, "checked": checked,
                "configured": bool(sources), "community": community}

    def refresh(self, *_):
        if self.task.running or not self.current_account():
            return
        self.submit(self.snapshot, "Loading extensions…", quiet=self.loaded_once)

    def schedule_save(self, *_):
        self.check_updates.setEnabled(False)
        self.update_all_button.setEnabled(False)
        self.save_timer.start()

    def save_update_preferences(self):
        if self.task.running:
            self.save_timer.start()
            return
        self.save_timer.stop()
        channel, defer, automatic = self.channel.currentText(), self.defer.isChecked(), self.automatic.isChecked()
        def work():
            manager = self.manager()
            manager.configure_updates(channel=channel, defer_playback=defer, automatic=automatic)
            self.owner.controller.extension_updates.wake()
            return self.snapshot()
        self.submit(work, "Saving preferences…")

    def message(self, text, error=False):
        self.notice.setText(text)
        self.feedback.setVisible(bool(text))
        self.retry.setVisible(error)
        self.dismiss.setVisible(not self.task.running)
        self.progress.setVisible(self.task.running)
        self.cancel_button.setVisible(self.task.running and self.cancellable)

    def submit(self, work, title="Applying changes…", *, quiet=False, cancellable=False, retry=None):
        if self.task.running or not self.current_account():
            return
        self.sequence += 1
        self.task_epoch = self.owner.controller.privacy.epoch
        self.retry_action = retry or self.refresh
        self.cancel.clear()
        self.cancellable = cancellable
        self.update_bar.setEnabled(False)
        self.developer_bar.setEnabled(False)
        self.create_button.setEnabled(False)
        self.reload_button.setEnabled(False)
        self.community_action.setEnabled(False)
        self.task.submit(self.sequence, work)
        if not quiet:
            self.message(title)

    def loaded(self, sequence, result):
        if sequence != self.sequence or not self.current_account():
            return
        for widget in (self.update_bar, self.developer_bar, self.create_button, self.reload_button, self.community_action):
            widget.setEnabled(True)
        self.check_updates.setEnabled(not self.save_timer.isActive())
        self.message("")
        if self.task_epoch != self.owner.controller.privacy.epoch:
            self.refresh()
            return
        if result.get("review"):
            review = result["review"]
            text = "\n".join(field+": "+", ".join(values) for field, values in review["changes"].items() if values)
            answer = QMessageBox.question(self, "Review extension permissions",
                review["id"]+"\n\n"+text+"\n\nPackage SHA-256:\n"+review["digest"]+"\n\nAllow these additions?")
            if answer == QMessageBox.Yes and self.current_account():
                self.run("install", review["row"], review["target"], review["digest"])
            return
        if "error" in result:
            if self.cancel.is_set():
                self.message("Operation cancelled.")
                return
            self.retry.setText("Refresh" if self.retry_action == self.refresh else "Retry")
            self.message(result["error"] or "Operation failed. Refresh to check local state.", True)
            self.logs.append(stamp(time.time())+" · "+self.notice.text())
            self.logs = self.logs[-100:]
            self.populate()
            return
        if "preferences" in result and not self.save_timer.isActive():
            self.community_state = result["community"]
            prefs = result["preferences"]
            with QSignalBlocker(self.channel), QSignalBlocker(self.defer), QSignalBlocker(self.automatic):
                self.channel.setCurrentText(prefs["channel"])
                self.defer.setChecked(prefs["defer_playback"])
                self.automatic.setChecked(prefs["automatic"])
            self.checked.setText("Last checked: "+stamp(result.get("checked"))+
                                 ("" if result.get("configured") else "  ·  Local catalogue only"))
        if "rows" in result:
            self.loaded_once = True
            self.rows = result["rows"]
            for row in self.rows:
                row["art"] = artwork(row)
                if row.get("current"):
                    row["current"]["art"] = artwork(row["current"])
            self.populate()
        if result.get("details"):
            row = result["details"]
            row["art"] = artwork(row)
            self.open_details(row)
        if result.get("message"):
            self.message(result["message"])
            self.logs.append(stamp(time.time())+" · "+result["message"])
            self.logs = self.logs[-100:]
        if result.get("changed"):
            self.owner.controller.integrations.checked = 0
        if result.get("project"):
            self.tabs.setCurrentIndex(3)

    def open_identity(self, identity):
        row = next((row for row in self.rows if row["package"]["id"] == identity), None)
        if row:
            self.open_details(row)

    def review_version(self, row, target):
        """Show the exact selected package's scope, artwork and digest before installing."""
        def work():
            manager = self.manager()
            record = manager.catalogue[(row["package"]["id"], target)]
            manager.trusted(record["package"])
            details = dict(row, **record, health="Reviewed · compatible", unavailable=False)
            details.pop("current", None)
            details["update_available"] = row["is_installed"] and version(target) > version(row["installed_version"])
            return {"details": details}
        self.submit(work, "Verifying version…")

    def open_details(self, row=None):
        row = row if isinstance(row, dict) else self.selected()
        if self.task.running or not self.current_account():
            return
        if row and row.get("current") and self.tab == 1:
            row = row["current"]
        if row and row.get("remote_only"):
            if row.get("unavailable"):
                self.message("This signed catalogue has expired. Check for updates to refresh it.")
                return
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
            self.submit(work, "Downloading and verifying package…", cancellable=True, retry=lambda: self.open_details(row))
            return
        if row and self.current_account():
            from .extension_details import ExtensionDetails
            self.back()
            self.details = ExtensionDetails(self, row)
            self.stack.addWidget(self.details)
            self.stack.setCurrentWidget(self.details)
            self.details.back_button.setFocus()

    def back(self):
        if self.details is not None:
            self.stack.setCurrentWidget(self.browse)
            self.stack.removeWidget(self.details)
            self.details.deleteLater()
            self.details = None
            self.list.setFocus()

    def context(self, row, position):
        if self.task.running or not self.current_account():
            return
        menu = QMenu(self)
        current = row.get("current", row)
        installed = current["installed"] or {}
        menu.addAction("View Details", lambda: self.open_details(current))
        if current["is_installed"]:
            command = "disable" if installed.get("enabled") else "enable"
            menu.addAction(command.title(), lambda: self.run(command, current))
            menu.addAction("Configure", lambda: self.section(current, "settings"))
            menu.addAction("Test Detection", lambda: self.test_detection(current)).setEnabled(bool(installed.get("enabled")))
            menu.addAction("Diagnostics", lambda: self.section(current, "diagnostics"))
            if installed.get("previous") and not installed.get("pending"):
                menu.addAction("Rollback", lambda: self.run("rollback", current))
            if installed.get("pending"):
                menu.addAction("Cancel queued update", lambda: self.run("cancel-update", current))
        if current.get("development"):
            menu.addAction("Open Studio", lambda: self.open_studio(current.get("folder")))
            if current.get("folder"):
                menu.addAction("Validate and run fixtures", lambda: self.validate_project(current))
                if current["is_installed"]:
                    menu.addAction("Reload project", lambda: self.validate_project(current, True))
        else:
            menu.addAction("Check for Updates", lambda: self.check_registries(row))
            if row["update_available"]:
                menu.addAction("Review update", lambda: self.review_update(row))
        if current["is_installed"]:
            menu.addSeparator()
            menu.addAction("Uninstall", lambda: self.run("uninstall", current))
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(position)

    def review_update(self, row):
        self.tabs.setCurrentIndex(2)
        self.open_details(row)

    def section(self, row, name):
        self.open_details(row)
        if self.details:
            self.details.focus_section(name)

    def test_detection(self, row):
        controller = self.owner.controller
        epoch = controller.privacy.epoch
        identity = row["package"]["id"]
        def work():
            message = controller.test_extension(identity, self.generation, epoch)
            if epoch != controller.privacy.epoch:
                raise ValueError("Privacy changed. Test again.")
            return {"message": message}
        self.submit(work, "Testing current Bridge snapshots…")

    def run(self, command, row=None, target=None, approved_digest=None):
        row = row or self.selected()
        if not row or self.task.running or not self.current_account():
            return
        identity = row["package"]["id"]
        target = target or row["package"]["version"]
        if command == "uninstall" and QMessageBox.question(
                self, "Uninstall extension", f"Uninstall {row['package']['name']} from this profile?") != QMessageBox.Yes:
            return
        if command == "reset" and QMessageBox.question(
                self, "Reset extension", "Clear this extension’s settings and disable it?") != QMessageBox.Yes:
            return
        defer = self.defer.isChecked()
        self.back()
        def work():
            from ..core.extension_registry import PermissionReview, checkpoint
            manager = self.manager()
            checkpoint(self.cancel)
            try:
                if command == "install":
                    manager.install(identity, target, approved_digest=approved_digest, cancel=self.cancel,
                                    defer=defer and self.owner.controller._current is not None)
                else:
                    manager.action(identity, command)
            except PermissionReview as exc:
                return {"review": {"id": identity, "target": target, "digest": exc.digest, "changes": exc.changes, "row": row}}
            return {"rows": self.catalogue_rows(), "changed": True,
                    "message": command.title()+" completed. Detection reloads on its next tick."}
        self.submit(work)

    def check_registries(self, row=None):
        if self.task.running or self.save_timer.isActive() or not self.current_account():
            return
        channel = self.channel.currentText()
        self.back()
        if isinstance(row, dict) and row.get("official"):
            if self.owner._update_busy:
                self.message(self.owner._update_state["message"])
                return
            self.checking_desktop = True
            self.message("Checking AniPresence for native adapter updates…")
            self.owner._check_for_updates()
            return
        def work():
            manager = self.manager()
            sources = [key for key, source in manager.remote.sources.items() if source["channel"] == channel
                       and (not isinstance(row, dict) or row.get("source") == key)] if manager.remote else []
            if not sources:
                return {**self.snapshot(),
                        "message": f"No signed registry for {channel}. Choose stable in Updates or use the local catalogue."}
            try:
                for identity in sources:
                    manager.refresh_registry(identity, self.cancel)
            except OSError:
                return {"error": "Registry unreachable. Check your connection and retry. Local extensions and cached data remain available."}
            except ValueError as exc:
                return {"error": f"Marketplace refresh failed: {exc}. Use Community → Community repository for help."}
            if not isinstance(row, dict):
                manager.store.put("workspace", "extension_update_state", {"checked_at": time.time(), "channel": channel})
            snapshot = self.snapshot()
            return dict(snapshot, message="Signed catalogue refreshed." + (
                " No community extensions published yet." if snapshot["community"] == "empty" else ""))
        self.submit(work, "Checking for updates…", cancellable=True, retry=lambda: self.check_registries(row))

    def update_all(self):
        defer = self.defer.isChecked()
        def work():
            manager = self.manager()
            result = manager.update_all(self.cancel, defer=lambda: defer and self.owner.controller._current is not None)
            return {"rows": self.catalogue_rows(), "changed": True, "message":
                    f"{len(result['updated'])} updated or queued · {len(result['review'])} need permission review · "
                    f"{len(result['failed'])} failed"+(" · cancelled" if result["cancelled"] else "")+
                    "".join(f"\n{key}: {reason}" for key, reason in list(result["failed"].items())[:3])}
        self.submit(work, "Updating signed packages…", cancellable=True)

    def import_project(self):
        menu = QMenu(self)
        menu.addAction("Project folder…", lambda: self.choose_project(True))
        menu.addAction("Extension package…", lambda: self.choose_project(False))
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(self.import_button.mapToGlobal(self.import_button.rect().bottomLeft()))

    def choose_project(self, folder):
        path = (QFileDialog.getExistingDirectory(self, "Import project") if folder else
                QFileDialog.getOpenFileName(self, "Import package", "", "Extensions (*.apext)")[0])
        if not path:
            return
        def work():
            imported = self.manager().import_development(path, cancel=self.cancel)
            return {"rows": self.catalogue_rows(), "changed": True, "project": True,
                    "message": f"{imported['id']} imported disabled · {imported['fixtures']} fixtures passed."}
        self.submit(work, "Validating local project…", cancellable=True)

    def validate_project(self, row, reload=False):
        from .extension_studio import ExtensionStudioDialog
        identity, folder = row["package"]["id"], row.get("folder")
        self.back()
        def work():
            try:
                if reload:
                    count = self.manager().import_development(folder, cancel=self.cancel, reload=True)["fixtures"]
                else:
                    tested = ExtensionStudioDialog.inspect_project(Path(folder))["tests"]
                    if not tested["passed"]:
                        raise ValueError("Fixtures failed. Open Studio for test results.")
                    count = tested["count"]
                message = f"{count} fixtures passed" + (" · Reloaded" if reload else "")
            except (OSError, ValueError) as exc:
                message = "Reload failed: " if reload else "Validation failed: "
                message += str(exc)
            self.validation[identity] = message
            return {"rows": self.catalogue_rows(), "message": identity+" · "+message, "changed": reload}
        self.submit(work, "Validating and running fixtures…")

    def documentation(self):
        path = Path(__file__).resolve().parents[2]/"docs/sdk/1.0.0/README.md"
        self.show_text("SDK Documentation", path.read_text(encoding="utf-8"), True)

    def show_logs(self):
        self.show_text("Development logs", "\n".join(self.logs) or "No operations recorded in this session.")

    def show_text(self, title, text, markdown=False):
        self.back()
        self.details = QWidget()
        layout = QVBoxLayout(self.details)
        layout.addWidget(button("‹  Back to Developer", self.back), 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(label(title, "sectionName"))
        view = QTextBrowser()
        view.setOpenLinks(False)
        if markdown:
            view.setMarkdown(text)
            view.anchorClicked.connect(lambda url: open_resource(self, url.toString()))
        else:
            view.setPlainText(text)
        layout.addWidget(view)
        self.stack.addWidget(self.details)
        self.stack.setCurrentWidget(self.details)

    def create_extension(self):
        from .extension_studio import CreateExtensionDialog
        dialog = CreateExtensionDialog(self.owner)
        if dialog.exec() and dialog.project:
            self.open_studio(dialog.project)
        dialog.deleteLater()

    def open_studio(self, project=None):
        from .extension_studio import ExtensionStudioDialog
        if not self.current_account() or self.task.running:
            return
        dialog = ExtensionStudioDialog(self.owner, project if not isinstance(project, bool) else None)
        self.children_dialogs.append(dialog)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        def closed(*_):
            if dialog in self.children_dialogs:
                self.children_dialogs.remove(dialog)
            self.refresh()
        dialog.finished.connect(closed)
        dialog.show()

    def shutdown(self):
        if self.save_timer.isActive():
            # Flush a final debounced change to this page's account, even on immediate exit.
            import logging
            import sqlite3
            try:
                self.manager().configure_updates(channel=self.channel.currentText(), automatic=self.automatic.isChecked(),
                                                 defer_playback=self.defer.isChecked())
            except (ValueError, OSError, sqlite3.Error, RuntimeError):
                logging.getLogger(__name__).warning("Could not save pending extension preferences")
        self.closed = True
        self.save_timer.stop()
        self.cancel.set()
        self.task.cancel_pending()
        for dialog in list(self.children_dialogs):
            dialog.reject()
