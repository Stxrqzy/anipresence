"""Responsive cross-media activity explorer and resolution-independent Wrapped."""
from datetime import date, timedelta
from PySide6.QtCore import Qt, QDate, QRectF, Signal, QTimer
from PySide6.QtGui import QImage, QPainter, QColor, QFont, QLinearGradient, QPixmap
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QComboBox,
                               QDateEdit, QListWidget, QListWidgetItem, QFileDialog, QLabel, QFrame, QToolTip,
                               QTabWidget, QWidget, QLineEdit, QScrollArea, QPushButton)
from .dialogs import ReferenceDialog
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
        self.setFocusPolicy(Qt.StrongFocus); self.selected_index = 0
        self.setAccessibleName("Source-separated activity chart. Arrow keys select a bar; Enter shows its sources.")

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self); painter.setRenderHint(QPainter.Antialiasing)
        area = QRectF(48, 30, max(1, self.width()-70), max(1, self.height()-65))
        maximum = max((sum(v.values()) for v in self.values.values()), default=1) or 1
        grid = self.palette().windowText().color(); grid.setAlpha(30); painter.setPen(grid)
        for step in range(5):
            y = area.bottom()-area.height()*step/4
            painter.drawLine(int(area.left()), int(y), int(area.right()), int(y))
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
                label = day[:7] if self.bucket == "month" else day[5:] if self.bucket == "day" else day[:12]
                x = min(area.right()-75, max(area.left()-15, area.left()+index*step-15))
                painter.drawText(QRectF(x, area.bottom()+6, 85, 24), label)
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

    def mouseReleaseEvent(self, event):
        point = self.point(event)
        if point and event.button() == Qt.LeftButton:
            self.selected.emit(*point)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if self.values and event.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter):
            self.selected_index = max(0, min(len(self.values)-1, self.selected_index+(1 if event.key() == Qt.Key_Right else -1 if event.key() == Qt.Key_Left else 0)))
            self.selected.emit(*list(self.values.items())[self.selected_index])
            event.accept(); return
        super().keyPressEvent(event)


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


