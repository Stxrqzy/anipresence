from datetime import datetime
import pytest

from src.config import ConfigManager
from src.core.dashboard import layout_for, save_layout, preset, validate_layout, SECTIONS
from src.core.private_store import PrivateStore, RevisionConflict
from src.core.notifications import NotificationCenter, preferences, quiet_now
from src.core.palette import workspace_entries, remember_command, recent_commands, parse_query
from src.core.workspace import build_workspace
from src.core.organization import Organization


def test_dashboard_legacy_migration_account_persistence(tmp_path):
    cfg = ConfigManager(tmp_path / "config.json")
    cfg.set(dashboard_order=["reading", "hero"], dashboard_hidden=["watching"])
    alice = layout_for(cfg, "Alice")
    assert alice["order"][0] == "hero"
    assert "reading" not in alice["order"]
    assert "watching" in alice["hidden"]
    assert {"recommendations", "trending"} <= set(alice["hidden"])
    bob = layout_for(cfg, "Bob")
    assert bob == preset()
    assert {"recommendations", "trending"}.isdisjoint(bob["hidden"])
    minimal = preset("minimal")
    minimal["sizes"]["queue"] = "small"
    save_layout(cfg, "ALICE", minimal)
    reopened = ConfigManager(cfg.path)
    assert layout_for(reopened, "Alice") == minimal
    assert layout_for(reopened, "Bob") == bob
    assert set(minimal["order"]) == set(SECTIONS)


def test_old_dashboard_discards_retired_slots_and_keeps_other_preferences():
    original = {"order": ["journals", "queue", "bookmarks", "hero"], "hidden": ["bookmarks", "activity"],
                "pinned": ["journals", "hero"], "sizes": {"journals": "large", "queue": "small"},
                "densities": {"bookmarks": "comfortable", "hero": "compact"}}
    layout = validate_layout(original)
    assert layout["order"][:2] == ["queue", "hero"]
    assert not {"journals", "bookmarks"}.intersection(layout["order"])
    assert layout["hidden"] == ["activity"] and layout["pinned"] == ["hero"]
    assert layout["sizes"] == {"queue": "small"} and layout["densities"] == {"hero": "compact"}
    assert original["order"] == ["journals", "queue", "bookmarks", "hero"]


def test_workspace_excludes_legacy_reading_without_mutating_records(tmp_path):
    store = PrivateStore(tmp_path / "p.db", "Alice")
    store.put("reading", "anilist:MANGA:1", {"anilist_id": 1, "title": "Chapter book", "chapter": "12.50",
                                                "volume": "2", "list_status": "CURRENT", "progress": 12})
    old = store.get("reading", "anilist:MANGA:1")
    store.put("queue", "anilist:MANGA:1:12.50", {"media_key": "anilist:MANGA:1", "media_type": "MANGA", "unit": "12.50"})
    assert not build_workspace(store, [], sections={"queue"})["queue"]
    assert store.get("reading", "anilist:MANGA:1") == old
    Organization(store).add({"anilist_id": 1, "title": "Anime"}, "3")
    assert build_workspace(store, [], sections={"queue"})["queue"][0]["unit"] == "3"
    assert not build_workspace(PrivateStore(store.path, "Bob"), [])["entries"]
    assert not build_workspace(PrivateStore(store.path, "Bob"), [])["queue"]


def test_hidden_workspace_modules_do_not_scan_library(tmp_path, monkeypatch):
    store = PrivateStore(tmp_path / "p.db", "Alice")
    def forbidden(*args):
        raise AssertionError("Hidden library modules should not aggregate data")
    monkeypatch.setattr(Organization, "mapping", forbidden)
    assert build_workspace(store, [], sections=set())["entries"] == []
    assert build_workspace(store, [], sections={"statistics"})["entries"] == []
    assert build_workspace(store, [], sections={"journals", "bookmarks"}) == {"entries": []}


def test_restored_private_records_stay_recoverable_without_resurfacing(tmp_path):
    from src.core.anime_hub import snapshot
    from src.core.backup import create_backup, read_backup, restore_backup

    source, target = tmp_path / "source", tmp_path / "target"
    cfg = ConfigManager(source / "config.json")
    cfg.set(franchise_orders={"alice:1": [1, 2]})
    store = PrivateStore(source / "private.sqlite3", "Alice")
    media = "anilist:ANIME:1"
    store.put("journal", media+":1", dict(media=media, unit="1", note="Private", bookmark=8))
    store.put("bookmarks", "a"*32, dict(media=media, unit="1", title="Scene", timestamp=8))
    store.put("reactions", media+":episode:1", dict(media=media, kind="episode", unit="1", favorite=True, rating=10))
    store.put("franchise_routes", "1", {"entries": [{"anilist_id": 1}, {"anilist_id": 2}]})
    bundle = tmp_path / "profile.anipresence"
    create_backup(cfg, source, bundle)
    restored_cfg = ConfigManager(target / "config.json")
    restore_backup(restored_cfg, target, read_backup(bundle))
    restored = PrivateStore(target / "private.sqlite3", "Alice")
    library = [{"anilist_id": 1, "title": "Anime", "genres": ["Drama"], "status": "COMPLETED"}]
    assert not build_workspace(restored, library)["queue"]
    assert all(row["search_scope"] == "settings" for row in workspace_entries(restored, library))
    assert snapshot(restored, library, {})["dna"] == [("Drama", 1.4)]
    assert restored_cfg.data.franchise_orders == cfg.data.franchise_orders
    for collection in ("journal", "bookmarks", "reactions", "franchise_routes"):
        assert restored.list(collection) == store.list(collection)


