from datetime import date, datetime, timedelta
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QPushButton, QWidget

from src.config import ConfigManager
from src.core.airing import AiringReminders, MAX_AGE
from src.core.notifications import NotificationCenter, live_countdown, preferences, upcoming
from src.core.privacy import DEFAULTS, Privacy
from src.core.private_store import PrivateStore
from src.core.watchlog import WatchLog
from src.core.weekly_report import monday, weekly_report
from src.ui.bridge import UiBridge
from src.ui.notification_service import NotificationService, schedule_snapshot
from src.ui.notifications import NotificationDialog


def test_measured_week_crosses_year_and_merges_ids_without_imports():
    start = date(2025, 12, 29)
    today = date(2026, 1, 5)
    days = {"2025-12-22": 900, "2025-12-29": 120, "2025-12-31": float("nan"),
            "2026-01-01": 240, "2026-01-02": -20, "2026-01-04": 90, "2026-01-05": 1000}
    titles = {"First": {"media_id": 1, "days": {"2025-12-29": 120}, "imported_seconds": 90000},
              "Alias": {"media_id": 1, "days": {"2026-01-01": 240}},
              "Hidden": {"media_id": 2, "days": {"2026-01-04": 90}},
              "Import": {"seconds": 900, "episode": 12, "estimated_days": {"2026-01-04": 900}}}
    report = weekly_report(days, start, titles, today=today, library=[
        {"anilist_id": 1, "title": "First"}, {"anilist_id": 2, "title": "Hidden", "is_adult": True}])
    assert report["end"] == date(2026, 1, 4)
    assert report["seconds"] == 450 and report["previous_seconds"] == 900
    assert report["active_days"] == 3 and report["peak"] == date(2026, 1, 1)
    assert report["top"] == [("First", 360)]
    partial = weekly_report(days, start, today=start)
    assert partial["seconds"] == 120 and partial["days"][-1][1] is None
    with pytest.raises(ValueError):
        weekly_report(days, start + timedelta(days=1), today=today)


def test_reports_are_account_scoped_links_for_completed_weeks(tmp_path):
    now = datetime(2026, 1, 5, 11).timestamp()
    path = tmp_path / "private.db"
    center = NotificationCenter(PrivateStore(path, "Alice"))
    center.weekly({"2026-01-05": 7200}, now)
    assert not center.records(now=now)
    days = {"2026-01-04": 1777}
    center.weekly(days, now)
    NotificationCenter(PrivateStore(path, "Alice")).weekly(days, now + 60)
    rows = center.records(category="weekly", now=now + 60)
    assert len(rows) == 1 and rows[0]["body"]["week_start"] == "2025-12-29"
    assert rows[0]["body"]["action"] == "weekly" and "1777" not in str(rows[0]["body"])
    other = NotificationCenter(PrivateStore(path, "Bob"))
    assert not other.records(now=now)
    other.store.put("workspace", "notifications", preferences({"disabled": ["weekly"]}))
    other.weekly(days, now)
    assert not other.records(now=now)
    assert "weekly" in preferences({"disabled": ["recaps"]})["disabled"]


def test_schedule_uses_real_series_premieres_and_deduplicates(tmp_path):
    now = 1800000000
    premiere = {"title": "Returning series", "next_airing_episode": 1, "anilist_id": 5,
                "next_airing_at": now + 8*86400, "format": "TV", "episodes": 12}
    watching = dict(premiere, anilist_id=6, next_airing_episode=7, next_airing_at=now+120)
    planning = [premiere, premiere, dict(premiere, anilist_id=7, is_adult=True),
                dict(premiere, anilist_id=8, format="MOVIE"), dict(premiere, anilist_id=9, progress=2),
                dict(premiere, anilist_id=10, next_airing_episode=2), dict(premiere, next_airing_at=None)]
    rows = upcoming([watching], planning, now=now)
    assert [row["anilist_id"] for row in rows] == [6, 5]
    assert rows[1]["premiere"] and rows[1]["planned"] and not rows[0]["premiere"]
    center = NotificationCenter(PrivateStore(tmp_path / "p.db", "Alice"))
    center.scheduled([watching], now-MAX_AGE-1, now=now, planning=planning)
    assert not center.records(now=now)
    center.store.put("workspace", "notifications", preferences({"season_days": 7, "quiet": False, "desktop": True}))
    center.scheduled([watching], now, now=now, planning=planning)
    assert not center.records(category="seasons", now=now)
    assert len(center.desktop_due(now)) == 1
    assert not center.desktop_due(now+121)
    for i in range(3):
        center.scheduled([], now+86400, now=now+86400+i, planning=planning)
    assert [r["body"]["media"] for r in center.records(category="seasons", now=now+86403)] == ["anilist:ANIME:5"]
    center.store.put("workspace", "notifications", preferences({"disabled": ["seasons"]}))
    center.scheduled([], now, now=now, planning=[dict(premiere, anilist_id=50)])
    assert len(center.records(category="seasons", now=now+86403)) == 1
    with pytest.raises(ValueError):
        preferences({"season_days": True})
    assert live_countdown(now+86461, now) == "In 1d 00:01:01"
    assert live_countdown(now+0.01, now) == "In 00:00:01"
    assert live_countdown(now, now) == "Broadcast time reached"


