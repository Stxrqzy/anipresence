"""Reminder timing, delivery acknowledgement, account ownership and stale schedules."""
from src.config import ConfigManager
from src.core.airing import AiringReminders, scheduled_entries, countdown, GRACE, MAX_AGE


def entry(identity=1, at=10_000, episode=3, progress=2):
    return {"anilist_id": identity, "title": f"Show {identity}", "next_airing_at": at,
            "next_airing_episode": episode, "progress": progress}


def service(tmp_path):
    cfg = ConfigManager(tmp_path / "config.json")
    reminders = AiringReminders(cfg)
    reminders.switch("Alice")
    reminders.ingest("Alice", {"Watching": [entry()]}, updated_at=9_000, now=9_000)
    return reminders


def test_only_valid_unwatched_watching_entries_are_scheduled():
    rows = scheduled_entries({"Watching": [entry(), entry(), entry(2, progress=3),
        entry(3, at=None), entry(4, at="broken"), dict(entry(5), anilist_id=None),
        dict(entry(6), media_id=6, anilist_id=None)],
        "Planning": [entry(7)], "Completed": [entry(8)]})
    assert [e["anilist_id"] for e in rows] == [1, 6]


def test_opt_in_lead_time_and_delivery_acknowledgement(tmp_path):
    r = service(tmp_path)
    assert not r.due(9_500)
    r.configure(True, 15)
    assert not r.due(9_099)
    assert r.due(9_100) == [entry()]
    assert r.due(9_100)  # querying without a tray must not consume it
    r.acknowledge(r.due(9_100), 9_100)
    assert not r.due(9_200)
    restarted = AiringReminders(ConfigManager(r.cfg.path))
    restarted.switch("ALICE")
    restarted.ingest("Alice", {"Watching": [entry()]}, updated_at=9_200)
    assert restarted.preferences()["enabled"]
    assert not restarted.due(9_200)


def test_accounts_have_separate_settings_and_sent_episodes(tmp_path):
    r = service(tmp_path); r.configure(True, 15)
    r.acknowledge(r.due(9_500), 9_500)
    r.switch("Bob")
    assert not r.entries and not r.updated_at
    assert not r.preferences()["enabled"]
    r.ingest("Alice", {"Watching": [entry()]}, updated_at=9_500)
    assert not r.entries
    r.configure(True, 0)
    r.ingest("Bob", {"Watching": [entry()]}, updated_at=9_500)
    assert not r.due(9_999)
    assert r.due(10_000)
    r.switch("")
    r.configure(True, 15)
    assert "" not in r.cfg.data.airing_preferences
    assert not r.due(10_000)


def test_late_and_stale_schedules_do_not_spam(tmp_path):
    r = service(tmp_path); r.configure(True, 0)
    assert r.due(10_000 + GRACE)
    assert not r.due(10_000 + GRACE + 1)
    r.updated_at = 10_000 - MAX_AGE - 1
    assert not r.due(10_000)
    r.updated_at = 0
    assert not r.due(10_000)  # disk cache has no freshness guarantee


def test_advance_of_next_episode_keeps_just_aired_reminder(tmp_path):
    r = service(tmp_path); r.configure(True, 0)
    r.ingest("Alice", {"Watching": [entry(at=20_000, episode=4)]},
             updated_at=10_001, now=10_001)
    assert r.due(10_001) == [entry()]
    r.ingest("Alice", {"Watching": [entry(at=20_000, episode=4, progress=3)]},
             updated_at=10_002, now=10_002)
    assert not r.due(10_002)
    r.ingest("Alice", {"Watching": [], "Completed": [entry()]}, now=10_003)
    assert not r.entries


def test_rescheduled_episode_can_notify_at_new_time(tmp_path):
    r = service(tmp_path); r.configure(True, 0)
    r.acknowledge(r.due(10_000), 10_000)
    r.ingest("Alice", {"Watching": [entry(at=20_000)]}, updated_at=19_999, now=19_999)
    assert r.due(20_000)


def test_countdown_rounds_up_and_marks_airing():
    assert countdown(10_000, 9_999) == "In 1m"
    assert countdown(10_000, 6_340) == "In 1h 1m"
    assert countdown(200_000, 27_200) == "In 2d 0h"
    assert countdown(10_000, 10_000) == "Just aired"
    assert countdown(10_000, 10_601) == "Aired"
