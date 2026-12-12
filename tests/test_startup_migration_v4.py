import json
import sqlite3

import pytest

from legacy_data import LegacyStore, add_session
from src.config import ConfigManager
from src.core.private_store import PrivateStore
from src.core.migrations.startup import prepare_profile, prepare_database
from src.core.migrations.reading_v1 import recover_legacy, MigrationError
from src.core.migrations.preferences_v1 import recover_preferences


def old_profile(directory):
    config, path = directory / "config.json", directory / "private.sqlite3"
    original = {"navigation_version": 2, "current_tab": 7, "reading_measurement_enabled": True,
                "dashboard_order": ["hero", "reading", "watching"], "theme": "light",
                "protected_credentials": {"opaque": "unchanged-envelope"}}
    config.write_text(json.dumps(original), encoding="utf-8")
    store = LegacyStore(path, "Alice")
    store.put("reading", "anilist:MANGA:1", {"anilist_id": 1, "chapter": "12.50"},
              enqueue={"media": "anilist:MANGA:1", "changes": {"remove": True}})
    store.put("journal", "anilist:ANIME:1:2", {"media": "anilist:ANIME:1", "note": "Keep"})
    store.put("library_edits", "library:anilist:ANIME:1", {"media": "anilist:ANIME:1"},
              enqueue={"media": "anilist:ANIME:1", "changes": {"score": 80}})
    add_session(store, history=0)
    return config, path, original


def test_startup_archives_both_phases_and_recovers_originals_without_remote_calls(tmp_path, monkeypatch):
    monkeypatch.setattr("src.anime.anilist.AniListClient._query",
                        lambda *a, **k: pytest.fail("Migration contacted AniList"))
    config, path, original = old_profile(tmp_path)
    result = prepare_profile(config, path)
    current = json.loads(config.read_text())
    assert current["protected_credentials"] == original["protected_credentials"]
    assert current["dashboard_order"] == ["hero", "watching"] and current["current_tab"] == 0
    assert "reading_measurement_enabled" not in current
    store = PrivateStore(path, "Alice")
    assert not store.list("reading")
    assert len(store.pending()) == 1 and store.pending()[0]["identity"] == "library:anilist:ANIME:1"
    assert store.get("journal", "anilist:ANIME:1:2")["body"]["note"] == "Keep"
    again = prepare_profile(config, path)
    assert again["database"]["already_applied"] and again["preferences"]["already_applied"]
    recovered = tmp_path / "recovered.sqlite3"
    recover_legacy(path, result["database"]["archive"], recovered)
    with sqlite3.connect(recovered) as db:
        assert db.execute("SELECT chapter,history_visible FROM reading_sessions").fetchone() == ("12.50", 0)
        assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 2
    recovered_config = tmp_path / "recovered.json"
    recover_preferences(config, result["preferences"]["archive"], recovered_config)
    assert json.loads(recovered_config.read_text()) == original


@pytest.mark.parametrize("stop_after", ["database", "preferences"])
def test_interrupted_startup_resumes_completed_phase_without_replaying_it(tmp_path, stop_after):
    config, path, original = old_profile(tmp_path)
    def stop(stage):
        if stage == stop_after:
            raise OSError("Stopped between startup phases")
    with pytest.raises(OSError):
        prepare_profile(config, path, checkpoint=stop)
    if stop_after == "database":
        assert json.loads(config.read_text()) == original
    result = prepare_profile(config, path)
    assert result["database"]["already_applied"]
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='reading_sessions'").fetchone()


def test_config_archival_precedes_credential_migration_save(tmp_path, monkeypatch):
    config = tmp_path / "config.json"
    raw = {"reading_presence_enabled": True, "dashboard_order": ["reading", "watching"], "anilist_access_token": "secret"}
    config.write_text(json.dumps(raw))
    calls = []
    def protect():
        clean = json.loads(config.read_text())
        assert "reading_presence_enabled" not in clean and clean["anilist_access_token"] == "secret"
        assert (tmp_path / "legacy/preferences-v1.json").is_file()
        calls.append(True)
        return None
    monkeypatch.setattr("src.config.system_protector", protect)
    cfg = ConfigManager(config)
    cfg.set(theme="light")
    assert calls and not hasattr(cfg.data, "reading_presence_enabled")
    archive = json.loads((tmp_path / "legacy/preferences-v1.json").read_text())
    assert "anilist_access_token" not in archive["fields"] and "secret" not in repr(archive)


def test_new_profiles_have_only_anime_tables_and_no_unnecessary_archives(tmp_path):
    cfg = ConfigManager(tmp_path / "config.json")
    cfg.save()
    store = PrivateStore(tmp_path / "private.sqlite3", "")
    assert prepare_profile(cfg.path, store.path) == {"database": None, "preferences": None}
    with store.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='reading_sessions'").fetchone()
    assert not (tmp_path / "legacy").exists()


def test_missing_or_tampered_archive_stops_startup_before_preferences(tmp_path):
    config, path, original = old_profile(tmp_path)
    result = prepare_database(path)
    with sqlite3.connect(result["archive"]) as db:
        db.execute("UPDATE records SET original='{}'")
    with pytest.raises(MigrationError, match="integrity"):
        prepare_profile(config, path)
    assert json.loads(config.read_text()) == original
    assert not (tmp_path / "legacy/preferences-v1.json").exists()


def test_main_migration_failure_never_constructs_config_or_worker(tmp_path, monkeypatch):
    import main
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(main, "APP_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["anipresence"])
    monkeypatch.setattr(main, "setup_logging", lambda *a, **k: None)
    monkeypatch.setattr("src.core.migrations.startup.prepare_profile",
                        lambda *a, **k: (_ for _ in ()).throw(MigrationError("Recovery archive missing")))
    monkeypatch.setattr(main, "ConfigManager", lambda *a, **k: pytest.fail("Configuration writer started"))
    monkeypatch.setattr("src.core.worker.ControllerWorker", lambda *a, **k: pytest.fail("Worker started"))
    messages = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: messages.append(args[-1]))
    assert main.main() == 1 and "Recovery archive missing" in messages[0]
