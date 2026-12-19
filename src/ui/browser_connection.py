"""Shared, passive browser status and pairing controls."""
import time

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from .sidebar import colors, font


def tone(owner, state):
    light = owner._applied_theme == "light"
    return QColor({
        "Connected": "#08664c" if light else "#60e4b0",
        "Waiting for video": "#126293" if light else "#8ccfff",
        "Reconnecting": "#85520a" if light else "#ffcd80",
        "Disconnected": "#a92348" if light else "#ff91ab",
    }[state])


def draw_browser(painter, ink, x, y, size):
    painter.save()
    painter.translate(x, y)
    painter.scale(size / 24, size / 24)
    painter.setPen(QPen(ink, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(QRectF(2, 3, 20, 18), 4, 4)
    painter.drawLine(2, 9, 22, 9)
    painter.drawPoint(6, 6)
    painter.drawPoint(9, 6)
    painter.restore()


class ConnectionButton(QAbstractButton):
    """Keep the connection shortcut accessible even at the smallest window size."""
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedHeight(34)
        self.state = "Reconnecting"
        self.clicked.connect(owner._open_detection_diagnostics)
        self.refresh(owner.controller.browser_connection())

    def refresh(self, info):
        self.state = info["state"]
        self.setObjectName("chipOk" if info["connected"] or info["fallback"] else "chipBad")
        self.setText(f"{info['name']} · {self.state}")
        self.setAccessibleName(f"Browser connection: {self.text()}. Open diagnostics")
        self.setToolTip(f"{self.text()}\n{info['hint']}\nOpen detection diagnostics")
        self.reflow()
        self.update()

    def reflow(self):
        width = self.owner.width()
        from PySide6.QtGui import QFontMetrics
        metrics = QFontMetrics(font(self, 12, True))
        self.caption = self.state if width >= 760 else ""
        if width >= 1020 and metrics.horizontalAdvance(self.text()) <= width - 850:
            self.caption = self.text()
        self.setFixedWidth(metrics.horizontalAdvance(self.caption) + 45 if self.caption else 38)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ink = tone(self.owner, self.state)
        fill = QColor(ink)
        fill.setAlpha(39 if self.underMouse() or self.hasFocus() else 18)
        edge = QColor(ink)
        edge.setAlpha(230 if self.hasFocus() else 75)
        p.setPen(QPen(edge, 1.5 if self.hasFocus() else 1))
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 16, 16)
        draw_browser(p, ink, 10, 8, 17)
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        p.drawEllipse(QRectF(22, 20, 6, 6))
        p.setPen(ink)
        p.setFont(font(self, 12, True))
        p.drawText(self.rect().adjusted(33, 0, -6, 0), Qt.AlignVCenter, self.caption)
        p.end()


class BrowserIcon(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setFixedSize(QSize(48, 48))
        self.state = "Reconnecting"

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ink = tone(self.owner, self.state)
        fill = QColor(ink)
        fill.setAlpha(26)
        p.setBrush(fill)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(self.rect()), 15, 15)
        draw_browser(p, ink, 10, 10, 28)
        p.end()


class ConnectionCard(QFrame):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setObjectName("connectionCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(19, 17, 19, 17)
        layout.setSpacing(13)
        head = QHBoxLayout()
        head.setSpacing(14)
        self.icon = BrowserIcon(owner)
        head.addWidget(self.icon)
        info = QVBoxLayout()
        info.setSpacing(2)
        self.browser = QLabel()
        self.browser.setWordWrap(True)
        self.browser.setObjectName("connectionBrowser")
        self.state = QLabel()
        self.state.setObjectName("connectionState")
        info.addWidget(self.browser)
        info.addWidget(self.state)
        head.addLayout(info, 1)
        layout.addLayout(head)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setTextFormat(Qt.PlainText)
        layout.addWidget(self.hint)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setObjectName("connectionDetail")
        self.detail.setTextFormat(Qt.PlainText)
        layout.addWidget(self.detail)
        actions = QHBoxLayout()
        self.repair = QPushButton("Repair connection")
        self.repair.setObjectName("repairConnection")
        self.repair.setToolTip("Check the listener and refresh the installed Bridge pairing without closing any tabs.")
        self.repair.clicked.connect(self.request)
        self.folder = QPushButton("Bridge folder")
        self.folder.clicked.connect(owner._open_extension_folder)
        for button in (self.repair, self.folder):
            button.setCursor(Qt.PointingHandCursor)
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        self._style = None
        self.refresh(owner.controller.browser_connection())

    def request(self):
        self.owner.controller.repair_bridge()
        self.refresh(self.owner.controller.browser_connection())

    def refresh(self, info):
        self.icon.state = info["state"]
        self.icon.update()
        name = info["name"].upper()
        self.browser.setText("ANIPRESENCE BRIDGE" if name == "BRIDGE" else
                             name + ("  /  DEBUGGING" if info["fallback"] else "  /  ANIPRESENCE BRIDGE"))
        self.state.setText(info["state"])
        self.hint.setText(info["hint"])
        self.repair.setEnabled(not info["repairing"])
        self.repair.setText("Repairing…" if info["repairing"] else "Repair connection")
        last = info["last_activity"]
        stamp = time.strftime("%H:%M:%S", time.localtime(last)) if last else "No response yet"
        listener = f"Port {info['port']}" if info["running"] else "Listener stopped"
        self.detail.setText(f"{listener}    ·    Last contact: {stamp}")
        key = (self.owner._applied_theme, self.owner.cfg.data.accent, self.icon.state)
        if key == self._style:
            return
        self._style = key
        c = {k: v.name() for k, v in colors(self.owner).items()}
        ink = tone(self.owner, self.icon.state).name()
        self.setStyleSheet(f"""
            QFrame#connectionCard {{ background: {c['surface']}; border: 1px solid {c['edge']}; border-radius: 20px; }}
            QFrame#connectionCard QLabel {{ background: transparent; color: {c['text']}; font-size: 14px; }}
            QFrame#connectionCard QLabel#connectionState {{ color: {ink}; font-size: 21px; font-weight: 700; }}
            QFrame#connectionCard QLabel#connectionBrowser {{ color: {c['muted']}; font-size: 10px; font-weight: 700; letter-spacing: 1px; }}
            QFrame#connectionCard QLabel#connectionDetail {{ color: {c['muted']}; font-size: 12px; }}
            QFrame#connectionCard QPushButton {{ background: {c['background']}; color: {c['text']};
                border: 1px solid {c['edge']}; border-radius: 15px; padding: 7px 14px; min-height: 18px; font-size: 13px; }}
            QFrame#connectionCard QPushButton#repairConnection {{ background: {c['text']}; color: {c['background']}; font-weight: 600; }}
            QFrame#connectionCard QPushButton:hover, QFrame#connectionCard QPushButton:focus {{ border-color: {ink}; }}
        """)
