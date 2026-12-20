"""On-demand trailer playback through the Windows system WebView2 runtime."""
import os
from pathlib import Path
import re
import secrets
import webbrowser

from PySide6.QtCore import QCoreApplication, QPluginLoader, Qt, QTimer, QUrl
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


def embed_url(url):
    """Only accept the exact HTTPS watch links produced by anime.details."""
    if not isinstance(url, str):
        return ""
    match = re.fullmatch(r"https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{1,80})", url)
    if match:
        return f"https://www.youtube-nocookie.com/embed/{match[1]}?autoplay=1"
    match = re.fullmatch(r"https://www\.dailymotion\.com/video/([A-Za-z0-9_-]{1,80})", url)
    if match:
        return f"https://www.dailymotion.com/embed/video/{match[1]}?autoplay=1"
    return ""


def _native_view():
    if QApplication.platformName() != "windows" or os.getenv("QT_WEBVIEW_PLUGIN") not in (None, "", "native", "webview2"):
        return None
    from PySide6.QtWebView import QWebView, QWebViewSettings

    # QWebView calls qFatal if Qt cannot load any backend. Check before construction.
    for root in QCoreApplication.libraryPaths():
        path = Path(root) / "webview/qtwebview_webview2.dll"
        if path.is_file() and QPluginLoader(str(path)).load():
            view = QWebView()
            view.settings().setAttribute(QWebViewSettings.WebAttribute.AllowFileAccess, False)
            return view
    return None


class _PlayerPage(QTcpServer):
    """Serve one fixed, sandboxed frame, then release the ephemeral loopback port.

    WebView2 ignores loadHtml's base URL. YouTube requires an HTTP referrer,
    which an about:blank or file: document cannot supply.
    """
    def __init__(self, parent, source):
        super().__init__(parent)
        self.path = "/" + secrets.token_urlsafe(24)
        self.body = (
            '<!doctype html><meta name="referrer" content="strict-origin">'
            '<style>body{margin:0;background:#000}iframe{border:0;width:100%;height:100vh;display:block}</style>'
            f'<iframe title="Trailer" src="{source}" sandbox="allow-scripts allow-same-origin allow-presentation" '
            'allow="autoplay; encrypted-media; fullscreen; picture-in-picture" allowfullscreen></iframe>'
        ).encode("ascii")
        self.newConnection.connect(self._accept)
        if not self.listen(QHostAddress.LocalHost, 0):
            raise OSError(self.errorString())
        self.url = QUrl(f"http://127.0.0.1:{self.serverPort()}{self.path}")

    def _accept(self):
        socket = self.nextPendingConnection()
        socket.setReadBufferSize(8192)
        socket.disconnected.connect(socket.deleteLater)
        socket.readyRead.connect(self._serve)
        QTimer.singleShot(5000, socket, socket.abort)

    def _serve(self):
        socket = self.sender()
        request = bytes(socket.peek(8192))
        if b"\r\n\r\n" not in request and len(request) < 8192:
            return
        if self.isListening() and request.startswith(f"GET {self.path} HTTP/1.1\r\n".encode("ascii")):
            self.close()
            socket.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
                         b"Cache-Control: no-store\r\nX-Frame-Options: DENY\r\nConnection: close\r\n"
                         + f"Content-Length: {len(self.body)}\r\n\r\n".encode("ascii") + self.body)
        socket.disconnectFromHost()


class _TrailerDialog(QDialog):
    def __init__(self, owner, view, url):
        super().__init__(owner)
        self.setWindowTitle("Trailer · AniPresence")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.view = view
        body = QVBoxLayout(self)
        self.player = QWidget.createWindowContainer(view, self)
        self.player.setMinimumSize(320, 180)
        body.addWidget(self.player, 1)
        bar = QHBoxLayout()
        self.status = QLabel("Loading trailer…")
        self.status.setWordWrap(True)
        bar.addWidget(self.status, 1)
        external = QPushButton("Open in browser")
        external.clicked.connect(self._external)
        bar.addWidget(external)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        bar.addWidget(close)
        body.addLayout(bar)
        width = min(960, int(owner.screen().availableGeometry().width() * .8))
        self.resize(width, width * 9 // 16 + 70)
        self.url = url
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self._failed)
        view.loadingChanged.connect(self._loading)

    def start(self, source):
        self.page = _PlayerPage(self, source)
        self.timeout.start(15000)
        self.view.setUrl(self.page.url)
        self.open()

    def _loading(self, info):
        if info.status().name == "Succeeded":
            self.timeout.stop()
            self.status.clear()
        elif info.status().name == "Failed":
            self._failed()

    def _failed(self):
        self.timeout.stop()
        self.page.close()
        self.player.hide()
        self.status.setText("The trailer couldn’t load here. Try opening it in your browser.")

    def _external(self):
        webbrowser.open(self.url)
        self.accept()

    def done(self, result):
        self.timeout.stop()
        self.page.close()
        self.view.stop()
        super().done(result)


def show_trailer(owner, url):
    """Open a nonblocking player or use the validated watch URL when unsupported."""
    source = embed_url(url)
    if not source:
        return None
    dialog = None
    try:
        view = _native_view()
        if view is not None:
            dialog = _TrailerDialog(owner, view, url)
            dialog.start(source)
            return dialog
    except (ImportError, OSError, RuntimeError):
        if dialog is not None:
            dialog.deleteLater()
    webbrowser.open(url)
    return None
