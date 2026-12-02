"""Small theme-aware primitives for account-bound workspace dialogs."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QMenu

from .dialogs import ReferenceDialog


class AccountDialog(ReferenceDialog):
    def __init__(self, owner, title):
        super().__init__(owner, title)
        self.owner = owner
        self.account = owner.controller.active_anilist_account
        self.generation = owner.controller._account_generation
        self.setWindowTitle(title)
        self.setObjectName("workspaceDialog")
        self.resize(min(820, max(400, owner.width()-40)), min(680, max(300, owner.height()-60)))
        owner.bridge.recent.connect(self._account_event)

    def _account_event(self, *_):
        if not self.current_account():
            self.reject()

    def current_account(self):
        valid = self.generation == self.owner.controller._account_generation
        if not valid:
            self.notice.setText("Account changed. Close and reopen this view.")
        return valid

    @staticmethod
    def button(label, callback):
        button = QPushButton(label)
        button.clicked.connect(callback)
        return button

    @staticmethod
    def menu_button(label, actions):
        button = QPushButton(label)
        menu = QMenu(button)
        for title, callback in actions:
            menu.addAction(title, callback)
        button.setMenu(menu)
        return button