def test_privacy_epoch_hides_inbox_and_blocks_report_generation(tmp_path):
    cfg = ConfigManager(tmp_path / "config.json")
    policy = Privacy(cfg, tmp_path / "private.db", "Alice")
    old = NotificationCenter(PrivateStore(policy.path, "Alice"))
    old.add("account", "1", "Private")
    policy.configure(True)
    assert not old.records() and not old.unread_count()
    old.mark_all_read()
    policy.configure(True, dict(DEFAULTS, notifications=False))
    center = NotificationCenter(PrivateStore(policy.path, "Alice"))
    center.weekly({"2026-01-04": 600}, datetime(2026, 1, 5).timestamp())
    assert center.unread_count() == 1 and not center.records(category="weekly")
    policy.configure(False)
    assert not old.records()


def wait(task):
    for _ in range(5):
        if not task.running:
            return
        loop = QEventLoop()
        task.completed.connect(loop.quit)
        QTimer.singleShot(3000, loop.quit)
        loop.exec()
        task.completed.disconnect(loop.quit)
    assert not task.running


@pytest.fixture
def owner(tmp_path):
    window = QWidget()
    window.resize(800, 760)
    window.cfg = ConfigManager(tmp_path / "cfg.json")
    path = tmp_path / "private.db"
    policy = Privacy(window.cfg, path, "Alice")
    log = WatchLog(tmp_path / "watchlog.json", "Alice")
    window.controller = SimpleNamespace(active_anilist_account="Alice", _account_generation=1, private_path=path,
                                        privacy=policy, watchlog=log)
    window.bridge = UiBridge()
    window.notifications_button = QPushButton(window)
    window._airing_reminders = AiringReminders(window.cfg)
    window._airing_reminders.switch("Alice")
    window._quitting = False
    window._tray = None
    window._airing_error = ""
    window._library_account_generation = 1
    window._render_airing = lambda: None
    window._notifications = NotificationService(window)
    yield window
    window._quitting = True
    window.close()
    window.deleteLater()


def test_live_inbox_measured_report_and_account_switch(owner, qt_application):
    now = time.time()
    start = monday(date.today()) - timedelta(days=7)
    log = owner.controller.watchlog
    log._days = {start.isoformat(): 120}
    log._titles = {"My show": {"days": log._days, "seconds": 99999, "url": "https://example.com/private"}}
    sections = {"Watching": [{"anilist_id": 7, "title": "Show", "next_airing_episode": 3, "next_airing_at": now+30}],
                "Planning": [{"anilist_id": 8, "title": "Season 2", "format": "TV", "next_airing_episode": 1,
                              "next_airing_at": now+7200}]}
    owner._airing_reminders.ingest("Alice", sections, now)
    owner._last_library_payload = {"username": "Alice", "sections": sections, "fetched_at": now}
    owner._notifications.refresh()
    wait(owner._notifications.task)
    dialog = NotificationDialog(owner)
    dialog.resize(560, 640); dialog.show()
    wait(dialog.task)
    assert dialog.width() <= 560
    dialog.tabs.button(1).click()
    assert dialog.broadcasts.count() == 2 and dialog.clock.isActive()
    assert not dialog.grab().isNull()
    dialog.tabs.button(0).click()
    assert not dialog.clock.isActive()
    dialog.category.setCurrentIndex(dialog.category.findData("weekly"))
    wait(dialog.task)
    assert dialog.results.count() == 1
    dialog.results.setCurrentRow(0); dialog.activate()
    wait(dialog.report.task); wait(dialog.writer); wait(owner._notifications.task)
    assert dialog.on_page(dialog.report) and dialog.report.start == start
    assert "2m 00s" in dialog.report.summary.text() and "My show" in dialog.report.top.text()
    assert "https://" not in dialog.report.top.text()
    assert not dialog.grab().isNull()
    log.clear()
    dialog.tabs.button(2).click(); wait(dialog.report.task)
    assert not dialog.report.top.text() and "No measured" in dialog.report.summary.text()
    owner.controller._account_generation += 1
    owner.controller.active_anilist_account = "Bob"
    owner.bridge.recent.emit([])
    assert not dialog.isVisible() and not dialog.broadcasts.count()
    assert schedule_snapshot(owner) == ((), (), 0)
    dialog.deleteLater()


def test_preferences_sync_lead_and_suppress_desktop_details(owner):
    dialog = NotificationDialog(owner)
    wait(dialog.task)
    def configure():
        settings = dialog.pref_dialog
        for check in settings.findChildren(QCheckBox):
            if check.text().startswith(("Desktop notifications", "Hide details")):
                check.setChecked(True)
            if check.text().startswith(("Quiet hours", "Weekly reports")):
                check.setChecked(False)
        for combo in settings.findChildren(QComboBox):
            combo.setCurrentIndex(combo.count()-1)
        settings.accept()
    QTimer.singleShot(0, configure)
    dialog.settings()
    wait(dialog.writer); wait(owner._notifications.task); wait(dialog.task)
    assert owner._airing_reminders.preferences() == {"enabled": True, "lead_minutes": 60}
    assert dialog.values["season_days"] == 30 and "weekly" in dialog.values["disabled"]
    assert dialog.values["desktop"] and dialog.values["hide_previews"]
    owner._tray = SimpleNamespace(isVisible=lambda: True)
    sent = []
    owner._notify = lambda title, message: sent.append(message)
    owner._notifications.add("account", "one", "Sensitive title")
    wait(owner._notifications.task)
    assert len(sent) == 1 and "Sensitive" not in sent[0]
    dialog.show()
    owner.controller.privacy.configure(True)
    owner.bridge.privacy_changed.emit()
    assert not dialog.isVisible() and owner.notifications_button.text() == "Inbox"
    dialog.deleteLater()
