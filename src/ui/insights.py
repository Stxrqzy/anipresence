"""Responsive cross-media activity explorer and resolution-independent Wrapped."""
from datetime import date, timedelta
from PySide6.QtCore import Qt, QDate, QRectF, Signal, QTimer
from PySide6.QtGui import QImage, QPainter, QColor, QFont, QLinearGradient
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QComboBox,
                               QDateEdit, QListWidget, QListWidgetItem, QFileDialog, QLabel, QFrame, QToolTip,
                               QTabWidget, QWidget, QLineEdit)
from .cinema import action
from .details import text
from .tasks import LatestTask
from ..core.insights import reading_summary, build_insights, export_insights
from ..core.reading import ReadingLibrary
from ..core.watchlog import format_hours


class SourceChart(QFrame):
    selected = Signal(str, object)
    COLORS = {"anime_measured": "#b6a0ff", "anime_estimated": "#ffcc77", "reading_measured": "#65d9c4"}

    def __init__(self):
        super().__init__()
        self.values = {}; self.bucket = "day"; self.setMinimumHeight(190); self.setMouseTracking(True)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing)
        area = QRectF(48, 30, max(1, self.width()-70), max(1, self.height()-65))
        maximum = max((sum(v.values()) for v in self.values.values()), default=1) or 1
        painter.setPen(self.palette().windowText().color())
        painter.drawText(8, 20, f"Activity hours / {self.bucket} · Select a bar for its sources")
        painter.drawText(3, 48, f"{maximum/3600:.1f}h")
        step = area.width()/max(1, len(self.values))
        for index, (day, values) in enumerate(self.values.items()):
            bottom = area.bottom()
            for key, color in self.COLORS.items():
                height = area.height()*values[key]/maximum
                painter.fillRect(QRectF(area.left()+index*step+1, bottom-height, max(1, step-2), height), QColor(color))
                bottom -= height
            if index in {0, len(self.values)//2, len(self.values)-1}:
                painter.setPen(self.palette().windowText().color())
                label = day[:7] if self.bucket == "month" else day[5:]
                painter.drawText(QRectF(area.left()+index*step-15, area.bottom()+6, 70, 24), label)
        painter.end()

    def point(self, event):
        if not self.values:
            return None
        index = int((event.position().x()-48)/max(1, self.width()-70)*len(self.values))
        if not 0 <= index < len(self.values):
            return None
        return list(self.values.items())[index]

    def mouseMoveEvent(self, event):
        point = self.point(event)
        if point:
            day, values = point
            QToolTip.showText(event.globalPosition().toPoint(), day+"\n"+
                             "\n".join(f"{k.replace('_', ' ')}: {format_hours(v)}" for k, v in values.items()), self)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        point = self.point(event)
        if point and event.button() == Qt.LeftButton:
            self.selected.emit(*point)
        super().mousePressEvent(event)


def wrapped_image(snapshot, width=1920, height=1080):
    """Draw against the requested canvas; no widget grab or window-size dependency."""
    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor("#0b0d17"))
    painter = QPainter(image); painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(width/1920, height/1080)
    gradient = QLinearGradient(0, 0, 1920, 1080)
    gradient.setColorAt(0, QColor("#241d4a")); gradient.setColorAt(1, QColor("#0a151d"))
    painter.fillRect(QRectF(0, 0, 1920, 1080), gradient)
    def draw(rect, value, size, color="#f4f1ff", bold=False):
        font = QFont("Segoe UI"); font.setPixelSize(size); font.setBold(bold)
        painter.setFont(font); painter.setPen(QColor(color))
        painter.drawText(QRectF(*rect), Qt.TextWordWrap | Qt.AlignLeft, value)
    draw((100, 70, 1720, 80), "ANIPRESENCE / YOUR STORY", 30, "#c4b5fd", True)
    draw((100, 165, 1720, 190), snapshot["personality"], 92, bold=True)
    draw((105, 365, 1710, 100), f"{snapshot['mode']} · {snapshot['start']} — {snapshot['end']}", 30)
    total = snapshot["totals"]
    measured = total["anime_measured"]+total["reading_measured"]
    for x, value, caption in ((100, format_hours(measured), "measured time"),
                              (700, str(snapshot["active_days"]), "recorded active days"),
                              (1300, str(snapshot["best_streak"]), "best streak · days")):
        draw((x, 520, 520, 110), value, 76, bold=True)
        draw((x, 640, 520, 70), caption, 28, "#b7b7ce")
    draw((100, 780, 1720, 90), snapshot["explanation"], 32)
    draw((100, 930, 1720, 100),
         f"AniList estimates: {format_hours(total['anime_estimated'])} · Undated: {format_hours(total['undated'])}\n"
         "Reading time is measured. Personality is a transparent local summary, not a psychological assessment.",
         24, "#b7b7ce")
    painter.end()
    return image


