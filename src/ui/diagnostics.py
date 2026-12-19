"""Compact live detection pipeline status, shared by Settings and its dialog."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QDialog,
                              QScrollArea, QFrame, QPushButton)
from .browser_connection import ConnectionCard
from .sidebar import colors


class DiagnosticsPanel(QWidget):
    def __init__(self):
        super().__init__()
        body = QVBoxLayout(self); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(14)
        body.setAlignment(Qt.AlignTop)
        self.heading = QLabel(); self.heading.setObjectName("cardHeading"); self.heading.setWordWrap(True)
        self.hint = QLabel(); self.hint.setWordWrap(True); self.hint.setObjectName("subLabel")
        body.addWidget(self.heading); body.addWidget(self.hint)
        self.form = QFormLayout(); self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.form.setVerticalSpacing(8)
        self.form.setHorizontalSpacing(24)
        self.form.setRowWrapPolicy(QFormLayout.WrapLongRows); body.addLayout(self.form)
        self.fields = {}
        for label in ("Browser", "Detection source", "Player", "Detected title", "Episode",
                      "Netflix", "AniList match", "Last poll", "Discord RPC", "Vencord"):
            value = QLabel("—"); value.setWordWrap(True); value.setTextFormat(Qt.PlainText)
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            caption = QLabel(label)
            caption.setObjectName("subLabel")
            self.fields[label] = value; self.form.addRow(caption, value)

    def set_report(self, report):
        self.form.setRowVisible(self.fields["Netflix"], "Netflix" in report["rows"])
        self.heading.setText(report["title"]); self.hint.setText(report["hint"])
        for key, value in report["rows"].items():
            self.fields[key].setText(value)


class DiagnosticsDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setObjectName("browserDialog")
        self.setWindowTitle("Detection diagnostics")
        self.resize(566, min(768, owner.screen().availableGeometry().height() - 80))
        c = {k: v.name() for k, v in colors(owner).items()}
        self.setStyleSheet(f"""
            QDialog#browserDialog, QWidget#diagnosticsContent, QScrollArea {{ background: {c['background']}; }}
            QDialog#browserDialog QLabel {{ background: transparent; color: {c['text']}; font-size: 14px; }}
            QDialog#browserDialog QLabel#cardHeading {{ font-weight: 700; font-size: 18px; }}
            QDialog#browserDialog QLabel#subLabel {{ color: {c['muted']}; font-size: 13px; }}
            QDialog#browserDialog QPushButton#footerAction {{ color: {c['text']}; background: {c['surface']};
                border: 1px solid {c['edge']}; border-radius: 14px; padding: 8px 14px; }}
            QDialog#browserDialog QPushButton#footerAction:hover, QDialog#browserDialog QPushButton#footerAction:focus {{
                border-color: {c['accent']}; }}
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 16)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget(); host.setObjectName("diagnosticsContent")
        body = QVBoxLayout(host); body.setSpacing(16)
        scroll.setWidget(host); outer.addWidget(scroll)
        self.connection = ConnectionCard(owner)
        body.addWidget(self.connection)
        self.panel = DiagnosticsPanel(); body.addWidget(self.panel)
        self.extension = QLabel(); self.extension.setWordWrap(True); self.extension.setTextFormat(Qt.PlainText)
        self.extension.setObjectName("subLabel")
        body.addWidget(self.extension); body.addStretch()
        self.resume = QPushButton("Resume detection")
        self.resume.clicked.connect(lambda: owner.detection_check.setChecked(True))
        footer = QHBoxLayout()
        reconnect = QPushButton("Reconnect Discord"); reconnect.clicked.connect(owner.controller.reconnect_discord)
        close = QPushButton("Close"); close.clicked.connect(self.accept); close.setDefault(True)
        for button in (self.resume, reconnect, close):
            if button is close:
                footer.addStretch()
            button.setObjectName("footerAction")
            button.setCursor(Qt.PointingHandCursor)
            footer.addWidget(button)
        outer.addLayout(footer)
        self.timer = QTimer(self); self.timer.setInterval(1000); self.timer.timeout.connect(self.refresh)
        self.refresh(); self.timer.start()
        self.finished.connect(self.timer.stop)

    def refresh(self):
        ctrl = self.owner.controller
        info = ctrl.browser_connection()
        self.connection.refresh(info)
        report = ctrl.detection_diagnostics()
        self.panel.set_report(report)
        if report["stage"] in ("bridge_idle", "browser") and report["title"] != "Detection status is stale":
            self.panel.heading.setText("Detection details")
            self.panel.hint.hide()
        else:
            self.panel.hint.setVisible(report["hint"] != info["hint"])
        self.extension.setText(f"Bridge {info['version'] or '—'}    ·    Expected {info['expected']}    ·    "
                               f"Tab readers: {', '.join(info['readers'][:3]) or 'none'}")
        self.resume.setEnabled(not self.owner.cfg.data.detection_enabled)
        self.resume.setVisible(self.resume.isEnabled())
