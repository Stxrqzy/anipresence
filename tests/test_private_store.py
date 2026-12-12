import pytest

from src.core.media import MediaKey, MediaKind, unit_label, SkipInterval, Source
from src.core.private_store import PrivateStore, RevisionConflict
from legacy_data import LegacyStore, add_session, sessions


def test_account_scope_revisions_and_restart(tmp_path):
    path = tmp_path / "private.sqlite3"
    a = PrivateStore(path, "Alice")
    b = PrivateStore(path, "Bob")
    key = MediaKey(MediaKind.ANIME, 12).key
    a.put("queue", key, {"unit": "12.5"}, expected=0, enqueue={"episode": 12})
    assert b.get("queue", key) is None
    assert b.pending() == []
    again = PrivateStore(path, " ALICE ")
    assert again.get("queue", key)["body"]["unit"] == "12.5"
    with pytest.raises(RevisionConflict):
        again.put("queue", key, {}, expected=0)
    again.put("queue", key, {"unit": "13"}, expected=1, enqueue={"episode": 13})
    a.acknowledge(key, 1)
    assert a.pending()[0]["revision"] == 2
    a.acknowledge(key, 2)
    assert a.pending() == []


def test_typed_positions_and_validated_intervals():
    with pytest.raises(ValueError):
        MediaKey("MANGA", 20)
    with pytest.raises(ValueError):
        MediaKey.parse("anilist:MANGA:20")
    assert unit_label("12.50") == "12.50"
    assert unit_label("Special") == "Special"
    with pytest.raises(ValueError):
        unit_label("bad\nlabel")
    media = MediaKey("ANIME", 20)
    skip = SkipInterval(media, 5, 60, 150, 1440, "op", Source("test", "https://example.org", 0))
    assert skip.applicable(media, 5, 1441)
    assert not skip.applicable(media, 6, 1440)
    assert not skip.applicable(media, 5, 1500)
    assert not skip.applicable(media, 5, float("nan"))


def test_future_schema_and_oversized_documents_rejected(tmp_path):
    store = PrivateStore(tmp_path / "private.sqlite3", "a")
    with pytest.raises(ValueError):
        store.put("notes", "a", {"note": "x" * 512001})
    with store.connect() as db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(ValueError, match="newer"):
        PrivateStore(store.path, "a")


def test_v1_upgrade_retains_private_records_outbox_and_sessions(tmp_path):
    path = tmp_path / "private.sqlite3"
    store = LegacyStore(path, "Alice")
    key = "anilist:MANGA:12"
    store.put("reading", key, {"chapter": "12.50", "note": "Private"}, expected=0,
              enqueue={"status": "CURRENT"})
    add_session(store, "existing", media=key, started=100, ended=110, seconds=10)
    # Schema v1 had the same document/session/outbox tables, without sync leases.
    with store.connect() as db:
        db.execute("DROP TABLE sync_leases")
        db.execute("PRAGMA user_version=1")
    upgraded = PrivateStore(path, "Alice")
    assert not upgraded.get("reading", key) and not upgraded.pending() and not sessions(upgraded)
    from src.core.migrations.reading_v1 import recover_legacy
    destination = tmp_path / "recovered.sqlite3"
    recover_legacy(path, tmp_path / "legacy/reading-v1.sqlite3", destination)
    import sqlite3, json
    with sqlite3.connect(destination) as db:
        assert json.loads(db.execute("SELECT body FROM documents WHERE collection='reading'").fetchone()[0]) == {
            "chapter": "12.50", "note": "Private"}
        assert json.loads(db.execute("SELECT body FROM outbox").fetchone()[0]) == {"status": "CURRENT"}
        assert db.execute("SELECT seconds FROM reading_sessions").fetchone()[0] == 10
    lease = upgraded.acquire_sync()
    assert lease
    upgraded.release_sync(lease)
    with upgraded.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
    assert PrivateStore(path, "Bob").get("reading", key) is None
