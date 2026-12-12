import logging
import time
from types import SimpleNamespace

import pytest

from src.config import ConfigManager
from src.core.privacy import Privacy, DEFAULTS, outbound_context, cloud_allowed
from src.core.private_store import PrivateStore
from src.anime.anilist import AniListClient, AniListError


def policy(tmp_path):
    cfg = ConfigManager(str(tmp_path / "config.json"))
    cfg.set(anilist_username="Alice", anilist_access_token="alice-token", anilist_sync_account="Alice")
    return Privacy(cfg, tmp_path / "private.sqlite3", "Alice")


@pytest.mark.parametrize("history,statistics", [(False, False), (False, True), (True, False), (True, True)])
def test_journal_history_and_statistics_policies_are_independent(tmp_path, history, statistics):
    p = policy(tmp_path)
    p.configure(True, dict(DEFAULTS, history=history, statistics=statistics))
    store = PrivateStore(p.path, "Alice")
    assert store.allowed("statistics") is not statistics
    if history:
        with pytest.raises(ValueError):
            store.put("journal", "anilist:ANIME:12:2", {"note": "Private"})
    else:
        store.put("journal", "anilist:ANIME:12:2", {"note": "Saved"})
    p.configure(False)
    reopened = PrivateStore(p.path, "Alice")
    assert len(reopened.list("journal")) == (0 if history else 1)
    assert not PrivateStore(p.path, "Bob").list("journal")


def test_account_lifetimes_expiration_and_restart(tmp_path):
    p = policy(tmp_path)
    p.configure(True, duration="timed", minutes=15)
    expiration = p.profile()["expires"]
    p.switch("Bob")
    assert not p.active()
    p.switch("ALICE")
    assert p.active() and p.expired(False, expiration+1)
    assert Privacy(p.cfg, p.path, "Alice").active()
    p.configure(True, duration="application")
    assert not Privacy(p.cfg, p.path, "Alice").active()
    p.configure(True, duration="session")
    assert not p.expired(True, 100)
    assert not p.expired(False, 101)
    assert p.expired(False, 132)


def test_mutation_and_stale_client_never_dispatch(tmp_path, monkeypatch):
    p = policy(tmp_path)
    client = AniListClient(access_token="alice-token")
    calls = []
    monkeypatch.setattr(client._session, "post", lambda *a, **k: calls.append(k))
    p.configure(True)
    with pytest.raises(AniListError): client._query("mutation { SaveMediaListEntry { id } }", {})
    p.configure(False)
    with pytest.raises(AniListError): client._query("mutation { SaveMediaListEntry { id } }", {})
    assert not calls


def test_privacy_transition_during_rate_wait_cancels_dispatch(tmp_path, monkeypatch):
    p = policy(tmp_path); client = AniListClient(access_token="alice-token")
    client._rate_wait_until = time.time()+10
    monkeypatch.setattr("src.anime.anilist.time.sleep", lambda _: p.configure(True))
    monkeypatch.setattr(client._session, "post", lambda *a, **k: pytest.fail("private mutation dispatched"))
    with pytest.raises(AniListError): client._query("mutation { SaveMediaListEntry { id } }", {})


def test_stale_store_and_outbound_context_do_not_resume_after_exit(tmp_path):
    p = policy(tmp_path); store = PrivateStore(p.path, "Alice")
    epoch = p.epoch
    p.configure(True); p.configure(False)
    with pytest.raises(ValueError):
        store.put("journal", "one", {"title": "Private"})
    assert not PrivateStore(p.path, "Alice").list("journal")
    with pytest.raises(ValueError):
        with outbound_context(p, epoch, "cloud"): cloud_allowed("paired-token")


def test_private_activity_cannot_be_queued_or_logged(tmp_path):
    from src.core.anime_sync import AnimeSyncQueue
    from src.core.notifications import NotificationCenter
    from src.logger import SafeFormatter
    p = policy(tmp_path); p.configure(True)
    store = PrivateStore(p.path, "Alice")
    assert not AnimeSyncQueue(p.path, "Alice").enqueue(20, 2, 12, "Secret", 100, 90)
    with pytest.raises(ValueError): store.put("journal", "one", {"title": "Secret"}, enqueue={"progress": 2})
    assert NotificationCenter(store).add("recaps", "one", "Secret") is None
    log = logging.LogRecord("anipresence", logging.INFO, "", 1, "Secret title %s", ("episode",), None)
    assert "Secret" not in SafeFormatter().format(log)


