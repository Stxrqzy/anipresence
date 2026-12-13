"""Compact live detection pipeline status, shared by Settings and its dialog."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QFormLayout, QLabel, QDialog,
                              QScrollArea, QFrame, QPushButton)


class DiagnosticsPanel(QWidget):
    def __init__(self):
        super().__init__()
        body = QVBoxLayout(self); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(14)
        body.setAlignment(Qt.AlignTop)
        self.heading = QLabel(); self.heading.setObjectName("cardHeading"); self.heading.setWordWrap(True)
        self.hint = QLabel(); self.hint.setWordWrap(True); self.hint.setObjectName("subLabel")
        body.addWidget(self.heading); body.addWidget(self.hint)
        self.form = QFormLayout(); self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.form.setRowWrapPolicy(QFormLayout.WrapLongRows); body.addLayout(self.form)
        self.fields = {}
        for label in ("Browser", "Detection source", "Player", "Detected title", "Episode",
                      "Netflix", "AniList match", "Last poll", "Discord RPC", "Vencord"):
            value = QLabel("—"); value.setWordWrap(True); value.setTextFormat(Qt.PlainText)
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.fields[label] = value; self.form.addRow(label, value)

    def set_report(self, report):
        self.form.setRowVisible(self.fields["Netflix"], "Netflix" in report["rows"])
        self.heading.setText(report["title"]); self.hint.setText(report["hint"])
        for key, value in report["rows"].items():
            self.fields[key].setText(value)


class DiagnosticsDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setObjectName("themeEditor")
        self.setWindowTitle("Detection diagnostics"); self.resize(580, 680)
        outer = QVBoxLayout(self)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        host = QWidget(); body = QVBoxLayout(host); body.setSpacing(16)
        scroll.setWidget(host); outer.addWidget(scroll)
        self.panel = DiagnosticsPanel(); body.addWidget(self.panel)
        label = QLabel("Extension bridge"); label.setObjectName("sectionLabel"); body.addWidget(label)
        self.extension = QLabel(); self.extension.setWordWrap(True); self.extension.setTextFormat(Qt.PlainText)
        body.addWidget(self.extension); body.addStretch()
        self.resume = QPushButton("Resume auto detection")
        self.resume.clicked.connect(lambda: owner.detection_check.setChecked(True))
        outer.addWidget(self.resume)
        reconnect = QPushButton("Reconnect Discord"); reconnect.clicked.connect(owner.controller.reconnect_discord)
        outer.addWidget(reconnect)
        close = QPushButton("Close"); close.clicked.connect(self.accept); outer.addWidget(close)
        self.timer = QTimer(self); self.timer.setInterval(1000); self.timer.timeout.connect(self.refresh)
        self.refresh(); self.timer.start()
        self.finished.connect(self.timer.stop)

    def refresh(self):
        self.owner._refresh_extension_diagnostics()
        self.panel.set_report(self.owner.controller.detection_diagnostics())
        self.extension.setText(self.owner.extension_diagnostics.text())
        self.resume.setEnabled(not self.owner.cfg.data.detection_enabled)
