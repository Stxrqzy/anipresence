"""Explicit user actions only. Never send account, project or playback data."""
from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import QMenu, QMessageBox, QPushButton

from anipresence_sdk.community import LINKS, MARKETPLACE as ORIGIN

MARKETPLACE = ORIGIN + "/#/extensions"


def open_resource(parent, url):
    if (url == MARKETPLACE or url in LINKS.values()) and not QDesktopServices.openUrl(QUrl(url)):
        QMessageBox.information(parent, "Open in your browser", "Copy this address into your browser:\n"+url)


class ResourceMenu(QMenu):
    def __init__(self, parent):
        super().__init__(parent)
        for name, url in LINKS.items():
            if name in ("Request website support", "SDK documentation"):
                self.addSeparator()
            action = QAction(name, self)
            action.setData(url)
            self.addAction(action)
        self.triggered.connect(self.open_link)

    def open_link(self, action):
        open_resource(self.window(), action.data())


def resources(parent, title="Help & community"):
    button = QPushButton(title, parent)
    button.setMenu(ResourceMenu(button))
    return button