class InsightsDialog(ReferenceDialog):
    def __init__(self, owner):
        super().__init__(owner, "Activity Explorer", "Your watching and reading, in perspective")
        self.owner = owner; self.generation = 0; self.snapshot = None
        self.account_generation = owner.controller._account_generation
        self.resize(1120, 800)
        self.setMinimumSize(380, 420)
        icon = QPixmap(48, 48); icon.fill(Qt.transparent)
        painter = QPainter(icon); painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen); painter.setBrush(QColor("#251d42")); painter.drawRoundedRect(0, 0, 48, 48, 13, 13)
        painter.setBrush(QColor("#b6a0ff"))
        for x, height in ((12, 13), (21, 24), (30, 18)):
            painter.drawRoundedRect(x, 35-height, 6, height, 2, 2)
        painter.end()
        self.outer.itemAt(0).layout().itemAt(0).widget().setPixmap(icon)
        self.compact_nav = QComboBox(); self.compact_nav.addItems(["Overview", "Activity", "Titles", "Genres", "Rewind"])
        self.compact_nav.currentTextChanged.connect(self.navigate)
        self.body.addWidget(self.compact_nav); self.compact_nav.hide()
        self.shell = QHBoxLayout(); self.shell.setSpacing(24); self.body.addLayout(self.shell, 1)
        self.rail = QWidget(); rail = QVBoxLayout(self.rail); rail.setContentsMargins(0, 0, 0, 0)
        self.nav = {}
        for label in ("Overview", "Activity", "Titles", "Genres", "Rewind"):
            button = action(label, lambda checked=False, name=label: self.navigate(name))
            button.setCheckable(True); button.setMinimumHeight(44); rail.addWidget(button); self.nav[label] = button
        rail.addStretch(); self.rail.setFixedWidth(142); self.shell.addWidget(self.rail)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.shell.addWidget(scroll, 1)
        content = QWidget(); content.setObjectName("surfaceContent"); scroll.setWidget(content)
        body = QVBoxLayout(content); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(18)
        self.filters = row = QGridLayout()
        self.mode = QComboBox(); self.mode.addItems(["Combined", "Anime", "Reading"])
        self.period = QComboBox(); self.period.addItems(["This month", "Last 30 days", "Last 90 days", "This year", "Last year", "All time", "Custom"])
        self.start = QDateEdit(); self.end = QDateEdit()
        for widget in (self.start, self.end):
            widget.setCalendarPopup(True); widget.setDisplayFormat("yyyy-MM-dd")
            widget.setMinimumDate(QDate(1970, 1, 1)); widget.setMaximumDate(QDate.currentDate())
        row.addWidget(self.mode, 0, 0); row.addWidget(self.period, 0, 1)
        row.addWidget(self.start, 1, 0); row.addWidget(self.end, 1, 1)
        self.apply = action("Apply", self.load); row.addWidget(self.apply, 1, 2); body.addLayout(row)
        self.metric_grid = QGridLayout(); self.metrics = []
        for index, caption in enumerate(("Measured time", "Recorded titles", "Active days", "Best streak")):
            card = QFrame(); card.setObjectName("activityMetric"); box = QVBoxLayout(card)
            value = text("—", "activityValue"); box.addWidget(value); box.addWidget(text(caption, "dialogSubtitle"))
            self.metric_grid.addWidget(card, 0, index); self.metrics.append((card, value))
        body.addLayout(self.metric_grid)
        self.summary = text("", "cardHeading"); self.summary.hide()
        self.chart_card = QFrame(); self.chart_card.setObjectName("activityPanel")
        chart_body = QVBoxLayout(self.chart_card)
        chart_top = QHBoxLayout(); chart_top.addWidget(text("Activity over time", "cardHeading"), 1)
        self.chart_modes = {}
        for label in ("Days", "Titles", "Genres"):
            button = action(label, lambda checked=False, name=label: self.chart_mode(name))
            button.setCheckable(True); chart_top.addWidget(button); self.chart_modes[label] = button
        chart_body.addLayout(chart_top)
        self.chart = SourceChart(); self.chart.selected.connect(self.show_sources); chart_body.addWidget(self.chart)
        legend = QHBoxLayout()
        for caption, color in (("Measured anime", "#b6a0ff"), ("AniList estimates", "#ffcc77"), ("Measured reading", "#65d9c4")):
            dot = QFrame(); dot.setFixedSize(8, 8); dot.setStyleSheet(f"background:{color};border:0;border-radius:4px;")
            legend.addWidget(dot)
            label = text(caption, "dialogSubtitle")
            legend.addWidget(label)
        chart_body.addLayout(legend)
        self.sources = text(); chart_body.addWidget(self.sources)
        body.addWidget(self.chart_card)
        self.days = QListWidget(); self.days.setAccessibleName("Daily activity breakdown")
        self.days.itemClicked.connect(self.day_details)
        self.days.itemActivated.connect(self.day_details)
        days_page = QWidget(); day_layout = QVBoxLayout(days_page); day_layout.setContentsMargins(0, 0, 0, 0)
        day_layout.addWidget(self.days)
        self.more_days = action("More days", self.load_more_days); day_layout.addWidget(self.more_days)
        self.day_limit = 60
        self.tabs = QTabWidget(); self.tabs.addTab(days_page, "Days"); self.tabs.setMinimumHeight(230)
        titles_page = QWidget(); title_layout = QVBoxLayout(titles_page); title_layout.setContentsMargins(0, 0, 0, 0)
        self.title_search = QLineEdit(); self.title_search.setPlaceholderText("Filter recorded titles…")
        self.search_timer = QTimer(self); self.search_timer.setSingleShot(True); self.search_timer.setInterval(120)
        self.search_timer.timeout.connect(self.filter_titles)
        self.title_search.textChanged.connect(lambda: self.search_timer.start()); title_layout.addWidget(self.title_search)
        self.titles = QListWidget(); self.titles.setWordWrap(True); title_layout.addWidget(self.titles)
        self.titles.itemActivated.connect(self.open_title)
        self.more_titles = action("More titles", self.load_more_titles, "ghost"); title_layout.addWidget(self.more_titles)
        self.title_limit = 40; self.tabs.addTab(titles_page, "Titles")
        self.genres = QListWidget(); self.tabs.addTab(self.genres, "Genres")
        self.genres.setAccessibleName("Measured time apportioned across known genres")
        body.addWidget(self.tabs, 1)
        self.detail = text(); body.addWidget(self.detail)
        self.rewind_panel = QFrame(); self.rewind_panel.setObjectName("activityPanel")
        rewind = QVBoxLayout(self.rewind_panel)
        self.wrapped = text("", "cinemaHeading"); rewind.addWidget(self.wrapped)
        self.explanation = text(); rewind.addWidget(self.explanation)
        rewind.addWidget(action("Open cinematic Rewind", lambda: self.owner._open_rewind(self.snapshot)))
        body.addWidget(self.rewind_panel)
        self.footer = QGridLayout()
        self.about_panel = QFrame(); self.about_panel.setObjectName("activityPanel")
        about = QVBoxLayout(self.about_panel); about.addWidget(text("About this data", "cardHeading"))
        self.notice = text(); about.addWidget(self.notice); about.addStretch()
        self.footer.addWidget(self.about_panel, 0, 0)
        self.export_panel = QFrame(); self.export_panel.setObjectName("activityPanel")
        exports = QVBoxLayout(self.export_panel); exports.addWidget(text("Export your activity", "cardHeading"))
        row = QGridLayout()
        self.resolution = QComboBox()
        self.resolution.addItem("Image exports · 1920×1080", (1920, 1080))
        self.resolution.addItem("Image exports · 3840×2160", (3840, 2160))
        row.addWidget(self.resolution, 0, 0, 1, 2)
        for index, (label, kind) in enumerate((("Export JSON", "JSON"), ("Export CSV", "CSV"),
                                             ("Wrapped PNG", "PNG"), ("Chart PNG", "Chart PNG"))):
            row.addWidget(action(label, lambda checked=False, k=kind: self.export(k)), 1+index//2, index%2)
        exports.addLayout(row); exports.addStretch()
        self.footer.addWidget(self.export_panel, 0, 1); body.addLayout(self.footer)
        body.addStretch()
        self.task = LatestTask(self); self.task.completed.connect(self.receive)
        self.export_task = LatestTask(self); self.export_task.completed.connect(self.exported)
        self.period.currentIndexChanged.connect(self.range_changed)
        self.mode.currentIndexChanged.connect(self.load)
        self.account_timer = QTimer(self); self.account_timer.setInterval(500)
        self.account_timer.timeout.connect(self.check_account); self.account_timer.start()
        self.navigate("Overview"); self.chart_mode("Days")
        self.range_changed()

    def refresh_style(self):
        super().refresh_style()
        from .sidebar import colors
        c = colors(self.owner)
        self.setStyleSheet(self.styleSheet()+f"""
            QFrame#activityPanel, QFrame#activityMetric {{background:{c['surface'].name()};
                border:1px solid {c['edge'].name()};border-radius:16px;}}
            QLabel#activityValue {{font-size:27px;font-weight:700;color:{c['text'].name()};}}
            QTabWidget::pane {{border:0;background:transparent;}}
            QScrollArea, QWidget#surfaceContent {{background:transparent;border:0;}}
            QListWidget::item {{padding:10px;}}
            QDateEdit {{background:{c['surface'].name()};color:{c['text'].name()};
                border:1px solid {c['edge'].name()};border-radius:10px;padding:8px;min-height:22px;}}
        """)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "metrics"): return
        narrow = self.width() < 780
        wide = self.width() >= 980
        for widget in (self.mode, self.period, self.start, self.end, self.apply):
            self.filters.removeWidget(widget)
        if wide:
            for column, widget in enumerate((self.mode, self.period, self.start, self.end, self.apply)):
                self.filters.addWidget(widget, 0, column)
        else:
            self.filters.addWidget(self.mode, 0, 0); self.filters.addWidget(self.period, 0, 1)
            self.filters.addWidget(self.start, 1, 0); self.filters.addWidget(self.end, 1, 1)
            self.filters.addWidget(self.apply, 2, 0, 1, 2)
        self.rail.setFixedWidth(90 if narrow else 142)
        for index, (card, _) in enumerate(self.metrics):
            self.metric_grid.addWidget(card, index//2 if narrow else 0, index%2 if narrow else index)
        self.footer.addWidget(self.export_panel, 1 if narrow else 0, 0 if narrow else 1)
        if self.width() < 560:
            self.rail.hide()
        else:
            self.rail.show()
        self.compact_nav.setVisible(self.width() < 560)

    def navigate(self, name):
        if not hasattr(self, "nav"): return
        self.compact_nav.blockSignals(True); self.compact_nav.setCurrentText(name); self.compact_nav.blockSignals(False)
        for label, button in self.nav.items(): button.setChecked(label == name)
        self.tabs.setVisible(name in {"Activity", "Titles", "Genres"})
        self.rewind_panel.setVisible(name == "Rewind")
        self.chart_card.setVisible(name != "Rewind")
        if name in {"Activity", "Titles", "Genres"}:
            self.tabs.setCurrentIndex({"Activity": 0, "Titles": 1, "Genres": 2}[name])
        if name == "Rewind":
            self.detail.setText("A local summary of your selected account and date range.")

    def chart_mode(self, name):
        for label, button in self.chart_modes.items(): button.setChecked(label == name)
        if not self.snapshot: return
        self.chart.values = self.snapshot["chart"] if name == "Days" else self.snapshot.get("chart_"+name.lower(), {})
        self.chart.bucket = self.snapshot["bucket"] if name == "Days" else name.lower()
        self.chart.update()

    def filter_titles(self):
        self.title_limit = 40; self.render_titles()

    def render_days(self):
        self.days.clear()
        rows = list(reversed(list(self.snapshot["days"].items()))) if self.snapshot else []
        for day, values in rows[:self.day_limit]:
            item = QListWidgetItem(f"{day} · {format_hours(sum(values.values()))} total activity")
            item.setData(Qt.UserRole, (day, values)); self.days.addItem(item)
        self.more_days.setVisible(len(rows) > self.day_limit)

    def load_more_days(self):
        self.day_limit += 60; self.render_days()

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
        self.chart_mode(next((name for name,b in self.chart_modes.items() if b.isChecked()), "Days"))
        for (_, label), value in zip(self.metrics, (
                format_hours(total["anime_measured"]+total["reading_measured"]),
                f"{len(result['titles']):,}", f"{result['active_days']:,}", f"{result['best_streak']:,} days")):
            label.setText(value)
        self.summary.setText(f"{format_hours(total['anime_measured']+total['reading_measured'])} measured · "
                             f"{result['active_days']} active days · {result['best_streak']} day best streak")
        self.sources.setText(f"Anime estimates: {format_hours(total['anime_estimated'])} · Undated: {format_hours(total['undated'])}\n"
                             f"{result['unique_dated_episodes']} unique dated episodes · {result['confirmed_chapters']} confirmed chapters · "
                             f"{result['confirmed_rereads']} explicit rereads")
        self.day_limit = 60; self.render_days()
        self.wrapped.setText(result["personality"]); self.explanation.setText(result["explanation"])
        self.notice.setText("\n".join(result["notes"]))
        self.detail.setText("Select a bar or a recorded day for its source breakdown.")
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
