"""Cinematic, source-labelled Rewind with direct-resolution exports."""
from datetime import date, timedelta
from PySide6.QtCore import Qt, QRectF, QDate, QPropertyAnimation
from PySide6.QtGui import QPainter, QLinearGradient, QColor, QFont, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QComboBox, QDateEdit, QFileDialog, QGraphicsOpacityEffect)
from .workspace_widgets import AccountDialog
from .tasks import LatestTask
from ..core.rewind import build_rewind
from ..core.insights import reading_summary, build_insights
from ..core.reading import ReadingLibrary


def draw_slide(painter, slide, index, count):
    gradient = QLinearGradient(0, 0, 1920, 1080)
    colors = [("#27204a", "#091b25"), ("#2b1739", "#111729"), ("#153c3b", "#111626")]
    for stop, color in zip((0, 1), colors[index % len(colors)]):
        gradient.setColorAt(stop, QColor(color))
    painter.fillRect(QRectF(0, 0, 1920, 1080), gradient)
    painter.setPen(Qt.NoPen); painter.setBrush(QColor(255, 255, 255, 8))
    painter.drawEllipse(QRectF(1260, -180, 900, 900))
    def text(rect, value, size, color="#f5f0ff", bold=False):
        font = QFont("Segoe UI"); font.setPixelSize(size); font.setBold(bold)
        painter.setFont(font); painter.setPen(QColor(color))
        painter.drawText(QRectF(*rect), Qt.TextWordWrap | Qt.AlignLeft, value)
    text((100, 65, 1720, 60), f"ANIPRESENCE / REWIND                                  {index+1:02d} / {count:02d}", 30, "#bfb0ef", True)
    text((100, 160, 1720, 190), slide["title"], 82, bold=True)
    text((105, 350, 1710, 65), slide["subtitle"], 44, "#c2bed5")
    y = 455
    if slide["metric"]:
        text((100, 440, 1720, 130), slide["metric"], 106, bold=True)
        text((105, 580, 1710, 65), slide["caption"], 40, "#c2bed5")
        y = 670
    spacing = 65 if slide["metric"] else 85
    for line in slide["lines"]:
        text((105, y, 1710, spacing), line, 40 if slide["metric"] else 46)
        y += spacing
    text((105, 950, 1710, 120), slide["source"], 44, "#b4b5ca")


def rewind_image(slide, index, count, width=1920, height=1080):
    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor("#11111b"))
    painter = QPainter(image); painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(width/1920, height/1080); draw_slide(painter, slide, index, count); painter.end()
    return image


class StoryCanvas(QWidget):
    def __init__(self):
        super().__init__()
        self.slides = []; self.index = 0
        self.setMinimumSize(360, 260)

    def paintEvent(self, event):
        if not self.slides:
            return
        painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing)
        scale = min(self.width()/1920, self.height()/1080)
        painter.translate((self.width()-1920*scale)/2, (self.height()-1080*scale)/2)
        painter.scale(scale, scale)
        draw_slide(painter, self.slides[self.index], self.index, len(self.slides))


