"""Per-account profiles: switching loads each account's own watchlog save file."""
import os
import sys

import pytest
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.config import ConfigManager
from src.core.controller import Controller
from src.ui.bridge import UiBridge


@pytest.fixture(scope="module")
def app():
    existing = QApplication.instance()
    if existing is not None:
        return existing
    return QApplication(sys.argv)


def make_controller(tmp_path):
    cfg = ConfigManager(str(tmp_path / "config.json"))
    cfg.set(rpc_enabled=False, detection_enabled=True, extension_port=0)
    return Controller(cfg, UiBridge())


def test_add_switch_isolates_watchlogs(tmp_path, app, monkeypatch):
    import src.core.controller as ctrl_mod

    monkeypatch.setattr(ctrl_mod, "APP_DIR", tmp_path)
    ctrl = make_controller(tmp_path)

    assert ctrl.active_anilist_account == ""
    assert ctrl.anilist_accounts == []

    # Default-profile recordings must not be claimed by the next account.
    ctrl.watchlog.add("Shared Show", 1, "site", "u", "", 100.0)
    ctrl.add_anilist_account("Alice")
    assert ctrl.active_anilist_account == "Alice"
    assert (tmp_path / "watchlog.json").exists()
    assert ctrl.watchlog.total_seconds() == 0

    # New recording goes to Alice's file.
    ctrl.watchlog.add("Alice Show", 2, "site", "u", "", 50.0)

    # A second account starts from an empty file of its own.
    ctrl.add_anilist_account("Bob")
    assert ctrl.active_anilist_account == "Bob"
    assert ctrl.watchlog.total_seconds() == 0.0

    # Switching back reloads Alice's save file.
    ctrl.switch_anilist_account("Alice")
    assert ctrl.watchlog.total_seconds() == pytest.approx(50.0)

    # Removing a non-active account leaves the active one untouched.
    ctrl.remove_anilist_account("Bob")
    assert ctrl.active_anilist_account == "Alice"
    assert "Bob" not in ctrl.anilist_accounts


def test_local_history_switch_flushes_old_samples_and_survives_restart(tmp_path, app, monkeypatch):
    monkeypatch.setattr("src.core.controller.APP_DIR", tmp_path)
    ctrl = make_controller(tmp_path)
    ctrl.add_anilist_account("Alice")
    ctrl.recent.add({"title":"Alice Show","episode":1,"website":"site"})
    ctrl._watch_meta["old"] = ("Alice Show",1,"site","https://example.com","")
    ctrl._watch_accum["old"] = 8
    ctrl._watch_progress["old"] = 120
    generation=ctrl._account_generation
    ctrl.switch_anilist_account("Bob")
    assert ctrl.recent.items() == []
    assert ctrl.watchlog.total_seconds() == 0
    assert not ctrl._watch_progress and not ctrl._watch_accum
    assert ctrl._record_session(None,None,0,generation) is None
    ctrl.recent.add({"title":"Bob Show","episode":3,"website":"site"})
    ctrl.switch_anilist_account("Alice")
    assert [e["title"] for e in ctrl.recent.items()] == ["Alice Show"]
    assert ctrl.recent.items()[0]["watch_seconds"] == 8
    assert ctrl.watchlog.total_seconds() == 8
    restarted=Controller(ConfigManager(tmp_path/"config.json"),UiBridge())
    assert [e["title"] for e in restarted.recent.items()] == ["Alice Show"]
    restarted.clear_recent()
    restarted.switch_anilist_account("Bob")
    assert [e["title"] for e in restarted.recent.items()] == ["Bob Show"]


def test_legacy_recent_migration_only_assigns_unique_recorded_owners(tmp_path, app, monkeypatch):
    import json
    from src.core.recent import migrate_recent, recent_path_for, RecentHistory
    from src.core.watchlog import WatchLog
    rows=[{"title":"Known","anilist_id":7,"episode":1},{"title":"Unknown","episode":2},
          {"title":"Shared","anilist_id":8,"episode":1}]
    source=tmp_path/"recent.json";source.write_text(json.dumps(rows))
    for name in ("alice","bob"):
        log=WatchLog(tmp_path/f"watchlog-{name}.json")
        log.add("Shared",1,"site","u","",10,media_id=8)
    WatchLog(tmp_path/"watchlog-alice.json").add("Known",1,"site","u","",10,media_id=7)
    migrate_recent(tmp_path,["Alice","Bob"])
    assert [e["title"] for e in RecentHistory(recent_path_for("Alice",tmp_path)).items()] == ["Known"]
    assert [e["title"] for e in RecentHistory(recent_path_for("",tmp_path)).items()] == ["Unknown","Shared"]
    assert RecentHistory(recent_path_for("Bob",tmp_path)).items() == []
    assert json.loads(source.read_text()) == rows


def test_switch_to_default_profile(tmp_path, app, monkeypatch):
    import src.core.controller as ctrl_mod

    monkeypatch.setattr(ctrl_mod, "APP_DIR", tmp_path)
    ctrl = make_controller(tmp_path)

    ctrl.add_anilist_account("Alice")
    ctrl.watchlog.add("A", 1, "site", "u", "", 60.0)

    ctrl.switch_anilist_account("")
    assert ctrl.active_anilist_account == ""
    assert ctrl.watchlog.total_seconds() == 0.0

    ctrl.switch_anilist_account("Alice")
    assert ctrl.watchlog.total_seconds() == pytest.approx(60.0)


def test_add_existing_account_is_noop_dup(tmp_path, app, monkeypatch):
    import src.core.controller as ctrl_mod

    monkeypatch.setattr(ctrl_mod, "APP_DIR", tmp_path)
    ctrl = make_controller(tmp_path)

    ctrl.add_anilist_account("Alice")
    ctrl.add_anilist_account("Alice")
    assert ctrl.anilist_accounts == ["Alice"]


def test_categorize_list_entry_groups_by_status(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media

    monkeypatch.setattr("src.core.controller.APP_DIR", tmp_path)
    ctrl = make_controller(tmp_path)

    media = Media(
        id=1, title_romaji="Show", site_url="https://anilist.co/anime/1",
        episodes=24,
    )
    records, sections = [], {"Watching": [], "Planning": [], "Completed": []}
    for status, progress in (("CURRENT", 5), ("PLANNING", 0), ("COMPLETED", 24)):
        records, sections = ctrl._categorize_list_entry(
            {"media": media, "status": status, "progress": progress},
            media, records, sections,
        )

    assert [e["title"] for e in sections["Watching"]] == ["Show"]
    assert sections["Planning"][0]["status"] == "PLANNING"
    assert sections["Completed"][0]["progress"] == 24
    # Only current/completed/repeating with progress seed watch time.
    assert len(records) == 2
    assert records[0]["seconds"] == 5 * 1440
