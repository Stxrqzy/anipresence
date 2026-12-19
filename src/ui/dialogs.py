"""Shared reference-style modal surfaces with a static blurred backdrop."""
from PySide6.QtCore import Qt, QRectF, QEvent
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtWidgets import (QDialog, QWidget, QLabel, QVBoxLayout, QHBoxLayout,
                              QPushButton, QGraphicsBlurEffect)
from .sidebar import colors
from .polish import controls_qss
from ..logo import logo_pixmap


class DialogBackdrop(QWidget):
    def __init__(self, owner):
        from .frost import enabled
        snapshot = owner.grab() if enabled(owner) else None
        super().__init__(owner)
        self.setObjectName("dialogBackdrop")
        self.image = QLabel(self)
        if snapshot is not None:
            self.image.setPixmap(snapshot)
            self.image.setScaledContents(True)
            blur = QGraphicsBlurEffect(self.image); blur.setBlurRadius(12)
            self.image.setGraphicsEffect(blur)
        self.veil = QWidget(self)
        self.veil.setStyleSheet("background:rgba(5,4,14,145);")
        self.setGeometry(owner.rect())
        owner.installEventFilter(self)

    def resizeEvent(self, event):
        self.image.setGeometry(self.rect()); self.veil.setGeometry(self.rect())
        super().resizeEvent(event)

    def eventFilter(self, watched, event):
        if watched is self.parentWidget() and event.type() == QEvent.Resize:
            self.setGeometry(watched.rect())
        return False


class ReferenceDialog(QDialog):
    def __init__(self, owner, title, subtitle=""):
        super().__init__(owner, Qt.Dialog | Qt.FramelessWindowHint)
        self.owner = owner
        self.backdrop = None
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowModality(Qt.WindowModal)
        self.setWindowTitle(title)
        self.setObjectName("referenceDialog")
        self.outer = QVBoxLayout(self); self.outer.setContentsMargins(24,24,24,24); self.outer.setSpacing(18)
        header = QHBoxLayout(); header.setSpacing(14)
        logo = QLabel(); logo.setPixmap(logo_pixmap(44)); logo.setFixedSize(48,48)
        header.addWidget(logo)
        labels = QVBoxLayout(); labels.setSpacing(4)
        self.heading = QLabel(title); self.heading.setObjectName("dialogHeading"); labels.addWidget(self.heading)
        self.heading.setTextFormat(Qt.PlainText)
        self.notice = QLabel(subtitle); self.notice.setWordWrap(True); self.notice.setTextFormat(Qt.PlainText)
        self.notice.setObjectName("dialogSubtitle"); labels.addWidget(self.notice)
        header.addLayout(labels,1)
        close = QPushButton("×"); close.setObjectName("dialogDismiss"); close.setFixedSize(36,36)
        close.setAccessibleName("Close"); close.clicked.connect(self.reject)
        header.addWidget(close,0,Qt.AlignTop); self.outer.addLayout(header)
        self.body = QVBoxLayout(); self.body.setSpacing(12); self.outer.addLayout(self.body,1)
        self.refresh_style()

    def refresh_style(self):
        c = colors(self.owner)
        accent = c["accent"].name()
        self.setStyleSheet(controls_qss(self.owner._applied_theme, accent) + f"""
            QDialog#referenceDialog, QDialog#workspaceDialog, QDialog#quickSearchDialog {{
                color:{c['text'].name()};background:transparent;}}
            QLabel {{background:transparent;color:{c['text'].name()};}}
            QLabel#dialogHeading {{font-size:23px;font-weight:700;}}
            QLabel#dialogSubtitle {{font-size:13px;color:{c['muted'].name()};}}
            QPushButton {{background:{c['surface'].name()};color:{c['text'].name()};
                border:1px solid {c['edge'].name()};border-radius:12px;padding:10px 14px;}}
            QPushButton:hover {{border-color:{accent};}}
            QPushButton:checked {{background:{c['accent'].darker(220).name()};color:white;border-color:{accent};}}
            QPushButton#primaryAction {{background:{accent};color:white;border-color:{accent};font-weight:600;}}
            QPushButton#dialogDismiss {{font-size:24px;padding:0;}}
            QLineEdit, QComboBox {{background:{c['surface'].name()};color:{c['text'].name()};
                border:1px solid {c['edge'].name()};border-radius:12px;padding:10px;min-height:22px;}}
            QLineEdit:focus {{border-color:{accent};}}
            QListWidget {{background:transparent;color:{c['text'].name()};border:0;outline:0;}}
            QListWidget::item {{background:transparent;padding:0;}}
            QListWidget::item:selected {{background:{c['accent'].darker(180).name()};color:white;}}
            QCheckBox {{background:transparent;color:{c['text'].name()};spacing:8px;}}
            QTableView {{background:{c['background'].name()};color:{c['text'].name()};
                gridline-color:{c['edge'].name()};selection-background-color:{accent};}}
            QHeaderView::section {{background:{c['surface'].name()};color:{c['text'].name()};padding:7px;}}
        """)

    def showEvent(self, event):
        self.refresh_style()
        if self.owner.isVisible() and self.backdrop is None:
            self.backdrop = DialogBackdrop(self.owner)
            self.destroyed.connect(self.backdrop.deleteLater)
            self.backdrop.show(); self.backdrop.raise_()
        area = self.owner.screen().availableGeometry().adjusted(12,12,-12,-12)
        self.resize(min(self.width(),area.width()), min(self.height(),area.height()))
        center = self.owner.frameGeometry().center()
        QDialog.move(self, max(area.left(), min(center.x()-self.width()//2, area.right()-self.width()+1)),
                     max(area.top(), min(center.y()-self.height()//2, area.bottom()-self.height()+1)))
        super().showEvent(event)

    def hideEvent(self, event):
        if self.backdrop is not None:
            self.backdrop.hide(); self.backdrop.deleteLater(); self.backdrop = None
        super().hideEvent(event)

    def paintEvent(self, event):
        from .frost import enabled
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        c = colors(self.owner)
        if enabled(self.owner):
            c["background"].setAlpha(230 if self.owner._applied_theme == "light" else 222)
        p.setBrush(c["background"]); p.setPen(QPen(c["edge"].lighter(125),1.2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),22,22)
