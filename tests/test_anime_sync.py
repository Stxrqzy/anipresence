import time

import pytest

from src.anime.anilist import AniListClient, AniListConflict, AniListError
from src.core.anime_sync import AnimeSyncQueue
from src.core.private_store import PrivateStore, RevisionConflict


def enqueue(queue, episode=3, start=100, expected=None):
    return queue.enqueue(42, episode, 12, "Title", 150, start, expected)


def test_durable_dedup_backoff_and_account_isolation(tmp_path):
    path = tmp_path / "private.sqlite3"
    queue = AnimeSyncQueue(path, "Alice")
    assert enqueue(queue)
    operation = queue.rows()[0]
    queue.retry(operation)
    assert not enqueue(queue)
    reopened = AnimeSyncQueue(path, " ALICE ")
    assert len(reopened.rows()) == 1 and reopened.rows()[0]["attempts"] == 1
    assert not reopened.rows(due=True)
    assert not AnimeSyncQueue(path, "Bob").rows()
    assert not PrivateStore(path, "Alice").pending()  # reading outbox is independent
    assert reopened.rows(due=True, now=time.time()+31)
    reopened.finish(operation)
    assert not reopened.rows()
    assert not enqueue(reopened, start=200)


def test_newer_intent_survives_ack_and_rebases_own_prior_write(tmp_path):
    queue = AnimeSyncQueue(tmp_path / "private.sqlite3", "Alice")
    baseline = {"progress": 2, "status": "CURRENT", "updatedAt": 50}
    enqueue(queue, expected=baseline)
    operation = queue.rows()[0]
    enqueue(queue, episode=4, start=160, expected=baseline)
    remote = {"progress": 3, "status": "CURRENT", "updatedAt": 170}
    queue.finish(operation, remote=remote)
    remaining = queue.rows()[0]
    assert remaining["body"]["episode"] == 4
    assert remaining["body"]["expected"] == remote
    with pytest.raises(RevisionConflict):
        queue.cancel(42, operation["revision"])
    queue.cancel(42, remaining["revision"])
    assert not queue.rows()
    assert not enqueue(queue, episode=4, start=160)


def test_conflicts_stay_blocked_and_leases_expire(tmp_path):
    queue = AnimeSyncQueue(tmp_path / "private.sqlite3", "Alice")
    enqueue(queue)
    op = queue.rows()[0]
    lease = queue.store.acquire_sync()
    assert queue.current(op, lease)
    assert not queue.store.acquire_sync()
    queue.finish(op, "conflict", "Review changes")
    assert not queue.rows(due=True, now=10**12)
    assert not queue.current(op, lease)
    assert not enqueue(queue)
    queue.store.release_sync(lease)
    assert queue.store.acquire_sync()


def client_with_remote(monkeypatch, remote, name="Alice"):
    client = AniListClient(access_token="test-token")
    mutations = []
    def query(text, variables):
        if text.lstrip().startswith("query"):
            return {"Viewer": {"id": 1, "name": name}, "Media": {"episodes": 12, "mediaListEntry": remote}}
        mutations.append(variables)
        return {"SaveMediaListEntry": dict(progress=variables["progress"], status=variables["status"], updatedAt=200)}
    monkeypatch.setattr(client, "_query", query)
    return client, mutations


@pytest.mark.parametrize("remote", [
    {"progress": 1, "status": "CURRENT", "updatedAt": 151},
    {"progress": 1, "status": "CURRENT"},
    None,
])
def test_changed_or_removed_remote_baseline_blocks_stale_write(monkeypatch, remote):
    client, mutations = client_with_remote(monkeypatch, remote)
    with pytest.raises(AniListConflict):
        client.sync_progress(42, 3, account="Alice", observed_at=150,
                             expected={"progress": 2, "status": "CURRENT", "updatedAt": 100})
    assert not mutations


