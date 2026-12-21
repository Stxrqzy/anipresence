"""Single-line Overview shelves and their loading states."""
import time

from PySide6.QtCore import Qt, QRectF, QTimer, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter, QLinearGradient
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QPushButton, QWidget, QSizePolicy

from .library import PosterGrid
from .motion import duration


def motion_enabled(widget):
    cfg = widget.window().cfg.data
    return cfg.smooth_animations and getattr(cfg, "performance_profile", "") != "low"


class PosterRow(PosterGrid):
    """Retain shared hover, status menu, item activation and keyboard behavior."""
    def __init__(self):
        super().__init__(catalogue=True)
        self.setWrapping(False)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.horizontalScrollBar().valueChanged.connect(self.reset_hover)
        self.status_requested.connect(lambda entry, pos: self.window()._library_modern.show_status_menu(entry, pos))

    def reflow(self):
        # The dashboard sets cell sizes from the widget's size/density preferences.
        self.doItemsLayout()


class RowControls(QWidget):
    def __init__(self, view, title):
        super().__init__()
        self.view = view
        view.setAccessibleName(title)
        view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bar = view.horizontalScrollBar()
        self.animation = QPropertyAnimation(self.bar, b"value", self)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.back, self.forward = QPushButton("‹"), QPushButton("›")
        for button, name, step in ((self.back, "Previous", -1), (self.forward, "Next", 1)):
            button.setObjectName("overviewArrow")
            button.setAccessibleName(f"{name} · {title}")
            button.setToolTip(button.accessibleName())
            button.setFixedSize(40, 40)
            button.clicked.connect(lambda _, direction=step: self.page(direction))
            layout.addWidget(button)
        self.bar.rangeChanged.connect(self.sync)
        self.bar.valueChanged.connect(self.sync)
        self.sync()

    def sync(self):
        self.setVisible(self.bar.maximum() > self.bar.minimum() and not self.view.isHidden())
        self.back.setEnabled(self.bar.value() > self.bar.minimum())
        self.forward.setEnabled(self.bar.value() < self.bar.maximum())

    def page(self, direction):
        target = self.animation.endValue() if self.animation.state() == QPropertyAnimation.Running else self.bar.value()
        self.animation.stop()
        step = max(1, self.view.viewport().width() - 36)
        target = max(0, min(target + direction * step, self.bar.maximum()))
        if not motion_enabled(self):
            self.bar.setValue(target)
            return
        self.animation.setDuration(duration(self.window().cfg.data, 210))
        self.animation.setStartValue(self.bar.value())
        self.animation.setEndValue(target)
        self.animation.start()

    def hideEvent(self, event):
        self.animation.stop()
        super().hideEvent(event)


class RowSkeleton(QWidget):
    """Draw a single clipped row. Only animate while it is actually on screen."""
    def __init__(self, title):
        super().__init__()
        self.setAccessibleName(f"Loading {title}")
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self.tick)
        self.hide()

    def start(self, size):
        self.cell = size
        self.setFixedHeight(size.height())
        self.show()
        self.update()

    def animated(self):
        return motion_enabled(self) and not self.window().isMinimized() and not self.visibleRegion().isEmpty()

    def tick(self):
        if not self.animated():
            self.timer.stop()
        self.update()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        color = QColor("#000000" if self.window()._applied_theme == "light" else "#ffffff")
        color.setAlpha(20)
        p.setBrush(color)
        if self.animated():
            if not self.timer.isActive():
                self.timer.start()
            x = (time.monotonic() % 1.6 / 1.6) * (self.width() + 360) - 360
            gradient = QLinearGradient(x, 0, x + 360, 0)
            gradient.setColorAt(0, color)
            gradient.setColorAt(1, color)
            color.setAlpha(44)
            gradient.setColorAt(.5, color)
            p.setBrush(gradient)
        width, height = self.cell.width(), self.cell.height()
        for x in range(0, self.width(), width):
            if height > 120:
                p.drawRoundedRect(QRectF(x+7, 5, width-14, height-38), 18, 18)
                p.drawRoundedRect(QRectF(x+9, height-22, width*.68, 12), 6, 6)
            else:
                p.drawRoundedRect(QRectF(x+10, 8, 44, height-16), 8, 8)
                for y, length in ((20, .65), (47, .44)):
                    p.drawRoundedRect(QRectF(x+68, y, width*length, 12), 6, 6)