def test_real_v3_schema_migrates_without_losing_sessions(tmp_path):
    import sqlite3
    from src.core.private_store import account_key
    path = tmp_path / "private.sqlite3"
    from legacy_data import LegacyStore
    LegacyStore(path, "Alice")
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE reading_sessions")
        db.execute("""CREATE TABLE reading_sessions (
            owner TEXT, session TEXT, media TEXT, chapter TEXT, volume TEXT, started REAL,
            ended REAL, seconds REAL, completed INTEGER, provenance TEXT, PRIMARY KEY(owner,session))""")
        db.execute("INSERT INTO reading_sessions VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (account_key("Alice"), "old", "anilist:MANGA:12", "1", "", 100, 110, 10, 1, "manual"))
        db.execute("PRAGMA user_version=3")
    store = PrivateStore(path, "Alice")
    from src.core.migrations.reading_v1 import recover_legacy
    recovered = tmp_path / "recovered.sqlite3"
    recover_legacy(path, tmp_path / "legacy/reading-v1.sqlite3", recovered)
    with sqlite3.connect(recovered) as db:
        db.row_factory = sqlite3.Row
        row = dict(db.execute("SELECT * FROM reading_sessions").fetchone())
    assert row["session"] == "old" and row["seconds"] == 10
    assert "history_visible" not in row and "statistics_visible" not in row


def test_restart_marker_contains_no_media_and_guards_first_session(tmp_path):
    p = policy(tmp_path)
    p.configure(True, duration="application")
    restarted = Privacy(p.cfg, p.path, "Alice")
    assert not restarted.active() and restarted.profile()["resume_guard"]
    assert set(restarted.profile()) == {"enabled", "rules", "duration", "expires", "resume_guard"}
    restarted.consume_resume_guard()
    assert not restarted.profile()["resume_guard"]


def test_controller_splits_anime_time_and_blocks_private_completion(tmp_path, monkeypatch):
    from src.core.controller import Controller
    from src.ui.bridge import UiBridge
    from src.browser.detectors import Detection, VideoState
    from src.anime.anilist import Media
    monkeypatch.setattr("src.core.controller.APP_DIR", tmp_path)
    cfg = ConfigManager(str(tmp_path / "config.json")); cfg.set(rpc_enabled=False)
    ctrl = Controller(cfg, UiBridge())
    media = Media(20, title_english="Example", episodes=12)
    clock = [0]
    monkeypatch.setattr("src.core.controller.time.monotonic", lambda: clock[0])
    def sample(at, episode=1):
        clock[0] += 10
        detection = Detection("Test", "https://example.com/watch", cleaned_title="Example", episode=episode,
                              video=VideoState(True, at, 100, False, ready_state=3))
        ctrl._record_session(detection, media, 100)
    sample(0); sample(10)
    before = sum(ctrl.watchlog.days().values())
    ctrl.set_incognito(True)
    sample(20); sample(30); sample(40)
    assert sum(ctrl.watchlog.days().values()) == before
    ctrl.set_incognito(False)
    sample(50); sample(60)
    assert sum(ctrl.watchlog.days().values()) == before+10
    assert ctrl._current.key in ctrl._private_sync_keys
    sample(0, episode=2)
    assert ctrl._current.key not in ctrl._private_sync_keys
    ctrl.artwork.close()


@pytest.mark.parametrize("transition", ["enter", "exit", "account"])
def test_detection_lookup_crossing_boundary_is_discarded(tmp_path, monkeypatch, transition):
    from src.core.controller import Controller
    from src.ui.bridge import UiBridge
    from src.browser.detectors import Detection
    from src.anime.anilist import Media
    monkeypatch.setattr("src.core.controller.APP_DIR", tmp_path)
    cfg = ConfigManager(str(tmp_path / "config.json")); cfg.set(rpc_enabled=False)
    ctrl = Controller(cfg, UiBridge())
    try:
        if transition == "exit":
            ctrl.set_incognito(True)
        generation, epoch = ctrl._account_generation, ctrl.privacy.epoch
        if transition == "account":
            ctrl.switch_anilist_account("Bob")
        else:
            ctrl.set_incognito(transition == "enter")
        detection = Detection("Test", "https://example.com/watch", cleaned_title="Stale", episode=1)
        assert ctrl._record_session(detection, Media(20, title_english="Stale"), 100,
                                    generation, epoch) is None
        assert ctrl._current is None
        assert not ctrl.recent.items()
        assert not ctrl.watchlog.days()
    finally:
        ctrl.artwork.close()