def test_remote_already_ahead_acknowledges_and_account_change_cancels(monkeypatch):
    client, mutations = client_with_remote(monkeypatch, {"progress": 5, "status": "CURRENT", "updatedAt": 200})
    assert not client.sync_progress(42, 3, account="Alice", observed_at=150)
    with pytest.raises(AniListConflict):
        client.sync_progress(42, 3, account="Bob", observed_at=150)
    client, mutations = client_with_remote(monkeypatch, None)
    with pytest.raises(AniListError, match="deferred"):
        client.sync_progress(42, 3, account="Alice", observed_at=150, current=lambda: False)
    assert not mutations


def test_v2_upgrade_archives_reading_intent_before_anime_queue_starts(tmp_path):
    path = tmp_path / "private.sqlite3"
    from legacy_data import LegacyStore
    store = LegacyStore(path, "Alice")
    store.put("reading", "anilist:MANGA:7", {"chapter": "12.50"}, enqueue={"progress": 12})
    with store.connect() as db:
        db.execute("DROP TABLE anime_sync")
        db.execute("PRAGMA user_version=2")
    queue = AnimeSyncQueue(path, "Alice")
    enqueue(queue)
    assert not queue.store.get("reading", "anilist:MANGA:7") and not queue.store.pending()
    from src.core.migrations.reading_v1 import recover_legacy
    import sqlite3, json
    recovered = tmp_path / "recovered.sqlite3"
    recover_legacy(path, tmp_path / "legacy/reading-v1.sqlite3", recovered)
    with sqlite3.connect(recovered) as db:
        assert json.loads(db.execute("SELECT body FROM documents WHERE collection='reading'").fetchone()[0])["chapter"] == "12.50"
        assert json.loads(db.execute("SELECT body FROM outbox").fetchone()[0]) == {"progress": 12}


def test_rebased_snapshot_can_be_newer_than_observation(monkeypatch):
    remote = {"progress": 3, "status": "CURRENT", "updatedAt": 170}
    client, mutations = client_with_remote(monkeypatch, remote)
    assert client.sync_progress(42, 4, account="Alice", observed_at=160, expected=remote)
    assert mutations[0]["progress"] == 4


def test_controller_restart_flushes_without_browser_and_preserves_other_owner(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from src.config import ConfigManager
    from src.core.controller import Controller
    from src.ui.bridge import UiBridge
    monkeypatch.setattr("src.core.controller.APP_DIR", tmp_path)
    cfg = ConfigManager(tmp_path / "config.json")
    cfg.set(anilist_username="Alice", anilist_sync_account="Alice",
            anilist_access_token="test-secret", anilist_sync_enabled=True, extension_port=0)
    enqueue(AnimeSyncQueue(tmp_path / "private.sqlite3", "Alice"))
    enqueue(AnimeSyncQueue(tmp_path / "private.sqlite3", "Bob"))
    controller = Controller(ConfigManager(cfg.path), UiBridge())
    calls = []
    class ImmediateThread:
        def __init__(self, target, **kwargs):
            self.target = target
        def start(self):
            self.target()
    def sync(*args, **kwargs):
        assert kwargs["account"] == "Alice" and kwargs["current"]()
        calls.append(args)
        return True
    monkeypatch.setattr("src.core.controller.threading.Thread", ImmediateThread)
    monkeypatch.setattr("src.core.controller.AniListClient", lambda **kwargs:
                        SimpleNamespace(sync_progress=sync, _session=SimpleNamespace(close=lambda: None)))
    controller._retry_pending_episodes()
    assert calls == [(42, 3, 12)]
    assert not controller.sync_status()["pending"]
    assert AnimeSyncQueue(tmp_path / "private.sqlite3", "Bob").rows()
    controller._retry_pending_episodes()
    assert len(calls) == 1


def test_server_response_not_confirmed_leaves_intent_retryable(monkeypatch):
    client = AniListClient(access_token="test-token")
    monkeypatch.setattr(client, "_query", lambda text, values:
        {"Viewer": {"id": 1, "name": "Alice"}, "Media": {"episodes": 12}}
        if text.lstrip().startswith("query") else {})
    with pytest.raises(AniListError, match="confirm"):
        client.sync_progress(42, 3, account="Alice", observed_at=150)
