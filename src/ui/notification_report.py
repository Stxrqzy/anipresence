"""On-demand, account-local weekly breakdown for the notification center."""
from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from ..core.weekly_report import duration, monday, weekly_report
from .sidebar import colors, font
from .tasks import LatestTask


def measured_report(log, account, start, hide_adult, library, include_titles):
    if log.account != account:
        raise ValueError("Account changed. Reopen your inbox.")
    revision = log.revision
    days = log.days()
    titles = log.titles() if include_titles else {}
    if hide_adult and titles:
        library = [*library, *(row for entries in log.anilist_sections().values() for row in entries)]
    report = weekly_report(days, start, titles, library=library, hide_adult=hide_adult)
    if revision != log.revision:
        raise ValueError("Playback changed while loading this report. Refresh to see the latest totals.")
    return report


class WeeklyReportPage(QWidget):
    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        self.start = monday(date.today()) - timedelta(days=7)
        self.request = 0
        self.task = LatestTask(self)
        self.task.completed.connect(self.loaded)
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        nav = QHBoxLayout()
        self.previous = QPushButton("‹ Previous")
        self.previous.clicked.connect(lambda: self.load(self.start - timedelta(days=7)))
        self.next = QPushButton("Next ›")
        self.next.clicked.connect(lambda: self.load(self.start + timedelta(days=7)))
        self.period = QLabel()
        self.period.setAlignment(Qt.AlignCenter)
        nav.addWidget(self.previous); nav.addWidget(self.period, 1); nav.addWidget(self.next)
        body.addLayout(nav)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea {background:transparent; border:none;}")
        content = QWidget(); content.setObjectName("weeklyContent")
        content.setStyleSheet("QWidget#weeklyContent {background:transparent;}")
        scroll.setWidget(content)
        body.addWidget(scroll, 1)
        self.content = content
        details = QVBoxLayout(content)
        details.setSpacing(10)
        self.summary = QLabel()
        self.summary.setFont(font(self, 20, True))
        self.summary.setWordWrap(True)
        details.addWidget(self.summary)
        self.comparison = QLabel()
        self.comparison.setWordWrap(True)
        details.addWidget(self.comparison)
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        c = colors(dialog.owner)
        self.bars = []
        for i in range(7):
            label, value = QLabel(), QLabel()
            bar = QProgressBar()
            bar.setRange(0, 1000); bar.setTextVisible(False); bar.setFixedHeight(10)
            bar.setStyleSheet(f"QProgressBar {{background:{c['edge'].name()};border:none;border-radius:5px;}}"
                              f"QProgressBar::chunk {{background:{c['accent'].name()};border-radius:5px;}}")
            grid.addWidget(label, i, 0); grid.addWidget(bar, i, 1); grid.addWidget(value, i, 2, Qt.AlignRight)
            self.bars.append((label, bar, value))
        details.addLayout(grid)
        self.top = QLabel()
        self.top.setWordWrap(True); self.top.setTextFormat(Qt.PlainText)
        details.addWidget(self.top)
        details.addStretch()
        self.footer = QLabel("Measured playback on this device · Local time · No imported estimates")
        self.footer.setWordWrap(True)
        self.footer.setStyleSheet(f"color:{c['muted'].name()};")
        body.addWidget(self.footer)

    def load(self, start=None):
        dialog = self.dialog
        if not dialog.current_account():
            return
        controller = dialog.owner.controller
        self.request += 1
        self.content.hide()
        if controller.privacy.blocked("statistics"):
            dialog.notice.setText("Weekly reports are paused by Incognito.")
            return
        current = monday(date.today())
        self.start = start = min(start or self.start, current)
        self.period.setText(f"{start:%d %b} – {start + timedelta(days=6):%d %b %Y}")
        self.next.setEnabled(start < current)
        self.previous.setEnabled(start > date.min + timedelta(days=6))
        dialog.notice.setText("Loading measured playback…")
        log, account = controller.watchlog, dialog.account
        hide_adult = dialog.owner.cfg.data.hide_adult_content
        payload = getattr(dialog.owner, "_last_library_payload", None) or {}
        library = ()
        if (payload.get("username") == account
                and getattr(dialog.owner, "_library_account_generation", None) == dialog.generation):
            library = tuple(row for entries in (payload.get("sections") or {}).values() for row in entries)
        include_titles = not controller.privacy.blocked("history")
        self.task.submit(self.request, lambda: measured_report(log, account, start, hide_adult, library, include_titles))

    def loaded(self, request, result):
        if request != self.request or not self.dialog.current_account() or not self.dialog.on_page(self):
            return
        if result.get("error"):
            self.dialog.notice.setText(result["error"])
            return
        current = self.start == monday(date.today())
        self.dialog.notice.setText("This week so far" if current else "Weekly watching report · Monday to Sunday")
        seconds = result["seconds"]
        active = result["active_days"]
        self.summary.setText(f"{duration(seconds)} watched · {active} active day{'s' if active != 1 else ''}"
                             if seconds else "No measured playback this week")
        previous = result["previous_seconds"]
        comparison = "Same days last week" if current else "Previous week"
        text = f"{comparison}: {duration(previous)}" if previous else f"{comparison}: no recorded time"
        if result["peak"]:
            text += f"  ·  Most watched on {result['peak']:%A}"
        self.comparison.setText(text)
        peak = max(value or 0 for _, value in result["days"]) or 1
        for (day, value), (label, bar, amount) in zip(result["days"], self.bars):
            label.setText(f"{day:%a %d}")
            amount.setText(duration(value) if value is not None else "—")
            bar.setValue(max(1, round(value / peak * 1000)) if value else 0)
            bar.setAccessibleName(f"{day:%A}: {amount.text()}")
        self.top.setText("Most watched\n" + "\n".join(f"{i}.  {title}  ·  {duration(value)}"
                         for i, (title, value) in enumerate(result["top"], 1)) if result["top"] else "")
        self.content.show()
