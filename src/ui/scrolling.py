"""Smooth wheel scrolling without accidental edits to settings controls."""
from PySide6.QtCore import QObject, QEvent, QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtWidgets import QAbstractScrollArea, QAbstractSpinBox, QComboBox, QSlider, QWidget
from .motion import duration


class ScrollController(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.animations = {}

    def install(self, container=None):
        root = container or self.window
        areas = root.findChildren(QAbstractScrollArea)
        if isinstance(root, QAbstractScrollArea):
            areas.append(root)
        for area in areas:
            # Popup option lists retain their native interaction.
            if area.window() is not self.window:
                continue
            area.viewport().installEventFilter(self)
            area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for control in root.findChildren(QWidget):
            if not isinstance(control, (QComboBox, QAbstractSpinBox, QSlider)):
                continue
            control.installEventFilter(self)
            if isinstance(control, QAbstractSpinBox):
                control.lineEdit().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Hide and isinstance(obj.parentWidget(), QAbstractScrollArea):
            animation = self.animations.get(obj.parentWidget().verticalScrollBar())
            if animation:
                animation.stop()
        if event.type() != QEvent.Wheel:
            return False
        parent = obj
        control = isinstance(obj, (QComboBox, QAbstractSpinBox, QSlider)) or isinstance(obj.parentWidget(), QAbstractSpinBox)
        if isinstance(obj, QComboBox) and obj.view().isVisible():
            return False
        pixel = event.pixelDelta().y()
        direction = pixel or event.angleDelta().y()
        if not direction:
            return control
        area = None
        while parent is not None:
            if isinstance(parent, QAbstractScrollArea):
                area = parent
                bar = area.verticalScrollBar()
                if (direction > 0 and bar.value() > bar.minimum()) or (direction < 0 and bar.value() < bar.maximum()):
                    break
            parent = parent.parentWidget()
        if area is None:
            return control
        bar = area.verticalScrollBar()
        animation = self.animations.get(bar)
        if animation is None:
            animation = QPropertyAnimation(bar, b"value", bar)
            animation.setEasingCurve(QEasingCurve.OutCubic)
            self.animations[bar] = animation
            bar.destroyed.connect(lambda: self.animations.pop(bar, None))
        delta = pixel or event.angleDelta().y()/120*max(60, min(120, bar.singleStep()*3))
        cfg = self.window.cfg.data
        immediate = pixel or not cfg.smooth_animations or getattr(cfg, "performance_profile", "") == "low"
        target = bar.value()
        if not immediate and animation.state() == QPropertyAnimation.Running:
            # Accumulate successive wheel steps, but reverse without coasting.
            if (animation.endValue()-target)*delta < 0:
                target = animation.endValue()
        animation.stop()
        target = max(bar.minimum(), min(bar.maximum(), round(target-delta)))
        if immediate:
            bar.setValue(target)
        elif target != bar.value():
            animation.setDuration(min(220, duration(cfg, 145)))
            animation.setStartValue(bar.value())
            animation.setEndValue(target)
            animation.start()
        event.accept()
        return True
