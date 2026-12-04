import copy
import json
import zipfile
from datetime import date
import pytest
from src.config import ConfigManager
from src.core.private_store import PrivateStore
from src.core.bookmarks import Bookmarks
from src.core.media import MediaKey, ReadingPosition
from src.core.backup import create_backup, read_backup, restore_backup, validate_backup
from src.core.insights import build_insights
from src.core.rewind import build_rewind


def test_backup_credential_free_roundtrip_conflicts_and_no_sync_replay(tmp_path):
    source = tmp_path / "source"; source.mkdir()
    cfg = ConfigManager(source / "config.json")
    cfg.set(anilist_accounts=["Alice"], anilist_username="Alice", anilist_access_token="sensitive-token-value",
            anilist_sync_account="Alice", anilist_sessions={"alice": "sensitive-token-value"},
            anilist_client_secret="saved-client-secret", theme="light")
    store = PrivateStore(source / "private.sqlite3", "Alice")
    store.put("guides", "old-guide", {"schema": 1, "title": "Archived route", "entries": []})
    store.put("evidence", "anilist:ANIME:20", {"spans": [{"kind":"classification","first":1,"last":2,
              "category":"mixed","source":"https://example.org/citation","note":""}]})
    mark = Bookmarks(store).save({"media": "anilist:MANGA:1", "title": "Book", "unit": "12.50", "note": "Private note"})
    store.put("reading", "anilist:MANGA:1", {"anilist_id": 1, "chapter": "12.50", "volume": "Special A"},
              enqueue={"progress": 12})
    store.record_session("one", MediaKey("MANGA", 1), ReadingPosition("12.50", "Special A"), 10, 40, 30)
    (source / "watchlog-alice.json").write_text(json.dumps({"days": {"2026-11-01": 60}, "titles": {}}))
    archive = tmp_path / "backup.anipresence"
    counts = create_backup(cfg, source, archive)
    assert counts["sessions"] == 1
    with zipfile.ZipFile(archive) as zipped:
        raw = zipped.read("backup.json")
    assert b"sensitive-token-value" not in raw and b"protected_credentials" not in raw
    assert b"saved-client-secret" not in raw and b"anilist_client_secret" not in raw
    manifest = read_backup(archive)
    target = tmp_path / "target"; target.mkdir()
    restored_cfg = ConfigManager(target / "config.json")
    restored_cfg.set(anilist_access_token="keep-my-existing-token")
    result = restore_backup(restored_cfg, target, manifest)
    assert result["inserted"] >= 3 and result["histories"] == 1
    restored = PrivateStore(target / "private.sqlite3", "Alice")
    assert restored.get("guides", "old-guide")["body"]["title"] == "Archived route"
    assert restored.get("evidence", "anilist:ANIME:20")["body"]["spans"][0]["category"] == "mixed"
    assert restored.get("bookmarks", mark["identity"])["body"]["note"] == "Private note"
    assert restored.get("reading", "anilist:MANGA:1")["body"]["chapter"] == "12.50"
    assert restored_cfg.data.anilist_access_token == "keep-my-existing-token"
    assert restored_cfg.data.theme == "light" and not restored.pending(now=1e30)
    assert len(restored.sessions(end=100)) == 1
    changed = dict(mark["body"], note="Newer local note")
    restored.put("bookmarks", mark["identity"], changed)
    again = restore_backup(restored_cfg, target, manifest)
    assert again["inserted"] == 0 and again["histories"] == 0
    assert restored.get("bookmarks", mark["identity"])["body"]["note"] == "Newer local note"
    assert not PrivateStore(target / "private.sqlite3", "Bob").list("bookmarks")


def empty_manifest():
    return {"schema": 1, "preferences": {}, "accounts": [], "documents": [], "reading_sessions": [], "histories": {}}


def test_backup_rejects_traversal_credentials_newer_schema_and_invalid_owner(tmp_path):
    for patch in ({"schema": 2}, {"preferences": {"anilist_access_token": "secret"}},
                  {"histories": {"../watchlog.json": {}}}):
        with pytest.raises(ValueError):
            validate_backup(dict(empty_manifest(), **patch))
    archive = tmp_path / "bad.anipresence"
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("../backup.json", "{}")
    with pytest.raises(ValueError):
        read_backup(archive)
    manifest = empty_manifest()
    manifest["documents"] = [{"owner": "Alice", "collection": "journal", "identity": "one", "revision": 1, "updated": 0, "body": {}}]
    with pytest.raises(ValueError):
        validate_backup(manifest)


