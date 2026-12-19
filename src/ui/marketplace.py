"""Account-bound extension management. Discovery lives in the external Marketplace."""
import threading
import time
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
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
from .community import MARKETPLACE, open_resource, resources
from .extension_catalogue import (
    DEVELOPER,
    HEALTH,
    INSTALLED,
    PANEL_RADIUS,
    TABS,
    UPDATES,
    CatalogueTable,
    artwork,
    domains,
    kind,
    palette,
    prepare_popups,
    snapshot_only,
    status,
    workspace_styles,
)
from .extension_health import bridge_health, diagnostic_report, health_state, observe, run_health_check, stamp
from .modern import navigation_icon
from .tasks import LatestTask


TAB_ICONS = (9, 12, 10, 11)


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
        self.privacy_epoch = self.privacy_token()
        self.pending_identity = None
        self.identity_sequence = 0
        self.rows = []
        self.states = [("", 0, 0, 0, None) for _ in TABS]
        self.outer_offsets = [0] * len(TABS)
        self.tab = INSTALLED
        self.children_dialogs = []
        self.details = None
        self.loaded_once = False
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
        titles.addWidget(label("Extensions", "pageTitle"))
        self.subtitle = label("Manage detection for this profile.", "muted")
        self.subtitle.setWordWrap(True)
        titles.addWidget(self.subtitle)
        header.addLayout(titles, 1)
        self.help_button = resources(self, "Community")
        header.addWidget(self.help_button)
        self.marketplace_button = button("Open Marketplace", self.open_marketplace, True)
        self.marketplace_button.setAccessibleName("Open Marketplace in your browser")
        self.marketplace_button.setToolTip(MARKETPLACE)
        header.addWidget(self.marketplace_button)
        self.body.addLayout(header)
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.setAccessibleName("Extension views")
        for title in TABS:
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
        self.manage_bar = QWidget()
        self.manage_grid = QGridLayout(self.manage_bar)
        self.manage_grid.setContentsMargins(0, 0, 0, 0)
        self.install_local = button("Install Local", lambda: self.owner.marketplace.import_file())
        self.install_local.setToolTip("Review and install a signed extension file. Use Developer for local projects.")
        self.restore_button = button("Restore Bundled", self.restore_bundled)
        self.restore_button.setToolTip("Choose an uninstalled bundled extension to restore.")
        pane.addWidget(self.manage_bar)
        self.health_bar = QFrame()
        self.health_bar.setObjectName("panel")
        self.health_grid = QGridLayout(self.health_bar)
        self.health_grid.setContentsMargins(14, 10, 14, 10)
        self.health_summary = label("", "sectionName")
        self.bridge_status = label("", "muted")
        self.bridge_status.setWordWrap(True)
        self.health_summary.setWordWrap(True)
        self.check_health = button("Run Health Check", lambda: run_health_check(self), True)
        self.check_health.setToolTip("Open public episode pages in temporary browser tabs and test extraction.")
        self.copy_health = button("Copy Diagnostics", self.copy_diagnostics)
        self.copy_health.setToolTip("Copy versions, statuses and session timestamps. No page content or settings.")
        self.bridge_folder = button("Bridge Folder", owner._open_extension_folder)
        self.repair = button("Repair connection", self.repair_connection)
        self.resume = button("Resume Detection", lambda: self.owner.detection_check.setChecked(True))
        pane.addWidget(self.health_bar)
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
        self.studio = button("Open Developer Studio", self.open_studio, True)
        self.create_button = button("Create Extension", self.create_extension)
        self.import_button = button("Import Project", self.import_project)
        self.import_button.setToolTip("Import a folder or .apext as a disabled local development snapshot.")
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
        self.categories = ["All Extensions", "Official", "Community", "Development", "Local", "Enabled",
                           "Disabled", "Outdated", "Queued", "Incompatible", "Malfunctioning", "Blocked"]
        self.filter.addItems(self.categories)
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
        self.health_timer = QTimer(self)
        self.health_timer.setInterval(2000)
        self.health_timer.timeout.connect(self.refresh_health)
        owner.privacy_check.toggled.connect(self.privacy_changed)
        owner.detection_check.toggled.connect(self.refresh_health)
        owner.marketplace.finished.connect(self.refresh)
        self.apply_theme()
        self.arrange()
        prepare_popups(self)
        self.refresh()
        self.populate()

    def current_account(self):
        return not self.closed and self.generation == self.owner.controller._account_generation

    def privacy_token(self):
        return self.owner.controller.privacy.epoch, self.owner.cfg.data.privacy_mode

    def private(self):
        return self.owner.controller.privacy.active() or self.owner.cfg.data.privacy_mode

    def privacy_changed(self, *_):
        epoch = self.privacy_token()
        if epoch == self.privacy_epoch or not self.current_account():
            return
        self.privacy_epoch = epoch
        self.pending_identity = None
        self.back()
        self.message("")
        self.logs.clear()
        self.validation.clear()
        self.rows.clear()
        self.loaded_once = False
        self.populate()
        self.refresh()

    def apply_theme(self):
        from .frost import enabled, surface
        from .theme_art import page_title_style
        self.ink = palette(self.owner)
        c = {key: color.name() for key, color in self.ink.items()}
        panel = surface(c["surface"], self.owner._applied_theme == "light") if enabled(self.owner) else c["surface"]
        self.symbol.setPixmap(navigation_icon(9, c["highlight"]).pixmap(38, 38))
        self.install_local.setIcon(navigation_icon(8, c["highlight"]))
        self.restore_button.setIcon(navigation_icon(2, c["muted"]))
        self.search.setPlaceholderText("Search extensions…")
        self.reload_button.setIcon(navigation_icon(12, c["muted"]))
        self.reload_button.setText("")
        for i, icon in enumerate(TAB_ICONS):
            self.tabs.setTabIcon(i, navigation_icon(icon, c["muted"]))
        self.search_icon.setPixmap(navigation_icon(1, c["muted"]).pixmap(17, 17))
        self.setStyleSheet(f"""
            QWidget#extensionsPage QLabel {{ color:{c['text']}; background:transparent; border:none; padding:0; }}
            QWidget#extensionsPage QLabel#pageTitle {{{page_title_style(self.owner._applied_theme)}}}
            QWidget#extensionsPage QLabel#sectionName {{ font-size:18px; font-weight:650; }}
            QWidget#extensionsPage QLabel#muted {{ color:{c['muted']}; font-size:14px; }}
            QWidget#extensionsPage QTabBar {{ background:transparent; border:none; }}
            QWidget#extensionsPage QTabBar::tab {{ background:transparent; color:{c['muted']};
                font-size:15px; font-weight:600; margin:0 6px 0 0; padding:9px 14px;
                border:1px solid transparent; border-radius:17px; }}
            QWidget#extensionsPage QTabBar::tab:hover {{ color:{c['text']}; background:{c['surface']}; }}
            QWidget#extensionsPage QTabBar::tab:selected {{ color:{c['highlight']}; background:{c['surface']}; }}
            QWidget#extensionsPage QTabBar::tab:selected:focus {{ border-color:{c['highlight']}; }}
            QWidget#extensionsPage QFrame#panel, QWidget#extensionsPage QTableView {{
                background:{panel}; border:none; border-radius:{PANEL_RADIUS}px; outline:0; }}
            QWidget#extensionsPage QHeaderView {{ background:{c['surface']}; border:none; }}
            QWidget#extensionsPage QHeaderView::section {{ background:{c['surface']}; color:{c['muted']};
                font-weight:600; padding:11px 12px; border:none; }}
            QWidget#extensionsPage QPushButton, QWidget#extensionsPage QComboBox,
            QWidget#extensionsPage QSpinBox, QWidget#extensionsPage QLineEdit {{
                min-height:{36 if self.owner.cfg.data.tv_mode or self.owner.cfg.data.touch_mode == 'always' else 30}px;
                padding:3px 14px; border-radius:17px; }}
            QWidget#extensionsPage QSpinBox QLineEdit {{ min-height:0; border:none; padding:0; background:transparent; }}
            QWidget#extensionsPage QComboBox {{ padding-right:28px; }}
            QWidget#extensionsPage QPushButton#extensionAction {{
                background:{c['surface']}; color:{c['text']}; border:1px solid {c['edge']}; }}
            QWidget#extensionsPage QPushButton#extensionAction:hover {{ border-color:{c['highlight']}; }}
            QWidget#extensionsPage QPushButton#primaryAction {{
                background:{c['accent']}; color:white; border:1px solid {c['accent']}; font-weight:600; }}
            QWidget#extensionsPage QPushButton#primaryAction:hover {{ border-color:{c['highlight']}; }}
            QWidget#extensionsPage QPushButton#extensionAction:disabled,
            QWidget#extensionsPage QPushButton#primaryAction:disabled {{ color:{c['muted']}; background:{c['surface']};
                border:1px solid {c['edge']}; }}
            QWidget#extensionsPage QPushButton:focus, QWidget#extensionsPage QSpinBox:focus,
            QWidget#extensionsPage QLineEdit:focus,
            QWidget#extensionsPage QComboBox:focus {{ border:1px solid {c['highlight']}; }}
        """ + workspace_styles(self.ink))
        self.empty_icon.setPixmap(navigation_icon(TAB_ICONS[self.tab], c["highlight"]).pixmap(46, 46))
        self.list.viewport().update()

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
            self.marketplace_button.setText("Marketplace" if narrow else "Open Marketplace")
            self.subtitle.setVisible(not (short or narrow))
            self.studio.setText("Open Studio" if tiny else "Open Developer Studio")
            for grid in (self.bar, self.dev_grid, self.update_grid, self.manage_grid, self.health_grid):
                while grid.count():
                    grid.takeAt(0)
            self.manage_grid.addWidget(self.install_local, 0, 0)
            self.manage_grid.addWidget(self.restore_button, 0, 1)
            self.manage_grid.setColumnStretch(2, 1)
            self.health_grid.addWidget(self.health_summary, 0, 0, 1, 2)
            self.health_grid.addWidget(self.bridge_status, 1, 0, 1, 2)
            for i, widget in enumerate((self.check_health, self.copy_health, self.bridge_folder, self.repair, self.resume)):
                self.health_grid.addWidget(widget, 2+i//2 if self.width() < 815 else i//2,
                                           i%2 if self.width() < 815 else 2+i%2)
            self.health_grid.setColumnStretch(0, 1)
            self.bar.addWidget(self.search, 0, 0, 1, 3 if narrow else 1)
            for i, widget in enumerate((self.filter, self.sort, self.reload_button)):
                self.bar.addWidget(widget, int(narrow), i if narrow else i+1)
            self.bar.setColumnStretch(0, 1)
            for i, widget in enumerate((self.studio, self.create_button, self.import_button, self.log_button)):
                self.dev_grid.addWidget(widget, i//2 if self.width() < 815 else 0, i%2 if self.width() < 815 else i)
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
            self.filter.clear()
            self.filter.addItems(self.categories)
            if tab == HEALTH:
                self.filter.addItems(["Healthy", "Waiting", "No match", "Conflict", "Skipped"])
            elif tab == DEVELOPER:
                self.filter.addItem("Not installed")
            self.filter.setCurrentIndex(category)
            self.sort.setCurrentIndex(sort)
        self.empty_icon.setPixmap(navigation_icon(TAB_ICONS[tab], self.ink["highlight"].name()).pixmap(46, 46))
        if not self.task.running:
            self.feedback.hide()
        self.populate(offset, identity)
        if tab == HEALTH:
            self.refresh_health()
            self.health_timer.start()
        else:
            self.health_timer.stop()
        self.browse.verticalScrollBar().setValue(self.outer_offsets[tab])

    def filter_changed(self, *_):
        self.populate(0)

    def refresh_view(self):
        if self.task.running or self.save_timer.isActive():
            return
        if self.tab == UPDATES:
            self.check_registries()
        else:
            self.refresh()

    def selected(self):
        return self.list.currentIndex().data(Qt.ItemDataRole.UserRole)

    def installed_rows(self):
        return [row.get("current", row) for row in self.rows if row["is_installed"]]

    def refresh_health(self, *_):
        if not self.current_account():
            return
        if self.privacy_token() != self.privacy_epoch:
            self.privacy_changed()
            return
        if self.tab != HEALTH or not self.isVisible():
            return
        snapshot = self.owner.controller.integrations.session_health(self.account)
        changed = False
        for row in self.installed_rows():
            before = (row.get("attempted"), row.get("conflict"), row.get("error"), row.get("private"))
            observe(row, snapshot)
            changed |= before != (row["attempted"], row["conflict"], row["error"], row["private"])
        if changed:
            self.populate()
        else:
            self.update_health_summary()
        if hasattr(self.details, "refresh_diagnostics"):
            # QModelIndex.userData crosses Qt's QVariant boundary by value.
            observe(self.details.row, snapshot)
            self.details.refresh_diagnostics()

    def update_health_summary(self):
        private = self.private()
        enabled = self.owner.cfg.data.detection_enabled
        self.resume.setVisible(not enabled)
        self.resume.setEnabled(not private)
        self.check_health.setEnabled(not private and enabled)
        self.copy_health.setEnabled(not private and self.loaded_once)
        self.repair.setEnabled(not private and not self.owner.controller.browser_connection()["repairing"])
        if private:
            self.health_summary.setText("Session diagnostics paused")
            self.bridge_status.setText("Exit Incognito and privacy mode to inspect activity or test detection.")
            return
        states = [health_state(row) for row in self.installed_rows()]
        issues = sum(state in ("Incompatible", "Blocked", "Malfunctioning", "Conflict") for state in states)
        self.health_summary.setText(("Detection paused" if not enabled else f"{states.count('Healthy')} healthy")
                                    +f"  ·  {issues} need attention  ·  {states.count('Disabled')} disabled")
        info = self.owner.controller.browser_connection()
        versions = bridge_health(info).splitlines()[0]
        self.bridge_status.setText(f"{info['name']} · {info['state']}\n{versions}\n{info['hint']}")

    def repair_connection(self):
        self.owner.controller.repair_bridge()
        self.repair.setEnabled(False)
        self.bridge_status.setText("Reconnecting · Checking the port and refreshing Bridge settings…")

    def copy_diagnostics(self, row=None):
        if self.private() or not self.current_account() or self.privacy_token() != self.privacy_epoch:
            return
        ctrl = self.owner.controller
        rows = [row] if isinstance(row, dict) else self.installed_rows()
        report = diagnostic_report(rows, bridge_health(ctrl.extension.diagnostics()), ctrl.integrations.app_version)
        QApplication.clipboard().setText(report)
        self.message("Copied extension diagnostics without page content or account details.")

    def export_diagnostics(self, row):
        from anipresence_sdk.packages import atomic_write
        if self.private() or not self.current_account() or self.privacy_token() != self.privacy_epoch:
            return
        epoch = self.privacy_epoch
        path, _ = QFileDialog.getSaveFileName(self, "Export diagnostics", "extension-health.txt", "Text (*.txt)")
        if not path or self.private() or not self.current_account() or self.privacy_token() != epoch:
            return
        ctrl = self.owner.controller
        report = diagnostic_report([row], bridge_health(ctrl.extension.diagnostics()), ctrl.integrations.app_version)
        try:
            atomic_write(Path(path), report.encode("utf-8"))
            self.message("Saved diagnostics without page content or account details.")
        except OSError:
            self.message("Could not save the report. Choose a writable location.")

    def restart_extension(self, identity):
        ctrl = self.owner.controller
        try:
            with ctrl._history_lock:
                if self.private() or not self.current_account() or self.privacy_token() != self.privacy_epoch:
                    return
                ctrl.integrations.restart(self.account, identity)
            self.refresh_health()
            self.message("Extension will reload on the next detection tick.")
        except ValueError as exc:
            self.message(str(exc))

    def open_marketplace(self):
        open_resource(self, MARKETPLACE)

    def popup_menu(self):
        menu = QMenu(self)
        prepare_popups(menu)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        return menu

    def restore_bundled(self):
        menu = self.popup_menu()
        for row in sorted(self.rows, key=lambda item: item["package"]["name"].casefold()):
            if row.get("official") and not row["is_installed"]:
                menu.addAction(row["package"]["name"], lambda checked=False, item=row: self.open_details(item))
        if menu.isEmpty():
            self.message("All bundled extensions are installed. Use Installed to re-enable a disabled extension.")
            menu.deleteLater()
            return
        menu.popup(self.restore_button.mapToGlobal(self.restore_button.rect().bottomLeft()))

    def populate(self, offset=None, identity=None):
        tab = self.tab
        tip = "Check for extension updates" if tab == UPDATES else "Refresh local extensions and diagnostics"
        self.reload_button.setAccessibleName(tip)
        self.reload_button.setToolTip(tip)
        scroll = self.list.verticalScrollBar()
        if offset is None:
            offset = scroll.value()
            selected = self.selected()
            identity = selected["package"]["id"] if selected else None
        self.manage_bar.setVisible(tab == INSTALLED)
        self.update_bar.setVisible(tab == UPDATES)
        self.health_bar.setVisible(tab == HEALTH)
        self.developer_bar.setVisible(tab == DEVELOPER)
        if tab == HEALTH:
            self.update_health_summary()
        query, category = self.search.text().strip().casefold(), self.filter.currentText()
        available, rows = [], []
        for row in self.installed_rows() if tab in (INSTALLED, HEALTH) else self.rows:
            package, installed = row["package"], row["installed"]
            if tab == UPDATES and not (row["update_available"] or (installed or {}).get("pending")):
                continue
            if tab == DEVELOPER and not row.get("development"):
                continue
            available.append(row)
            if query not in " ".join([package["name"], package["id"], package["author"], package["description"],
                                       row.get("publisher", ""), *domains(package)]).casefold():
                continue
            allowed = ["All Extensions", kind(row), status(row)]
            if row["is_installed"]:
                allowed.extend((health_state(row), "Enabled" if installed.get("enabled") else "Disabled"))
            if category in allowed:
                rows.append(row)
        key = (lambda row: row["package"]["name"].casefold(),
               lambda row: -(row["installed"] or {}).get("installed_at", 0),
               health_state if tab == HEALTH else status,
               lambda row: row.get("publisher", row["package"]["author"]).casefold())[self.sort.currentIndex()]
        rows.sort(key=key)
        self.list.catalogue.replace(rows, tab)
        self.list.arrange()
        if rows:
            index = next((i for i, row in enumerate(rows) if row["package"]["id"] == identity), 0)
            self.list.selectRow(index)
        total = len(available)
        count = str(total) if len(rows) == total else f"{len(rows)} of {total}"
        self.count.setText(("Installed Extensions", "Available Updates", "Health Center", "Local Projects")[tab]+f" ({count})")
        self.count.setVisible(tab == INSTALLED or total > 0)
        self.tools.setVisible(tab == INSTALLED or total > 0)
        self.results.setCurrentWidget(self.list if rows else self.empty)
        self.empty_action.setVisible(tab == DEVELOPER and not total and self.loaded_once)
        if not rows:
            if not self.loaded_once:
                title, text = ("Loading extensions…", "") if self.task.running else ("Catalogue unavailable", "Refresh to try again.")
            elif tab == INSTALLED and category == "Community" and not any(kind(r) == "Community" for r in available):
                title, text = "No community extensions installed", "Open Marketplace to browse extensions in your browser."
            elif total:
                title, text = "No matching extensions", "Try another search or change the filter."
            else:
                title, text = (
                    ("No installed extensions", "Restore a bundled extension, install a local file or open Marketplace."),
                    ("No updates available", "Check for updates to refresh the signed catalogue."),
                    ("No installed extensions", "Install an extension to see its health here."),
                    ("No local extensions yet", "Create your first extension or import an existing project."),
                )[tab]
            self.empty_title.setText(title)
            self.empty_text.setText(text)
        self.update_all_button.setEnabled(not self.save_timer.isActive() and any(
            r.get("source") and not r.get("unavailable") and r["update_available"]
            and not (r["installed"] or {}).get("pending") for r in self.rows))
        self.pane.activate()
        self.list.doItemsLayout()
        scroll.setValue(offset)

    def manager(self):
        runtime = self.owner.controller.integrations
        return IntegrationManager(self.owner.controller.private_path, self.account,
                                  app_version=runtime.app_version, extension_version=runtime.extension_version)

    def catalogue_rows(self, manager=None):
        manager = manager or self.manager()
        rows = [row for row in manager.available() if row["is_installed"] or row.get("official") or row.get("development")]
        prefs = manager.preferences()
        snapshot = self.owner.controller.integrations.session_health(self.account)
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
            observe(row, snapshot)
            row["priority"] = prefs["priorities"].get(identity)
            row["preferred"] = sorted(host for host, selected in prefs["preferred"].items() if selected == identity)
            if row.get("development"):
                row["validation"] = self.validation.get(identity, f"{row['fixtures']} fixtures passed at import"
                                                       if row.get("fixtures") is not None else "Imported snapshot")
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
            if (row.get("installed") or {}).get("pending"):
                row["health"] += " · update queued"
            current = candidates.get(row["installed_version"])
            if current and row["installed_version"] != row["package"]["version"]:
                row["current"] = dict(row, **current, update_available=False,
                                      update_target=row["package"]["version"] if row["update_available"] else None)
        if manager.remote:
            existing = {row["package"]["id"]: row for row in rows}
            for source, definition in manager.remote.sources.items():
                if definition["channel"] != manager.update_preferences()["channel"]:
                    continue
                try:
                    listing = manager.remote.listing(source)
                except ValueError:
                    continue
                if listing["expired"]:
                    continue
                for record in listing["packages"]:
                    identity = record["id"]
                    previous = existing.get(identity)
                    if not previous or not previous["is_installed"] or previous.get("source") != source:
                        continue
                    # A verified but incompatible release must not replace the
                    # compatible details row and trigger another automatic fetch.
                    if (identity, record["version"]) in manager.catalogue:
                        continue
                    if version(previous["package"]["version"]) >= version(record["version"]):
                        continue
                    current = previous.get("current", previous)
                    current["update_target"] = record["version"]
                    raw = dict(current, current=current, remote_only=True, update_available=True,
                               package=dict(current["package"], version=record["version"]),
                               versions=[record["version"]], publisher=record["publisher"],
                               changelog="Review verified package details before updating.",
                               digest=record["sha256"], package_sha256=record["sha256"])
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
        health = self.tab == HEALTH
        self.submit(self.snapshot, "Checking extensions…" if health else "Loading extensions…",
                    quiet=self.loaded_once and not health)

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
        self.task_epoch = self.privacy_token()
        self.retry_action = retry or self.refresh
        self.cancel.clear()
        self.cancellable = cancellable
        self.set_busy(True)
        self.task.submit(self.sequence, work)
        if not quiet:
            self.message(title)

    def set_busy(self, busy):
        for widget in (self.update_bar, self.developer_bar, self.manage_bar, self.reload_button, self.health_bar):
            widget.setEnabled(not busy)

    def loaded(self, sequence, result):
        if sequence != self.sequence or not self.current_account():
            return
        self.set_busy(False)
        self.check_updates.setEnabled(not self.save_timer.isActive())
        self.message("")
        if self.task_epoch != self.privacy_token():
            self.pending_identity = None
            self.refresh()
            return
        if result.get("review"):
            review = result["review"]
            text = "\n".join(field+": "+", ".join(values) for field, values in review["changes"].items() if values)
            answer = QMessageBox.question(self, "Review extension permissions",
                review["id"]+"\n\n"+text+"\n\nPackage SHA-256:\n"+review["digest"]+"\n\nAllow these additions?")
            if answer == QMessageBox.Yes and self.current_account():
                self.run("install", review["row"], review["target"], review["digest"])
            elif self.pending_identity:
                self.open_identity(self.pending_identity)
            return
        if self.pending_identity and sequence < self.identity_sequence:
            # A load started before installer completion may already hold an
            # older version, even if the requested ID is present in its rows.
            self.refresh()
            return
        if "error" in result:
            if self.cancel.is_set():
                self.message("Operation cancelled.")
                return
            self.retry.setText("Refresh" if self.retry_action == self.refresh else "Retry")
            self.message(result["error"] or "Operation failed. Refresh to check local state.", True)
            self.log_message(self.notice.text())
            self.populate()
            return
        if "preferences" in result and not self.save_timer.isActive():
            prefs = result["preferences"]
            with QSignalBlocker(self.channel), QSignalBlocker(self.defer), QSignalBlocker(self.automatic):
                self.channel.setCurrentText(prefs["channel"])
                self.defer.setChecked(prefs["defer_playback"])
                self.automatic.setChecked(prefs["automatic"])
            note = {"expired": "  ·  Catalogue expired", "unconfigured": "  ·  Local only",
                    "unchecked": "  ·  Not yet refreshed"}.get(result["community"], "")
            self.checked.setText("Last checked: "+stamp(result.get("checked"))+note)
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
            self.log_message(result["message"])
        if result.get("changed"):
            self.owner.controller.integrations.checked = 0
        if result.get("project"):
            self.tabs.setCurrentIndex(DEVELOPER)
        if self.pending_identity:
            identity, self.pending_identity = self.pending_identity, None
            self.show_installed(identity)

    def log_message(self, text):
        if not self.private():
            self.logs.append(stamp(time.time())+" · "+text)
            self.logs = self.logs[-100:]

    def open_identity(self, identity):
        """Protocol handoff: select only a local installation, even while the page loads."""
        if not self.current_account():
            return
        self.back()
        self.tabs.setCurrentIndex(INSTALLED)
        self.pending_identity = identity
        self.identity_sequence = self.sequence + 1
        self.refresh()

    def show_installed(self, identity):
        row = next((row for row in self.installed_rows() if row["package"]["id"] == identity), None)
        if not row:
            self.message("This extension is not installed in this profile.")
            return
        if row not in self.list.catalogue.rows:
            with QSignalBlocker(self.search), QSignalBlocker(self.filter):
                self.search.clear()
                self.filter.setCurrentIndex(0)
        self.populate(0, identity)
        self.list.scrollTo(self.list.currentIndex())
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
        if row and row.get("remote_only"):
            if row.get("unavailable"):
                self.message("This signed catalogue has expired. Check for updates to refresh it.")
                return
            identity, target, source = row["package"]["id"], row["package"]["version"], row["source"]
            def work():
                manager = self.manager()
                record = manager.download(source, identity, target, self.cancel)
                details = dict(row, **record, remote_only=False)
                details.pop("update_target", None)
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
            if self.tab == HEALTH:
                self.details.focus_section("diagnostics")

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
        menu = self.popup_menu()
        current = row.get("current", row)
        installed = current["installed"] or {}
        menu.addAction("View Details", lambda: self.open_details(current))
        if current["is_installed"]:
            command = "disable" if installed.get("enabled") else "enable"
            menu.addAction(command.title(), lambda: self.run(command, current))
            menu.addAction("Configure", lambda: self.section(current, "settings"))
            menu.addAction("Test Detection", lambda: self.test_detection(current)).setEnabled(self.can_test(current))
            menu.addAction("Diagnostics", lambda: self.section(current, "diagnostics"))
            menu.addAction("Copy Diagnostics", lambda: self.copy_diagnostics(current)).setEnabled(not self.private())
            if not installed.get("pending") and (current.get("official") or current.get("local") or current.get("source")):
                menu.addAction("Reinstall", lambda: self.run("reinstall", current))
            menu.addAction("Reset settings and disable", lambda: self.run("reset", current))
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
        elif not current.get("local"):
            menu.addAction("Check for Updates", lambda: self.check_registries(row))
            if row["update_available"] or row.get("update_target"):
                menu.addAction("Review update", lambda: self.review_update(row))
        if current["is_installed"] or snapshot_only(current):
            menu.addSeparator()
            menu.addAction("Remove snapshot" if snapshot_only(current) else "Uninstall",
                           lambda: self.run("uninstall", current))
        menu.popup(position)

    def review_update(self, row):
        self.tabs.setCurrentIndex(UPDATES)
        target = next((item for item in self.rows if item["package"]["id"] == row["package"]["id"]), None)
        if target and target["update_available"]:
            self.open_details(target)

    def section(self, row, name):
        self.open_details(row)
        if self.details:
            self.details.focus_section(name)

    def can_test(self, row):
        return (self.current_account() and not self.private() and self.owner.cfg.data.detection_enabled
                and (row["installed"] or {}).get("enabled") and health_state(row) not in ("Blocked", "Incompatible"))

    def test_detection(self, row):
        if not self.can_test(row):
            return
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
        if command == "uninstall":
            title = "Remove snapshot" if snapshot_only(row) else "Uninstall extension"
            verb = "Remove the saved snapshot of" if snapshot_only(row) else "Uninstall"
            prompt = f"{verb} {row['package']['name']} from this profile?"
            if row.get("development"):
                prompt += "\n\nThe local snapshot will be removed. Your original folder or package will be kept."
            if QMessageBox.question(self, title, prompt) != QMessageBox.Yes:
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
                if command == "install" or command == "reinstall" and row.get("source"):
                    manager.install(identity, target, approved_digest=approved_digest, cancel=self.cancel,
                                    expected_revision=row["revision"],
                                    defer=defer and self.owner.controller._current is not None)
                elif command == "uninstall":
                    manager.action(identity, command, expected_revision=row["revision"],
                                   development_revision=row.get("development_revision"))
                    self.validation.pop(identity, None)
                    if snapshot_only(row):
                        return {"rows": self.catalogue_rows(), "message": "Snapshot removed from this profile."}
                else:
                    manager.action(identity, command, expected_revision=row["revision"])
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
        menu = self.popup_menu()
        menu.addAction("Project folder…", lambda: self.choose_project(True))
        menu.addAction("Extension package…", lambda: self.choose_project(False))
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

    def show_logs(self):
        self.back()
        self.details = QWidget()
        layout = QVBoxLayout(self.details)
        layout.addWidget(button("‹  Back to Developer", self.back), 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(label("Development logs", "sectionName"))
        view = QTextBrowser()
        view.setOpenLinks(False)
        view.setPlainText("\n".join(self.logs) or "No operations recorded in this session.")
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
        self.health_timer.stop()
        self.save_timer.stop()
        self.cancel.set()
        self.task.cancel_pending()
        for dialog in list(self.children_dialogs):
            dialog.reject()
