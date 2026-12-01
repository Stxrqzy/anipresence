"""Small theme-aware primitives for account-bound workspace dialogs."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QMenu

from .polish import controls_qss


class AccountDialog(QDialog):
    def __init__(self, owner, title):
        super().__init__(owner)
        self.owner = owner
        self.account = owner.controller.active_anilist_account
        self.generation = owner.controller._account_generation
        self.setWindowTitle(title)
        self.setObjectName("workspaceDialog")
        self.resize(min(820, max(400, owner.width()-40)), min(680, max(300, owner.height()-60)))
        light = owner._applied_theme == "light"
        base, ink = ("#fafafa", "#202020") if light else ("#111111", "#eeeeee")
        panel, edge = ("#eeeeee", "#d6d6dc") if light else ("#202024", "#38383f")
        if owner._applied_theme == "oled":
            base = "#000000"
        self.setStyleSheet(f"QDialog#workspaceDialog {{background:{base};color:{ink};}}"
                          f"QDialog#workspaceDialog QLabel {{color:{ink};}}" +
                          controls_qss(owner._applied_theme, owner.cfg.data.accent) +
                          f"QDialog#workspaceDialog QTableView {{background:{base};color:{ink};gridline-color:{edge};"
                          f"selection-background-color:{owner.cfg.data.accent};selection-color:white;}}"
                          f"QDialog#workspaceDialog QHeaderView::section {{background:{panel};color:{ink};"
                          f"padding:7px;border:0;border-bottom:1px solid {edge};}}")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(20, 20, 20, 20)
        self.body.setSpacing(12)
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setWordWrap(True)
        self.body.addWidget(self.notice)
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