def test_restore_failure_rolls_back_new_records_and_files(tmp_path, monkeypatch):
    cfg = ConfigManager(tmp_path / "config.json")
    manifest = empty_manifest()
    manifest["documents"] = [{"owner": "local", "collection": "workspace", "identity": "test", "revision": 1,
                              "updated": 0, "body": {"value": True}}]
    manifest["histories"] = {"recent.json": [{"title": "Old history"}]}
    monkeypatch.setattr(cfg, "set", lambda **kwargs: (_ for _ in ()).throw(OSError("Disk full")))
    with pytest.raises(OSError):
        restore_backup(cfg, tmp_path, manifest)
    assert not PrivateStore(tmp_path / "private.sqlite3", "").get("workspace", "test")
    assert not (tmp_path / "recent.json").exists()


def test_v36_backup_preserves_visibility_arcs_and_reviewed_integrations(tmp_path):
    from src.core.arcs import validate
    from src.core.integrations import IntegrationManager
    from src.core.privacy import Privacy, DEFAULTS
    source = tmp_path / "source"; source.mkdir()
    cfg = ConfigManager(source / "config.json")
    cfg.set(anilist_accounts=["Alice"], anilist_username="Alice", touch_mode="always")
    path = source / "private.sqlite3"
    privacy = Privacy(cfg, path, "Alice")
    legacy_arcs = validate({"schema": 1, "anilist_id": 21, "numbering": "anilist-entry",
        "source": {"url": "https://example.org", "license": "test", "attribution": "test", "accessed": "2026-01-01"},
        "arcs": [{"id": "legacy", "name": "Saved correction", "saga": "Saved saga", "ranges": [[1, 3]]}]})
    PrivateStore(path, "Alice").put("arcs", "21", legacy_arcs)
    IntegrationManager(path, "Alice").install("retrocrush-episodes", "1.0.0")
    privacy.configure(True, dict(DEFAULTS, statistics=False))
    PrivateStore(path, "Alice").record_session("private-history", MediaKey("MANGA", 1),
                                             ReadingPosition("2"), 10, 40, 30)
    archive = tmp_path / "v36.anipresence"
    create_backup(cfg, source, archive)
    manifest = read_backup(archive)
    assert manifest["reading_sessions"][0]["history_visible"] == 0
    target = tmp_path / "target"; target.mkdir()
    restored_cfg = ConfigManager(target / "config.json")
    restore_backup(restored_cfg, target, manifest)
    restored = PrivateStore(target / "private.sqlite3", "Alice")
    assert not restored.sessions(end=100)
    with restored.connect() as db:
        row = db.execute("SELECT history_visible,statistics_visible FROM reading_sessions").fetchone()
        assert tuple(row) == (0, 1)
    assert restored.get("arcs", "21")["body"] == legacy_arcs
    assert IntegrationManager(restored.path, "Alice").active()[0]["version"] == "1.0.0"
    assert restored_cfg.data.touch_mode == "always"
    # Pre-v4 backups omit both flags and retain their historical visibility.
    old = copy.deepcopy(manifest)
    old["reading_sessions"][0].pop("history_visible")
    old["reading_sessions"][0].pop("statistics_visible")
    legacy = tmp_path / "legacy"; legacy.mkdir()
    restore_backup(ConfigManager(legacy / "config.json"), legacy, old)
    assert len(PrivateStore(legacy / "private.sqlite3", "Alice").sessions(end=100)) == 1


def test_rewind_distinguishes_measured_estimated_and_no_history():
    start, end = date(2026, 11, 1), date(2026, 11, 30)
    reading = {"days": {}, "titles": {}, "completed_chapters": 0}
    empty = build_insights({}, reading, [], start, end)
    assert "No measured" in repr(build_rewind(empty))
    anime = {"days": {"2026-11-01": 3600}, "titles": [
        {"title": "Estimated only", "seconds": 3600, "days": {"2026-11-01": 3600}, "estimated_days": {"2026-11-01": 3600}}]}
    snapshot = build_insights(anime, reading, [], start, end)
    slides = build_rewind(snapshot)
    assert "Estimated only" not in repr(slides[1])
    assert slides[-1]["caption"] == "dated AniList estimates"
    assert snapshot["totals"]["anime_measured"] == 0
