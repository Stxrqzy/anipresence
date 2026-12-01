import pytest

from src.core.media import MediaKey, MediaKind, ReadingPosition, SkipInterval, Source
from src.core.private_store import PrivateStore, RevisionConflict


def test_account_scope_revisions_and_restart(tmp_path):
    path = tmp_path / "private.sqlite3"
    a = PrivateStore(path, "Alice")
    b = PrivateStore(path, "Bob")
    key = MediaKey(MediaKind.MANGA, 12).key
    a.put("reading", key, {"chapter": "12.5"}, expected=0, enqueue={"chapters": 12})
    assert b.get("reading", key) is None
    assert b.pending() == []
    again = PrivateStore(path, " ALICE ")
    assert again.get("reading", key)["body"]["chapter"] == "12.5"
    with pytest.raises(RevisionConflict):
        again.put("reading", key, {}, expected=0)
    again.put("reading", key, {"chapter": "13"}, expected=1, enqueue={"chapters": 13})
    a.acknowledge(key, 1)
    assert a.pending()[0]["revision"] == 2
    a.acknowledge(key, 2)
    assert a.pending() == []


def test_sessions_deduplicate_without_inventing_duration(tmp_path):
    store = PrivateStore(tmp_path / "private.sqlite3", "")
    media = MediaKey("MANGA", 12)
    position = ReadingPosition("Special 2", "3")
    for _ in range(2):
        store.record_session("session", media, position, 100, 160, 35, True)
    assert len(store.sessions(end=200)) == 1
    assert store.sessions(end=200)[0]["chapter"] == "Special 2"
    with pytest.raises(ValueError):
        store.record_session("invalid", media, position, 100, 160, 61)


def test_typed_positions_and_validated_intervals():
    assert MediaKey("MANGA", 20) != MediaKey("ANIME", 20)
    assert ReadingPosition("12.50").chapter == "12.50"
    assert ReadingPosition.integer_progress("12.50") is None
    assert ReadingPosition.integer_progress("Special") is None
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
    store = PrivateStore(path, "Alice")
    key = MediaKey("MANGA", 12)
    store.put("reading", key.key, {"chapter": "12.50", "note": "Private"}, expected=0,
              enqueue={"status": "CURRENT"})
    store.record_session("existing", key, ReadingPosition("12.50"), 100, 110, 10)
    # Schema v1 had the same document/session/outbox tables, without sync leases.
    with store.connect() as db:
        db.execute("DROP TABLE sync_leases")
        db.execute("PRAGMA user_version=1")
    upgraded = PrivateStore(path, "Alice")
    assert upgraded.get("reading", key.key) == {"body": {"chapter": "12.50", "note": "Private"}, "revision": 1}
    assert upgraded.pending()[0]["body"] == {"status": "CURRENT"}
    assert upgraded.sessions(end=200)[0]["seconds"] == 10
    lease = upgraded.acquire_sync()
    assert lease
    upgraded.release_sync(lease)
    with upgraded.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
    assert PrivateStore(path, "Bob").get("reading", key.key) is None
