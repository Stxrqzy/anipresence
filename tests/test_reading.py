import pytest

from src.anime.reading import ReadingClient
from src.core.reading import ReadingLibrary
from src.core.reading_session import ReaderSample, ReadingSession


def test_decimal_progress_and_pending_survive_restart(tmp_path):
    library = ReadingLibrary(tmp_path / "private.sqlite3", "Alice")
    entry = {"anilist_id": 12, "title": "Book", "media_type": "MANGA"}
    library.save(entry, "12.5", "3", sync=True, expected=0)
    restored = ReadingLibrary(library.store.path, "Alice")
    assert restored.entries()[0]["chapter"] == "12.5"
    pending = restored.store.pending()[0]["body"]
    assert "progress" not in pending
    assert pending["progressVolumes"] == 3
    assert ReadingLibrary(library.store.path, "Bob").entries() == []


def test_conservative_measurement():
    session = ReadingSession()
    for at in range(0, 81, 10):
        result = session.sample(ReaderSample("one", at, True, True, 0, at/80))
    assert result["seconds"] == 80 and result["completion_suggested"]
    assert session.sample(ReaderSample("one", 80, True, True, 0, 1))["seconds"] == 80
    assert session.sample(ReaderSample("one", 90, False, False, 0, 1))["seconds"] == 80
    assert session.sample(ReaderSample("one", 200, True, True, 0, 1))["seconds"] == 80
    assert session.sample(ReaderSample("two", 210, True, True, 0, 1))["seconds"] == 0
    assert not session.snapshot()["completion_suggested"]


def test_sync_rejects_external_changes_and_stale_accounts():
    client = ReadingClient(access_token="test")
    client.fetch_viewer = lambda: {"name": "Alice", "id": 1}
    calls = []
    def query(q, variables):
        calls.append(q)
        return {"Media": {"chapters": 100, "mediaListEntry": {"progress": 20, "updatedAt": 2}}}
    client._query = query
    with pytest.raises(Exception, match="externally"):
        client.sync_reading(12, {"progress": 10, "expected": {"progress": 5, "updatedAt": 1}}, "Alice")
    assert len(calls) == 1 and not calls[0].startswith("mutation")
    with pytest.raises(Exception, match="account"):
        client.sync_reading(12, {"progress": 10}, "Bob")
    with pytest.raises(Exception, match="account"):
        client.sync_reading(12, {"progress": 10}, "Alice", lambda: False)


def test_instant_scroll_does_not_complete_or_count_idle():
    session = ReadingSession()
    session.sample(ReaderSample("one", 0, True, True, 0, 0))
    result = session.sample(ReaderSample("one", 1, True, True, 0, 1))
    assert not result["completion_suggested"]
    for at in range(10, 100, 10):
        result = session.sample(ReaderSample("one", at, True, True, 100, 1))
    assert result["seconds"] == 1


def test_local_only_edit_cancels_previous_pending_intent(tmp_path):
    library = ReadingLibrary(tmp_path / "private.sqlite3", "Alice")
    entry = {"anilist_id": 12, "title": "Book", "media_type": "MANGA"}
    library.save(entry, "12", sync=True, expected=0)
    assert library.store.pending()
    library.save(entry, "10.5", sync=False, expected=1)
    assert not library.store.pending()


def test_sync_serializes_workers_and_preserves_inflight_edit(tmp_path, monkeypatch):
    from threading import Event, Thread
    library = ReadingLibrary(tmp_path / "private.sqlite3", "Alice")
    entry = {"anilist_id": 12, "title": "Book", "media_type": "MANGA"}
    library.save(entry, "12", sync=True, expected=0)
    entered, release = Event(), Event()
    calls, results = [], []
    class Client:
        def __init__(self, **kwargs):
            self._session = type("Session", (), {"close": lambda self: None})()
        def sync_reading(self, identity, intent, account, current):
            assert current()
            calls.append(intent)
            entered.set()
            assert release.wait(5)
            return {"progress": 12, "progressVolumes": 0, "updatedAt": 100}
    monkeypatch.setattr("src.core.reading.ReadingClient", Client)
    thread = Thread(target=lambda: results.append(library.sync("token")))
    thread.start()
    try:
        assert entered.wait(5)
        other = ReadingLibrary(library.store.path, "alice")
        assert other.sync("token")["busy"]
        other.save(entry, "13.5", note="New edit", sync=True, expected=1)
    finally:
        release.set(); thread.join(5)
    assert results[0]["synced"] == 1 and len(calls) == 1
    saved = library.entries()[0]
    assert saved["chapter"] == "13.5" and saved["note"] == "New edit"
    assert saved["progress"] == 12
    assert library.store.pending()[0]["body"]["expected"]["updatedAt"] == 100
    lease = library.store.acquire_sync()
    assert lease
    library.store.release_sync(lease)


def test_import_preserves_pending_baseline_and_sync_reconciles_new_revision(tmp_path):
    library = ReadingLibrary(tmp_path / "private.sqlite3", "Alice")
    entry = {"anilist_id": 12, "title": "Book", "media_type": "MANGA", "progress": 4, "remote_updated": 1}
    library.save(entry, "5", sync=True, expected=0)
    operation = library.store.pending()[0]
    library.import_page([dict(entry, title="Updated metadata", progress=10, remote_updated=8, list_status="COMPLETED")])
    saved = library.entries()[0]
    assert saved["progress"] == 10 and saved["list_status"] == "CURRENT"
    assert library.store.pending()[0]["body"]["expected"]["progress"] == 4
    library.store.finish_reading_sync(operation, {"progress": 5, "progressVolumes": 0, "updatedAt": 9})
    saved = library.entries()[0]
    assert saved["progress"] == 5 and saved["title"] == "Updated metadata"
    assert not library.store.pending()


def test_explicit_completions_deduplicate_and_rereads_never_invent_time(tmp_path):
    library = ReadingLibrary(tmp_path / "private.sqlite3", "Alice")
    for _ in range(2):
        library.complete(12, "12.50")
    library.complete(12, "12.50", repeat_id="repeat-one")
    library.complete(12, "12.50", repeat_id="repeat-one")
    rows = library.store.sessions()
    assert len(rows) == 2 and sum(row["seconds"] for row in rows) == 0
    assert all(row["chapter"] == "12.50" and row["completed"] for row in rows)
    assert not library.store.pending()
    with pytest.raises(ValueError, match="first"):
        library.complete(12, "Special", repeat_id="repeat-two")


def test_library_filters_before_paging_and_keeps_unicode_literal_search(tmp_path):
    import json
    library = ReadingLibrary(tmp_path / "private.sqlite3", "Alice")
    with library.store.connect() as db:
        db.executemany("INSERT INTO documents VALUES(?,?,?,?,?,?)", [
            (library.store.owner, "reading", f"anilist:MANGA:{i}", 1, i,
             json.dumps({"anilist_id": i, "title": "Straße 100%_special" if i == 1 else f"Book {i}",
                         "aliases": ["日本語"] if i == 1 else [], "list_status": "CURRENT" if i == 1 else "PLANNING"}))
            for i in range(1, 551)])
    assert len(library.page()["entries"]) == 200 and library.page()["more"]
    assert len(library.page(page=3)["entries"]) == 150 and not library.page(page=3)["more"]
    for query in ("STRASSE", "100%_special", "日本語"):
        result = library.page(query)
        assert len(result["entries"]) == 1 and result["entries"][0]["anilist_id"] == 1
    assert library.page(status="continue")["entries"][0]["anilist_id"] == 1
    assert ReadingLibrary(library.store.path, "Bob").page()["entries"] == []
