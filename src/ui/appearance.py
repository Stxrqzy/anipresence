"""Display preferences shared by built-in and saved themes."""
import re

from PySide6.QtCore import QTime, QTimer, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QComboBox, QHBoxLayout, QLabel,
                               QPushButton, QSlider, QTimeEdit, QVBoxLayout, QWidget)
from ..config import DISPLAY_RANGES


def scale_sheet(sheet, cfg):
    if cfg.text_scale != 100:
        sheet = re.sub(r"(font-size:\s*)(\d+)px",
                       lambda m: f"{m[1]}{round(int(m[2])*cfg.text_scale/100)}px", sheet)
    if cfg.interface_radius >= 0:
        sheet = re.sub(r"(border-radius:\s*)(1[0-9]|[89])px",
                       lambda m: f"{m[1]}{min(int(m[2]), cfg.interface_radius)}px", sheet)
    return sheet


def choose_accent(parent, original, preview=None):
    dialog = QColorDialog(QColor(original), parent)
    dialog.setWindowTitle("Choose accent color")
    dialog.setOption(QColorDialog.DontUseNativeDialog)
    sample = QLabel()
    sample.setAlignment(Qt.AlignCenter)
    sample.setMinimumHeight(40)
    dialog.layout().addWidget(sample)

    def show(color):
        if not color.isValid():
            return
        ink = "#17161e" if color.lightnessF() > .64 or color.green() > 165 else "#ffffff"
        sample.setText(f"Continue watching    ·    {color.name().upper()}")
        sample.setStyleSheet(f"background:{color.name()};color:{ink};border-radius:9px;font-weight:700;")
        if preview:
            preview(color.name())

    show(dialog.currentColor())
    dialog.currentColorChanged.connect(show)
    result = dialog.currentColor().name() if dialog.exec() else None
    dialog.deleteLater()
    return result


class DisplaySettings(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        cfg = owner.cfg.data
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        self.schedule = QWidget()
        times = QHBoxLayout(self.schedule)
        times.setContentsMargins(0, 0, 0, 0)
        times.addStretch(1)
        for name, value in (("Light from", cfg.day_start), ("Dark from", cfg.night_start)):
            field = QTimeEdit(QTime(value//60, value%60))
            field.setButtonSymbols(QTimeEdit.NoButtons)
            field.setAlignment(Qt.AlignCenter)
            field.setFixedWidth(102)
            field.setDisplayFormat("HH:mm")
            field.setAccessibleName(name)
            field.editingFinished.connect(self.update_schedule)
            times.addWidget(QLabel(name))
            times.addWidget(field)
        self.day, self.night = self.schedule.findChildren(QTimeEdit)
        self.notice = QLabel()
        self.notice.setObjectName("subLabel")
        self.notice.hide()
        body.addWidget(self.schedule)
        body.addWidget(self.notice)
        self.show_schedule(cfg.theme)
        row = QHBoxLayout()
        body.addLayout(row)
        row.addWidget(QLabel("Text size"))
        row.addStretch(1)
        self.scale = QComboBox()
        self.scale.setFixedWidth(120)
        self.scale.setAccessibleName("Interface text size")
        for percent in DISPLAY_RANGES["text_scale"]:
            self.scale.addItem(f"{percent}%", percent)
        self.scale.setCurrentIndex(self.scale.findData(cfg.text_scale))
        self.scale.currentIndexChanged.connect(self.apply)
        row.addWidget(self.scale)
        reset = QPushButton("Use theme defaults")
        reset.clicked.connect(self.reset)
        row.addWidget(reset)
        self.settle = QTimer(self, singleShot=True, interval=180)
        self.settle.timeout.connect(self.apply)
        for label, maximum, suffix, value in (("Corner radius", 19, " px", cfg.interface_radius),
                                              ("Panel opacity", 100, "%", cfg.panel_opacity)):
            row = QHBoxLayout()
            body.addLayout(row)
            field = QSlider(Qt.Horizontal)
            field.setRange(-1, maximum)
            field.setFixedHeight(28)
            field.setMaximumWidth(425)
            field.setAccessibleName(label)
            number = QLabel()
            number.setFixedWidth(72)
            number.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            field.valueChanged.connect(lambda n, out=number, unit=suffix:
                                       out.setText("Theme" if n == -1 else f"{n}{unit}"))
            field.setValue(value)
            if value == 0:
                number.setText(f"0{suffix}")
            field.valueChanged.connect(self.queue_apply)
            field.sliderReleased.connect(self.settle.start)
            caption = QLabel(label)
            caption.setBuddy(field)
            caption.setMinimumWidth(124)
            row.addWidget(caption)
            row.addStretch(1)
            row.addWidget(field, 1)
            row.addWidget(number)
        self.radius, self.opacity = self.findChildren(QSlider)
        hint = QLabel("Drag left to use the current theme’s corners and opacity.")
        hint.setWordWrap(True)
        hint.setObjectName("subLabel")
        body.addWidget(hint)

    def show_schedule(self, theme):
        self.schedule.setVisible(theme == "scheduled")
        self.notice.hide()

    def update_schedule(self):
        day, night = (f.time().hour()*60 + f.time().minute() for f in (self.day, self.night))
        if day == night:
            self.notice.setText("Choose different times. Your previous schedule is still active.")
            self.notice.show()
            return
        self.notice.hide()
        self.owner.cfg.set(day_start=day, night_start=night)
        self.owner._maybe_resync_system_theme()

    def reset(self):
        self.radius.setValue(-1)
        self.opacity.setValue(-1)
        self.scale.setCurrentIndex(self.scale.findData(100))
        self.apply()

    def queue_apply(self):
        if not self.sender().isSliderDown():
            self.settle.start()

    def apply(self):
        self.settle.stop()
        changes = dict(text_scale=self.scale.currentData(), interface_radius=self.radius.value(),
                       panel_opacity=self.opacity.value())
        if any(getattr(self.owner.cfg.data, k) != v for k, v in changes.items()):
            self.owner.cfg.set(**changes)
            self.owner._apply_stylesheet()