def test_notification_dedup_restart_accounts_and_revision(tmp_path):
    path = tmp_path / "p.db"
    center = NotificationCenter(PrivateStore(path, "Alice"))
    row = center.add("sync", "operation:1", "Needs attention", now=100)
    reopened = NotificationCenter(PrivateStore(path, "Alice"))
    assert reopened.add("sync", "operation:1", "Duplicate", now=200) is None
    assert NotificationCenter(PrivateStore(path, "Bob")).records(now=300) == []
    reopened.change(row["identity"], 1, read=True)
    with pytest.raises(RevisionConflict):
        center.change(row["identity"], 1, dismissed=True)
    assert not reopened.records(unread=True, now=300)
    reopened.change(row["identity"], 2, read=False, snoozed_until=400)
    assert not reopened.records(now=300)
    assert reopened.unread_count(now=400) == 1
    reopened.mark_all_read()
    assert reopened.unread_count(now=400) == 0


def test_notifications_search_categories_and_quiet_hours(tmp_path):
    center = NotificationCenter(PrivateStore(tmp_path / "p.db", "Alice"))
    prefs = preferences({"desktop": True, "disabled": ["updates"], "quiet_start": 22, "quiet_end": 8})
    center.store.put("workspace", "notifications", prefs)
    assert center.add("updates", "new", "Update") is None
    center.add("queue", "due", "Straße", "A literal 100%_ match", now=100)
    assert len(center.records(query="STRASSE", category="queue", now=101)) == 1
    assert not center.records(query="%_fake", now=101)
    for hour, expected in ((23, True), (0, True), (7, True), (8, False), (21, False)):
        assert quiet_now(prefs, datetime(2026, 11, 1, hour).timestamp()) is expected
    center.store.put("workspace", "notifications", preferences({"desktop": True, "quiet": False}))
    assert len(center.desktop_due(now=101)) == 1
    assert not center.desktop_due(now=4000)
    with pytest.raises(ValueError):
        center.change(center.records(now=101)[0]["identity"], 1, snoozed_until=float("nan"))


def test_airing_inbox_without_desktop_and_stale_schedule(tmp_path):
    center = NotificationCenter(PrivateStore(tmp_path / "p.db", "Alice"))
    entry = {"anilist_id": 1, "title": "Show", "next_airing_episode": 3, "next_airing_at": 2000}
    center.scheduled([entry], 1000, now=1950)
    center.scheduled([entry], 1000, now=1950)
    assert len(center.records(now=1950)) == 1
    assert not center.desktop_due(now=1950)
    center.scheduled([entry], 1000, now=2001)
    assert {r["body"]["category"] for r in center.records(now=2001)} == {"airing", "releases"}
    center.scheduled([dict(entry, anilist_id=2)], 1, now=1000000)
    assert len(center.records(now=1000000)) == 2


def test_local_notifications_observe_snoozes_and_measured_recap(tmp_path):
    center = NotificationCenter(PrivateStore(tmp_path / "p.db", "Alice"))
    service = Organization(center.store)
    service.control("anilist:ANIME:1:3", snoozed_until=1000)
    center.collect_local(now=1100); center.collect_local(now=1101)
    assert len(center.records(category="queue", now=1101)) == 1
    now = datetime(2026, 11, 10).timestamp()
    center.recap({}, now=now)
    assert not center.records(category="recaps", now=now)
    center.recap({"2026-10-20": 60, "2026-11-01": 20}, now=now)
    center.recap({"2026-10-20": 60}, now=now)
    assert len(center.records(category="recaps", now=now)) == 1


def test_palette_account_scope_private_text_and_recent_commands(tmp_path):
    store = PrivateStore(tmp_path / "p.db", "Alice")
    store.put("reading", "anilist:MANGA:1", {"anilist_id": 1, "title": "Reading title", "chapter": "Special A"})
    store.put("journal", "anilist:MANGA:1:Special A", {"media": "anilist:MANGA:1", "unit": "Special A",
                                                     "note": "Secret spoiler", "spoiler": True})
    store.put("journal", "anilist:ANIME:1:12.50", {"media": "anilist:ANIME:1", "unit": "12.50",
                                               "note": "Secret anime spoiler", "spoiler": True, "bookmark": 3})
    store.put("bookmarks", "a"*32, {"media": "anilist:ANIME:1", "unit": "3", "title": "Private scene"})
    before = store.list("journal"), store.list("bookmarks")
    Organization(store).add({"anilist_id": 1, "title": "Old title"}, "4")
    store.put("collections", "b"*32, {"name": "Weekend"})
    entries = workspace_entries(store, [{"anilist_id": 1, "title": "Anime title"}])
    assert {e["search_scope"] for e in entries} == {"queue", "collections", "settings"}
    queued = next(e for e in entries if e["search_scope"] == "queue")
    assert queued["title"] == "Anime title" and queued["unit"] == "4"
    assert "Secret spoiler" not in repr(entries) and "Private scene" not in repr(entries)
    assert "Secret anime spoiler" not in repr(entries) and "Reading title" not in repr(entries)
    assert (store.list("journal"), store.list("bookmarks")) == before
    assert not store.get("workspace", "bookmark_migration")
    assert all(e["search_scope"] == "settings" for e in workspace_entries(PrivateStore(store.path, "Bob")))
    remember_command(store, "queue"); remember_command(store, "account"); remember_command(store, "queue")
    assert recent_commands(store) == ["queue", "account"]
    assert not recent_commands(PrivateStore(store.path, "Bob"))
    assert parse_query("@queue Special") == ("queue", "Special")
    for query in ("@reading Special", "@journals Private", "@bookmarks Private"):
        assert parse_query(query) == ("", query)
