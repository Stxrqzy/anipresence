import pytest

from src.anime.anilist import AniListConflict
from src.core.library_editor import LibraryEditor, mutate
from src.core.private_store import PrivateStore, RevisionConflict
from src.core.organization import Organization


def entry(identity=1, **values):
    return dict({"anilist_id": identity, "media_type": "ANIME", "title": "Title", "progress": 2,
                 "status": "CURRENT", "score": 70, "updated_at": 100}, **values)


class FakeClient:
    def __init__(self):
        self.remote = {"id": 50, "progress": 2, "status": "CURRENT", "score": 70, "updatedAt": 100}
        self.writes = []
        self.owner = "Alice"
    def fetch_viewer(self):
        return {"name": self.owner}
    def _query(self, query, variables):
        if query.startswith("query"):
            return {"Media": {"mediaListEntry": dict(self.remote)}}
        self.writes.append(variables)
        if "DeleteMediaListEntry" in query:
            self.remote = {}
            return {"DeleteMediaListEntry": {"deleted": True}}
        for key, value in variables.items():
            if key != "mediaId":
                self.remote["score" if key == "scoreRaw" else key] = value
        self.remote["updatedAt"] += 1
        return {"SaveMediaListEntry": dict(self.remote)}


def test_local_bulk_atomic_undo_conflicts_and_account_isolation(tmp_path):
    editor = LibraryEditor(PrivateStore(tmp_path / "p.db", "Alice"), "Alice")
    keys = ["anilist:ANIME:1", "anilist:ANIME:2"]
    undo = editor.local_batch(keys, {"local_tags": ["favorite", "favorite"], "priority": 4})
    assert editor.store.get("library_meta", keys[0])["body"]["local_tags"] == ["favorite"]
    editor.local_batch([keys[1]], {"favorite": True})
    with pytest.raises(RevisionConflict):
        editor.undo_local(undo)
    assert editor.store.get("library_meta", keys[0])["body"]["priority"] == 4
    assert not PrivateStore(editor.store.path, "Bob").get("library_meta", keys[0])
    latest = editor.local_batch(keys, {"priority": 2})
    editor.undo_local(latest)
    assert editor.store.get("library_meta", keys[0])["body"]["priority"] == 4
    with pytest.raises(RevisionConflict):
        editor.undo_local(latest)


def test_bulk_restart_retry_conflict_and_undo(tmp_path):
    path = tmp_path / "p.db"
    editor = LibraryEditor(PrivateStore(path, "Alice"), "Alice")
    editor.stage([entry()], {"score": 90})
    pending = editor.store.pending(prefix="library:")[0]
    editor.store.retry(pending["identity"], pending["revision"], "offline")
    editor = LibraryEditor(PrivateStore(path, "Alice"), "Alice")
    assert not editor.store.pending(prefix="library:")
    assert not PrivateStore(path, "Bob").pending(now=1e12)
    with editor.store.connect() as db:
        db.execute("UPDATE outbox SET retry_at=0")
    client = FakeClient()
    result = editor.sync(client)
    assert len(result["done"]) == 1 and client.remote["score"] == 90
    row = Organization(editor.store).documents("library_edits")[0]
    editor.undo_remote(row)
    client.remote["score"] = 95; client.remote["updatedAt"] += 1
    result = editor.sync(client)
    assert result["conflicts"] == 1 and len(client.writes) == 1
    assert not editor.store.pending(now=1e12, prefix="library:")


def test_bulk_requires_remote_baseline_and_explicit_removal(tmp_path):
    editor = LibraryEditor(PrivateStore(tmp_path / "p.db", "Alice"), "Alice")
    with pytest.raises(ValueError):
        editor.stage([entry(updated_at=0)], {"status": "PAUSED"})
    with pytest.raises(ValueError):
        editor.stage([entry()], {"remove": True})
    editor.stage([entry()], {"remove": True}, confirmed_removal=True)
    client = FakeClient()
    result = editor.sync(client)
    assert result["done"][0]["confirmed"]["removed"]
    with pytest.raises(ValueError):
        editor.undo_remote(Organization(editor.store).documents("library_edits")[0])


def test_stage_rolls_back_all_on_duplicate_and_sync_checks_owner(tmp_path):
    editor = LibraryEditor(PrivateStore(tmp_path / "p.db", "Alice"), "Alice")
    editor.stage([entry(2)], {"status": "PAUSED"})
    with pytest.raises(RevisionConflict):
        editor.stage([entry(1), entry(2)], {"status": "COMPLETED"})
    assert len(editor.store.pending()) == 1
    client = FakeClient(); client.owner = "Bob"
    assert editor.sync(client)["conflicts"] == 1 and not client.writes


def test_preflight_cancellation_and_reading_outbox_separation(tmp_path):
    editor = LibraryEditor(PrivateStore(tmp_path / "p.db", "Alice"), "Alice")
    editor.stage([entry()], {"score": 80})
    editor.store.put("reading", "anilist:MANGA:2", {"chapter": "3.5"}, enqueue={"progress": 3})
    client = FakeClient()
    assert not editor.sync(client, current=lambda: False)["done"]
    assert len(editor.store.pending()) == 2
    editor.sync(client)
    assert len(editor.store.pending()) == 1
    assert editor.store.pending()[0]["identity"] == "anilist:MANGA:2"


def test_legacy_reading_mutations_are_rejected_and_pending_jobs_are_untouched(tmp_path, monkeypatch):
    store = PrivateStore(tmp_path / "p.db", "Alice")
    editor = LibraryEditor(store, "Alice")
    with pytest.raises(ValueError, match="anime"):
        editor.stage([entry(), entry(2, media_type="MANGA")], {"status": "PAUSED"})
    assert not store.pending()
    with pytest.raises(ValueError, match="anime"):
        editor.local_batch(["anilist:ANIME:1", "anilist:MANGA:2"], {"favorite": True})
    assert not store.get("library_meta", "anilist:ANIME:1")
    body = {"media": "anilist:MANGA:2", "changes": {"remove": True},
            "expected": {}, "state": "pending"}
    store.put("library_edits", "library:anilist:MANGA:2", body, enqueue=body)
    before = store.pending(now=1e30)
    client = FakeClient()
    monkeypatch.setattr(client, "fetch_viewer", lambda: pytest.fail("Legacy mutation reached AniList"))
    with pytest.raises(ValueError, match="anime"):
        mutate(client, body, "Alice")
    assert editor.sync(client) == {"done": [], "conflicts": 0, "failed": 0}
    assert store.pending(now=1e30) == before
    assert store.get("library_edits", "library:anilist:MANGA:2")["body"] == body
    editor.stage([entry()], {"score": 90})
    client = FakeClient()
    assert len(editor.sync(client)["done"]) == 1 and client.remote["score"] == 90
    assert store.pending(now=1e30) == before


def test_large_local_batch_and_undo_are_transactional(tmp_path):
    editor = LibraryEditor(PrivateStore(tmp_path / "p.db", "Alice"), "Alice")
    keys = [f"anilist:ANIME:{i}" for i in range(1, 10001)]
    undo = editor.local_batch(keys, {"favorite": True})
    assert editor.store.get("library_meta", keys[-1])["body"]["favorite"]
    editor.undo_local(undo)
    assert editor.store.get("library_meta", keys[-1])["body"] == {}