class RewindDialog(AccountDialog):
    def __init__(self, owner, snapshot=None):
        super().__init__(owner, "AniPresence Rewind")
        self.resize(min(1100, max(600, owner.width()-40)), min(800, max(550, owner.height()-60)))
        self.request = 0
        self.snapshot = snapshot
        row = QHBoxLayout()
        self.mode = QComboBox(); self.mode.addItems(["Combined", "Anime", "Reading"])
        self.period = QComboBox(); self.period.addItems(["This year", "Last year", "This month", "All time", "Custom"])
        row.addWidget(self.mode); row.addWidget(self.period); self.body.addLayout(row)
        row = QHBoxLayout()
        self.start, self.end = QDateEdit(), QDateEdit()
        for widget in (self.start, self.end):
            widget.setCalendarPopup(True); widget.setDisplayFormat("yyyy-MM-dd"); row.addWidget(widget)
        row.addWidget(self.button("Apply range", self.load)); self.body.addLayout(row)
        self.canvas = StoryCanvas(); self.body.addWidget(self.canvas, 1)
        row = QHBoxLayout()
        row.addWidget(self.button("← Previous", lambda: self.move(-1)))
        row.addWidget(self.button("Next →", lambda: self.move(1)))
        self.resolution = QComboBox(); self.resolution.addItem("HD", (1920, 1080)); self.resolution.addItem("4K", (3840, 2160))
        row.addWidget(self.resolution); row.addWidget(self.button("Export slide", self.export)); self.body.addLayout(row)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.export_task = LatestTask(self); self.export_task.completed.connect(self.exported)
        self.effect = QGraphicsOpacityEffect(self.canvas); self.canvas.setGraphicsEffect(self.effect)
        self.effect.setOpacity(1)
        self.fade = QPropertyAnimation(self.effect, b"opacity", self); self.fade.setDuration(180)
        self.left = QShortcut(QKeySequence(Qt.Key_Left), self); self.left.activated.connect(lambda: self.move(-1))
        self.right = QShortcut(QKeySequence(Qt.Key_Right), self); self.right.activated.connect(lambda: self.move(1))
        self.period.currentIndexChanged.connect(self.range_changed); self.mode.currentIndexChanged.connect(self.load)
        if snapshot:
            self.period.setCurrentText("Custom")
            self.start.setDate(QDate.fromString(snapshot["start"], "yyyy-MM-dd"))
            self.end.setDate(QDate.fromString(snapshot["end"], "yyyy-MM-dd"))
            self.mode.blockSignals(True); self.mode.setCurrentText(snapshot["mode"]); self.mode.blockSignals(False)
            self.loaded(self.request, snapshot)
        else:
            self.range_changed()

    def range_changed(self):
        today = date.today(); period = self.period.currentText()
        if period == "Custom":
            return
        start = today.replace(month=1, day=1)
        end = today
        if period == "Last year":
            start, end = date(today.year-1, 1, 1), date(today.year-1, 12, 31)
        elif period == "This month":
            start = today.replace(day=1)
        elif period == "All time":
            start = date(1970, 1, 1)
        self.start.setDate(QDate(start.year, start.month, start.day)); self.end.setDate(QDate(end.year, end.month, end.day))
        self.load()

    def load(self):
        if not self.current_account():
            return
        start, end = self.start.date().toPython(), self.end.date().toPython()
        if start > end:
            self.notice.setText("Choose a valid date range."); return
        self.request += 1
        mode, all_time = self.mode.currentText(), self.period.currentText() == "All time"
        path, account = self.owner.controller.reading_tracker.path, self.account
        log = self.owner.controller.watchlog
        def work():
            library = ReadingLibrary(path, account)
            return build_insights(log.analytics(), reading_summary(library.store, start, end),
                                  library.all_entries(), start, end, mode, all_time)
        self.task.submit(self.request, work)

    def loaded(self, request, result):
        if request != self.request or not self.current_account():
            return
        if result.get("error"):
            self.notice.setText(result["error"]); return
        self.snapshot = result
        self.canvas.slides = build_rewind(result); self.canvas.index = 0; self.canvas.update()
        self.notice.setText("Local, source-labelled Rewind · ← / → to move · exports contain this slide only.")

    def move(self, delta):
        if not self.canvas.slides or not self.current_account():
            return
        self.canvas.index = (self.canvas.index+delta) % len(self.canvas.slides)
        self.canvas.update(); self.fade.stop()
        if self.owner.cfg.data.smooth_animations and self.owner.cfg.data.performance_profile != "low":
            self.fade.setStartValue(.25); self.fade.setEndValue(1); self.fade.start()
        else:
            self.effect.setOpacity(1)

    def export(self):
        if not self.canvas.slides or self.export_task.running or not self.current_account():
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Export Rewind slide", "anipresence-rewind.png", "PNG (*.png)")
        if not filename:
            return
        index, count = self.canvas.index, len(self.canvas.slides)
        slide = self.canvas.slides[index]; width, height = self.resolution.currentData()
        def work():
            if not rewind_image(slide, index, count, width, height).save(filename, "PNG"):
                raise ValueError("Could not save Rewind image")
            return {"message": f"Exported {width}×{height}."}
        self.export_task.submit(self.generation, work)

    def exported(self, generation, result):
        if self.current_account():
            self.notice.setText(result.get("error") or result["message"])
