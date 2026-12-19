"""First-run onboarding wizard.

Shown only on a fresh install (or an aborted first run) to guide the user
through the three things the app needs to be useful: a Discord Application ID,
browser pairing, and an optional AniList account. Everything it writes goes
through :class:`ConfigManager` / :class:`Controller`, so the wizard is purely a
UI front-end and can be closed or skipped at any point.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from ..logo import OrbitWordmark

BROWSER_INDEX = {"chrome": 0, "brave": 1, "edge": 2, "opera": 3}
BROWSER_VALUE = {v: k for k, v in BROWSER_INDEX.items()}


def _title(text):
    label = QLabel(text)
    label.setObjectName("appTitle")
    label.setWordWrap(True)
    return label


def _body(text):
    label = QLabel(text)
    label.setObjectName("subLabel")
    label.setWordWrap(True)
    return label


class OnboardingWizard(QDialog):
    def __init__(self, cfg, controller, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.controller = controller
        self.setWindowTitle("Welcome to AniPresence")
        self.setModal(True)
        self.setMinimumSize(480, 460)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.pages = [
            self._page_welcome(),
            self._page_discord(),
            self._page_browser(),
            self._page_anilist(),
            self._page_done(),
        ]
        for page in self.pages:
            self.stack.addWidget(page)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self.back_btn = QPushButton("Back")
        self.back_btn.setObjectName("ghost")
        self.back_btn.clicked.connect(lambda: self._go(-1))
        buttons.addWidget(self.back_btn)
        self.next_btn = QPushButton("Next")
        self.next_btn.clicked.connect(self._advance)
        buttons.addWidget(self.next_btn)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("ghost")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)
        layout.addLayout(buttons)

        self._page = 0
        self._update_buttons()

    # ------------------------------------------------------------ pages
    def _page_welcome(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setSpacing(12)
        icon_label = OrbitWordmark()
        icon_label.setFixedHeight(100)
        v.addWidget(icon_label)
        v.addWidget(_title("Welcome to AniPresence"))
        v.addWidget(_body(
            "AniPresence detects the anime playing in your browser and mirrors "
            "it to Discord as a Rich Presence. A few quick steps and you're set."
        ))
        v.addStretch(1)
        return page

    def _page_discord(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setSpacing(10)
        v.addWidget(_title("Discord Rich Presence"))
        v.addWidget(_body(
            "Paste your Discord application's ID below. You can create one in "
            "seconds at the Discord Developer Portal — an unverified app shows "
            "the presence on your own profile."
        ))
        self.discord_id_edit = QLineEdit()
        self.discord_id_edit.setPlaceholderText("Paste your Application ID")
        self.discord_id_edit.setText(self.cfg.data.discord_application_id)
        v.addWidget(self.discord_id_edit)
        get_id = QPushButton("Open Discord Developer Portal")
        get_id.setObjectName("ghost")
        get_id.clicked.connect(
            lambda: __import__("webbrowser").open(
                "https://discord.com/developers/applications"
            )
        )
        v.addWidget(get_id)
        self.rpc_check = QCheckBox("Show my activity in Discord")
        self.rpc_check.setChecked(self.cfg.data.rpc_enabled)
        v.addWidget(self.rpc_check)
        v.addStretch(1)
        return page

    def _page_browser(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setSpacing(10)
        v.addWidget(_title("Connect your browser"))
        v.addWidget(_body(
            "In Chrome or Edge, open Extensions, enable Developer mode and choose "
            "Load unpacked. Select the Bridge folder below, then refresh your "
            "episode tab. AniPresence pairs automatically."
        ))
        folder = QPushButton("Open Bridge folder")
        folder.clicked.connect(self._open_bridge_folder)
        v.addWidget(folder)
        self.fallback = QCheckBox("Use remote debugging if Bridge disconnects")
        self.fallback.setChecked(self.cfg.data.remote_debugging_fallback)
        v.addWidget(self.fallback)
        self.launch_chrome_check = QCheckBox("Launch the fallback browser automatically")
        self.launch_chrome_check.setEnabled(self.fallback.isChecked())
        self.fallback.toggled.connect(self.launch_chrome_check.setEnabled)
        self.launch_chrome_check.setChecked(self.cfg.data.chrome_auto_launch)
        v.addWidget(self.launch_chrome_check)
        v.addWidget(QLabel("Fallback browser"))
        self.browser_combo = QComboBox()
        self.browser_combo.addItems(["Chrome", "Brave", "Edge", "Opera"])
        self.browser_combo.setCurrentIndex(BROWSER_INDEX.get(self.cfg.data.browser, 0))
        self.browser_combo.setEnabled(self.fallback.isChecked())
        self.fallback.toggled.connect(self.browser_combo.setEnabled)
        v.addWidget(self.browser_combo)
        v.addStretch(1)
        return page

    def _open_bridge_folder(self):
        import os
        import sys
        from pathlib import Path
        from ..browser.sites import extension_directory
        folder = Path(sys.executable).parent / "extension" if getattr(sys, "frozen", False) else extension_directory()
        os.startfile(folder)

    def _page_anilist(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setSpacing(10)
        v.addWidget(_title("AniList (optional)"))
        v.addWidget(_body(
            "Enter your public AniList username to import your watch history "
            "into Statistics. You can add more accounts later in Settings. "
            "Each account keeps its own history."
        ))
        self.anilist_edit = QLineEdit()
        self.anilist_edit.setPlaceholderText("Your public AniList username")
        self.anilist_edit.setText(
            self.controller.active_anilist_account
            or self.cfg.data.anilist_username
        )
        v.addWidget(self.anilist_edit)
        v.addStretch(1)
        return page

    def _page_done(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setSpacing(12)
        v.addWidget(_title("You're all set"))
        self.summary_label = _body("")
        v.addWidget(self.summary_label)
        v.addWidget(_body(
            "Click the browser indicator at the top of AniPresence to see "
            "what’s connected or repair the connection."
        ))
        v.addStretch(1)
        return page

    # ------------------------------------------------------------ nav
    def _advance(self):
        if self._page < len(self.pages) - 1:
            self._go(1)
        else:
            self._finish()

    def _go(self, delta):
        self._page = max(0, min(len(self.pages) - 1, self._page + delta))
        self.stack.setCurrentIndex(self._page)
        self._update_buttons()

    def _update_buttons(self):
        self.back_btn.setEnabled(self._page > 0)
        is_last = self._page == len(self.pages) - 1
        if is_last:
            fallback = self.browser_combo.currentText()
            self.summary_label.setText(
                f"AniPresence Bridge will check for episodes first. {fallback} remote debugging is enabled as a fallback."
                if self.fallback.isChecked() else
                "Play an episode in a tab with AniPresence Bridge enabled. Your progress will appear on Overview."
            )
        self.next_btn.setText("Get started" if is_last else "Next")

    # ------------------------------------------------------------ apply
    def _finish(self):
        app_id = self.discord_id_edit.text().strip()
        self.cfg.set(
            discord_application_id=app_id,
            rpc_enabled=self.rpc_check.isChecked(),
            remote_debugging_fallback=self.fallback.isChecked(),
            chrome_auto_launch=self.launch_chrome_check.isChecked(),
            browser=BROWSER_VALUE.get(self.browser_combo.currentIndex(), "chrome"),
            onboarding_complete=True,
        )
        username = self.anilist_edit.text().strip()
        self.controller.chrome.browser = self.cfg.data.browser
        if username:
            if username not in self.controller.anilist_accounts:
                self.controller.add_anilist_account(username)
            else:
                self.controller.switch_anilist_account(username)
        self.controller.reconnect_discord()
        self.accept()