def activity_image(snapshot, width=1920, height=1080):
    """Render a source-separated chart directly to the export canvas."""
    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied); image.fill(QColor("#10111b"))
    painter = QPainter(image); painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(width/1920, height/1080)
    font = QFont("Segoe UI"); font.setPixelSize(46); font.setBold(True); painter.setFont(font)
    painter.setPen(QColor("#f6f2ff"))
    painter.drawText(QRectF(100, 70, 1720, 80), f"AniPresence / {snapshot['mode']} activity")
    font.setPixelSize(28); font.setBold(False); painter.setFont(font)
    painter.drawText(QRectF(100, 170, 1720, 60), f"{snapshot['start']} — {snapshot['end']} · Hours per {snapshot['bucket']}")
    area = QRectF(150, 300, 1600, 520)
    values = snapshot["chart"]; maximum = max((sum(v.values()) for v in values.values()), default=1) or 1
    step = area.width()/max(1, len(values))
    for index, (day, sources) in enumerate(values.items()):
        bottom = area.bottom()
        for key, color in SourceChart.COLORS.items():
            height = area.height()*sources[key]/maximum
            painter.fillRect(QRectF(area.left()+index*step+1, bottom-height, max(1, step-2), height), QColor(color))
            bottom -= height
        if index in {0, len(values)//2, len(values)-1}:
            painter.setPen(QColor("#ccc9de"))
            painter.drawText(QRectF(area.left()+index*step-30, 840, 200, 50), day[:7] if snapshot["bucket"] == "month" else day)
    painter.setPen(QColor("#ccc9de")); painter.drawText(QRectF(100, 250, 1720, 45), f"Peak: {maximum/3600:.2f} hours")
    for index, (key, color) in enumerate(SourceChart.COLORS.items()):
        painter.fillRect(QRectF(100+index*580, 935, 22, 22), QColor(color))
        painter.drawText(QRectF(140+index*580, 922, 530, 50), key.replace("_", " ").title())
    painter.drawText(QRectF(100, 1000, 1720, 50), "Undated progress is excluded from this chart. Reading time is measured, never estimated.")
    painter.end()
    return image


class InsightsDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner; self.generation = 0; self.snapshot = None
        self.account_generation = owner.controller._account_generation
        self.setWindowTitle("Activity Explorer & Wrapped"); self.setObjectName("themeEditor"); self.resize(900, 720)
        body = QVBoxLayout(self)
        row = QGridLayout()
        self.mode = QComboBox(); self.mode.addItems(["Combined", "Anime", "Reading"])
        self.period = QComboBox(); self.period.addItems(["This month", "Last 30 days", "Last 90 days", "This year", "Last year", "All time", "Custom"])
        self.start = QDateEdit(); self.end = QDateEdit()
        for widget in (self.start, self.end):
            widget.setCalendarPopup(True); widget.setDisplayFormat("yyyy-MM-dd")
        row.addWidget(self.mode, 0, 0); row.addWidget(self.period, 0, 1)
        row.addWidget(self.start, 1, 0); row.addWidget(self.end, 1, 1)
        row.addWidget(action("Apply range", self.load), 1, 2); body.addLayout(row)
        self.summary = text("", "cardHeading"); body.addWidget(self.summary)
        self.sources = text(); body.addWidget(self.sources)
        self.chart = SourceChart(); self.chart.selected.connect(self.show_sources); body.addWidget(self.chart)
        body.addWidget(text("Purple: measured anime · Gold: estimated anime · Green: measured reading"))
        self.days = QListWidget(); self.days.setAccessibleName("Daily activity breakdown")
        self.days.itemClicked.connect(self.day_details)
        self.days.itemActivated.connect(self.day_details)
        self.tabs = QTabWidget(); self.tabs.addTab(self.days, "Days")
        titles_page = QWidget(); title_layout = QVBoxLayout(titles_page); title_layout.setContentsMargins(0, 0, 0, 0)
        self.title_search = QLineEdit(); self.title_search.setPlaceholderText("Filter recorded titles…")
        self.title_search.textChanged.connect(self.render_titles); title_layout.addWidget(self.title_search)
        self.titles = QListWidget(); self.titles.setWordWrap(True); title_layout.addWidget(self.titles)
        self.titles.itemActivated.connect(self.open_title)
        self.more_titles = action("More titles", self.load_more_titles, "ghost"); title_layout.addWidget(self.more_titles)
        self.title_limit = 40; self.tabs.addTab(titles_page, "Titles")
        self.genres = QListWidget(); self.tabs.addTab(self.genres, "Genres")
        self.genres.setAccessibleName("Measured time apportioned across known genres")
        body.addWidget(self.tabs, 1)
        self.detail = text(); body.addWidget(self.detail)
        self.wrapped = text("", "cinemaHeading"); body.addWidget(self.wrapped)
        self.explanation = text(); body.addWidget(self.explanation)
        self.notice = text(); body.addWidget(self.notice)
        row = QGridLayout()
        self.resolution = QComboBox()
        self.resolution.addItem("Image exports · 1920×1080", (1920, 1080))
        self.resolution.addItem("Image exports · 3840×2160", (3840, 2160))
        row.addWidget(self.resolution, 0, 0, 1, 2)
        for index, (label, kind) in enumerate((("Export JSON", "JSON"), ("Export CSV", "CSV"),
                                             ("Wrapped PNG", "PNG"), ("Chart PNG", "Chart PNG"))):
            row.addWidget(action(label, lambda checked=False, k=kind: self.export(k)), 1+index//2, index%2)
        body.addLayout(row)
        body.addWidget(action("Open cinematic Rewind", lambda: self.owner._open_rewind(self.snapshot)))
        self.task = LatestTask(self); self.task.completed.connect(self.receive)
        self.export_task = LatestTask(self); self.export_task.completed.connect(self.exported)
        self.period.currentIndexChanged.connect(self.range_changed)
        self.mode.currentIndexChanged.connect(self.load)
        self.account_timer = QTimer(self); self.account_timer.setInterval(500)
        self.account_timer.timeout.connect(self.check_account); self.account_timer.start()
        self.range_changed()

    def check_account(self):
        if self.owner.controller._account_generation != self.account_generation:
            self.generation += 1; self.snapshot = None; self.task.cancel_pending(); self.reject()

    def range_changed(self):
        today = date.today(); period = self.period.currentText()
        if period == "Custom":
            return
        end = today
        start = {"This month": today.replace(day=1), "Last 30 days": today-timedelta(days=29),
                 "Last 90 days": today-timedelta(days=89), "This year": date(today.year, 1, 1),
                 "Last year": date(today.year-1, 1, 1), "All time": date(1970, 1, 1)}[period]
        if period == "Last year":
            end = date(today.year-1, 12, 31)
        self.start.setDate(QDate(start.year, start.month, start.day))
        self.end.setDate(QDate(end.year, end.month, end.day)); self.load()

    def load(self):
        if self.owner.controller._account_generation != self.account_generation:
            self.reject(); return
        start, end = self.start.date().toPython(), self.end.date().toPython()
        if start > end:
            self.notice.setText("Start date must be before the end date."); return
        self.generation += 1
        mode, all_time = self.mode.currentText(), self.period.currentText() == "All time"
        watchlog = self.owner.controller.watchlog
        path, account = self.owner.controller.reading_tracker.path, self.owner.controller.active_anilist_account
        self.notice.setText("Calculating from local records…")
        def work():
            library = ReadingLibrary(path, account)
            reading = reading_summary(library.store, start, end)
            return build_insights(watchlog.analytics(), reading, library.all_entries(), start, end, mode, all_time)
        self.task.submit(self.generation, work)

    def receive(self, generation, result):
        if generation != self.generation or self.owner.controller._account_generation != self.account_generation:
            return
        if result.get("error"):
            self.notice.setText(result["error"]); return
        self.snapshot = result; total = result["totals"]
        self.chart.values = result["chart"]; self.chart.bucket = result["bucket"]; self.chart.update()
        self.summary.setText(f"{format_hours(total['anime_measured']+total['reading_measured'])} measured · "
                             f"{result['active_days']} active days · {result['best_streak']} day best streak")
        self.sources.setText(f"Anime estimates: {format_hours(total['anime_estimated'])} · Undated: {format_hours(total['undated'])}\n"
                             f"{result['unique_dated_episodes']} unique dated episodes · {result['confirmed_chapters']} confirmed chapters · "
                             f"{result['confirmed_rereads']} explicit rereads")
        self.days.clear()
        for day, values in result["days"].items():
            item = QListWidgetItem(f"{day} · {format_hours(sum(values.values()))} total activity")
            item.setData(Qt.UserRole, (day, values)); self.days.addItem(item)
        self.wrapped.setText(result["personality"]); self.explanation.setText(result["explanation"])
        self.notice.setText("\n".join(result["notes"]))
        self.detail.setText("Select a day for its source breakdown.")
        self.title_limit = 40; self.render_titles(); self.genres.clear()
        for genre, seconds in result["genres"].items():
            self.genres.addItem(f"{genre} · {format_hours(seconds)} apportioned measured time")

    def render_titles(self):
        self.titles.clear()
        if not self.snapshot:
            return
        query = self.title_search.text().casefold()
        rows = [r for r in self.snapshot["titles"] if query in r["title"].casefold()]
        for row in rows[:self.title_limit]:
            item = QListWidgetItem(f"{row['title']} · {row['media_type']}\n"
                                   f"{format_hours(row['measured'])} measured · {format_hours(row['estimated'])} estimated · "
                                   f"{format_hours(row['undated'])} undated")
            item.setData(Qt.UserRole, row); self.titles.addItem(item)
        self.more_titles.setVisible(len(rows) > self.title_limit)

    def load_more_titles(self):
        self.title_limit += 40; self.render_titles()

    def open_title(self, item):
        if self.owner.controller._account_generation != self.account_generation:
            self.reject(); return
        row = item.data(Qt.UserRole)
        if row.get("anilist_id"):
            self.accept(); self.owner._open_anime(row)

    def day_details(self, item):
        day, values = item.data(Qt.UserRole)
        self.show_sources(day, values)

    def show_sources(self, day, values):
        self.detail.setText(f"{day} · Anime measured {format_hours(values['anime_measured'])} · "
                            f"Anime estimated {format_hours(values['anime_estimated'])} · Reading measured {format_hours(values['reading_measured'])}")

    def export(self, kind):
        if not self.snapshot or self.export_task.running:
            return
        if self.owner.controller._account_generation != self.account_generation:
            self.reject(); return
        extension = "png" if kind in {"PNG", "Chart PNG"} else kind.lower()
        filename, _ = QFileDialog.getSaveFileName(self, f"Export {kind}", f"anipresence-insights.{extension}", f"{kind} (*.{extension})")
        if not filename:
            return
        snapshot = self.snapshot; width, height = self.resolution.currentData()
        def work():
            if kind in {"PNG", "Chart PNG"}:
                renderer = wrapped_image if kind == "PNG" else activity_image
                if not renderer(snapshot, width, height).save(filename, "PNG"):
                    raise ValueError("Could not save image")
            else:
                export_insights(snapshot, filename, kind)
            return {"message": f"{kind} exported" + (f" at {width}×{height}." if extension == "png" else ".")}
        self.export_task.submit(self.generation, work)

    def exported(self, generation, result):
        if self.owner.controller._account_generation == self.account_generation:
            self.notice.setText(result.get("error") or result.get("message", ""))
