import pytest
from src.config import Config, ConfigManager
from src.core.private_store import PrivateStore, RevisionConflict
from src.core.bookmarks import Bookmarks
from src.core.journal import Journal
from src.core.media import MediaKey
from src.core.spoilers import SpoilerPolicy, set_level
from src.core.presence import build_presence
from src.core.player_commands import PlayerCommands


def test_independent_bookmarks_migration_exact_units_and_revision(tmp_path):
    store = PrivateStore(tmp_path / "p.db", "Alice")
    journal = Journal(store.path, "Alice")
    journal.save(MediaKey("ANIME", 1), "3", "Original journal", [], bookmark=42)
    service = Bookmarks(store)
    assert len(service.records()) == 1
    assert Bookmarks(store).records() == service.records()
    body = {"media": "anilist:MANGA:1", "title": "Book", "unit": "12.50", "page": "Extra 2",
            "volume": "Special A", "note": "Private note", "tags": ["favorite"], "url": "https://reader.example/ch/12.50"}
    one, two = service.save(body), service.save(body)
    assert one["identity"] != two["identity"]
    assert len(service.records(media="anilist:MANGA:1")) == 2
    edited = service.save(dict(body, note="Changed"), one["identity"], one["revision"])
    assert edited["revision"] == 2 and edited["body"]["unit"] == "12.50"
    with pytest.raises(RevisionConflict):
        service.save(body, one["identity"], 1)
    assert journal.get(MediaKey("ANIME", 1), "3")["body"]["note"] == "Original journal"
    assert not Bookmarks(PrivateStore(store.path, "Bob")).records()
    assert not store.pending(now=1e30)
    assert not store.sessions()


def test_bookmark_timestamp_url_validation_and_no_private_body_search(tmp_path):
    service = Bookmarks(PrivateStore(tmp_path / "p.db", "Alice"))
    body = {"media": "anilist:ANIME:1", "title": "Show", "unit": "5", "note": "Secret ending", "timestamp": 32.5}
    service.save(body)
    assert not service.records(query="Secret ending")
    assert len(service.records(query="Show")) == 1
    for bad in ({"timestamp": float("nan")}, {"url": "javascript:alert(1)"},
                {"url": "https://user:pass@example.com"}, {"media": "anilist:MANGA:1"}):
        with pytest.raises(ValueError):
            service.save(dict(body, **bad))


def test_spoiler_policy_account_isolation_progress_unknown_and_reveal(tmp_path):
    cfg = ConfigManager(tmp_path / "cfg.json")
    set_level(cfg, "Alice", "standard"); set_level(cfg, "Bob", "strict")
    alice, bob = SpoilerPolicy(cfg.data, "ALICE"), SpoilerPolicy(cfg.data, "Bob")
    entry = {"episode": 3, "progress": 2, "episode_title": "Secret"}
    assert "episode_title" not in alice.sanitize(entry)
    assert alice.sanitize(dict(entry, episode=2))["episode_title"] == "Secret"
    assert "episode_title" not in bob.sanitize(dict(entry, episode=2))
    assert bob.sanitize(entry, revealed=True)["episode_title"] == "Secret"
    assert not SpoilerPolicy(cfg.data, "Carol").hides("episode_title", entry)
    assert alice.hides("episode_title", {"chapter": "Special A", "progress": 30})
    assert bob.hides("bookmark", annotated=False)
    assert not alice.hides("bookmark", annotated=False)


def test_strict_presence_overrides_custom_templates_without_mutating_data():
    cfg = Config(spoiler_protection=True)
    from src.core.private_store import account_key
    cfg.spoiler_profiles = {account_key(""): "strict"}
    cfg.presence_design = {"enabled": True, "profiles": {"watching": {"details": "{episode_name}", "state": "{episode}"}}}
    data = {"title": "Show", "episode": 3, "episode_title": "Secret", "current_time": 50, "duration": 1200,
            "url": "https://watch.example/3", "cover_url": "https://image.example/episode.jpg"}
    payload = build_presence(data, cfg)
    assert payload["details"] == "Show" and "Secret" not in repr(payload)
    assert not payload["large_image"] and not payload["start"] and not payload["buttons"]
    assert data["episode_title"] == "Secret"


def test_desktop_player_commands_expiry_account_document_and_at_most_once(monkeypatch):
    clock = [100]
    monkeypatch.setattr("src.core.player_commands.time.monotonic", lambda: clock[0])
    service = PlayerCommands()
    binding = (1, 20, 3)
    target = {"tab": "1", "url": "https://show.example/3", "document": "top-one",
              "playerDocument": "video-one", "playerURL": "https://video.example"}
    identity = service.submit(binding, target, "seekTo", 42, 1200)
    assert len(service.pending(binding, [target])) == 1
    assert not service.pending((2, 20, 3), [target])
    with pytest.raises(ValueError):
        service.confirm(identity, binding, [dict(target, document="top-two")])
    assert service.confirm(identity, binding, [target])["status"] == "ready"
    assert not service.pending(binding, [target])
    with pytest.raises(ValueError):
        service.confirm(identity, binding, [target])
    assert service.finish(identity, "done")["status"] == "done"
    assert service.finish(identity, "error")["status"] == "done"
    pending = service.submit(binding, target, "togglePause")
    clock[0] += 16
    assert service.result(pending)["status"] == "error"
    assert not service.pending(binding, [target])
