"""User-only desktop IPC. Accept only a reveal or a strict Marketplace item ID."""
import hashlib
import os
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from ..core.marketplace import parse_link


class DesktopInstance(QObject):
    def __init__(self, profile):
        super().__init__()
        path = Path(profile).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.name = "anipresence-"+hashlib.sha256(os.fsencode(os.path.normcase(path))).hexdigest()[:32]
        self.lock = QLockFile(str(path)+".instance")
        self.lock.setStaleLockTime(0)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.setMaxPendingConnections(8)
        self.server.newConnection.connect(self.accept)
        self.window = None
        self.pending = []

    def start(self, link="", autostart=False):
        if link:
            parse_link(link)
        if self.lock.tryLock(0):
            if os.name != "nt":
                QLocalServer.removeServer(self.name)
            if not self.server.listen(self.name):
                self.lock.unlock()
                raise OSError("Could not start the local AniPresence listener.")
            if link:
                self.pending.append(link)
            return True
        if autostart:
            return False
        socket = QLocalSocket()
        socket.connectToServer(self.name)
        if not socket.waitForConnected(3000):
            raise OSError("AniPresence is still starting. Open the item again in a moment.")
        socket.write((link or "show").encode("ascii")+b"\n")
        socket.flush()
        if not socket.bytesAvailable() and not socket.waitForReadyRead(8000):
            raise OSError("The running window did not respond. Check AniPresence in the system tray.")
        if bytes(socket.readAll()) != b"ok":
            raise OSError("Finish the open Marketplace request first.")
        return False

    def accept(self):
        while self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            client.setReadBufferSize(160)
            client.disconnected.connect(client.deleteLater)
            timeout = QTimer(client)
            timeout.setSingleShot(True)
            timeout.timeout.connect(client.abort)
            timeout.start(3000)
            client.readyRead.connect(lambda c=client: self.receive(c))
            if client.bytesAvailable():
                self.receive(client)

    def receive(self, client):
        if not client.canReadLine():
            if client.bytesAvailable() >= 150:
                client.abort()
            return
        try:
            data = bytes(client.readAll()).decode("ascii")
            if not data.endswith("\n") or data.count("\n") != 1:
                raise ValueError()
            link = data[:-1]
            if link != "show":
                parse_link(link)
            if len(self.pending) >= 4 or (self.window and (
                    self.window._quitting or self.window._closing_fade or self.window.marketplace.busy)):
                raise ValueError()
        except ValueError:
            client.write(b"busy")
        else:
            if link not in self.pending:
                self.pending.append(link)
            client.write(b"ok")
            QTimer.singleShot(0, self.dispatch)
        client.disconnectFromServer()

    def attach(self, window):
        self.window = window
        window.marketplace.finished.connect(self.dispatch)
        self.dispatch()

    def dispatch(self):
        if not self.window or self.window.marketplace.busy:
            return
        while self.pending:
            link = self.pending.pop(0)
            self.window._animated_restore()
            if link != "show":
                self.window.marketplace.request(link)
                break

    def close(self):
        self.pending.clear()
        self.server.close()
        self.lock.unlock()
