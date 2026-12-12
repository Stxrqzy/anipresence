"""Direct AniList transport and cloud-snapshot failure boundaries."""
import pytest
from src.anime import companion
from src.ui import companion as panel


def test_handoff_preserves_special_labels_and_rejects_cross_account_or_extra_fields():
    from src.core.continuity import position, validate_response
    point = position("anilist:ANIME:7", "12.50", 24.5, 1400)
    result = dict(account="Alice", position=point, version=0)
    assert validate_response(result, "alice")["position"] == point
    with pytest.raises(ValueError):
        validate_response(result, "Bob")
    for extra in (dict(url="private"), dict(timestamp=float("nan")), dict(duration=24),
                  dict(media="anilist:MANGA:7"), dict(unit="user/private")):
        with pytest.raises(ValueError):
            validate_response(dict(result, position=dict(point, **extra)), "Alice")


def test_viewer_rejects_another_accounts_credential(monkeypatch):
    monkeypatch.setattr(companion, "query", lambda *args: {"Viewer": {"id": 7, "name": "Bob"}})
    with pytest.raises(ValueError, match="another account"):
        companion.viewer("private-token", "Alice")


def test_direct_library_keeps_metadata_and_deduplicates_custom_lists(monkeypatch):
    entry = {"status": "CURRENT", "progress": 4, "score": 85, "media": {
        "id": 7, "title": {"romaji": "Example"}, "genres": ["Drama"], "episodes": 12,
        "trailer": {"site": "youtube", "id": "abc-123"}, "nextAiringEpisode": {"episode": 5, "airingAt": 123},
    }}
    monkeypatch.setattr(companion, "query", lambda *args: {"MediaListCollection": {"lists": [
        {"entries": [entry]}, {"entries": [entry]},
    ]}})
    result = companion.library("private-token", 3)
    assert len(result) == 1
    assert result[0]["progress"] == 4
    assert result[0]["next_episode"] == 5
    assert result[0]["trailer_url"] == "https://www.youtube.com/watch?v=abc-123"


def test_direct_library_rejects_non_anime_metadata(monkeypatch):
    monkeypatch.setattr(companion, "query", lambda *args: {"MediaListCollection": {"lists": [
        {"entries": [{"media": {"id": 7, "type": "MANGA", "title": {"romaji": "Legacy"}}}]}]}})
    with pytest.raises(ValueError, match="anime"):
        companion.library("private-token", 3)


def test_failed_direct_read_releases_lease_without_publishing_empty_snapshot(monkeypatch):
    calls = []
    def request(base, path, token, data=None):
        calls.append(path)
        return {"credentials": {"token": "private-token", "account": "Alice", "user_id": 3},
                "sync/begin": {"lease": "lease"}, "sync/release": {}}[path]
    monkeypatch.setattr(panel, "companion_request", request)
    monkeypatch.setattr(panel, "viewer", lambda *args: {"id": 3})
    def fail(*args):
        raise ValueError("AniList is offline")
    monkeypatch.setattr(panel, "library", fail)
    with pytest.raises(ValueError, match="offline"):
        panel.refresh_cloud_library({"url": "https://example.workers.dev", "token": "session-token"})
    assert calls == ["credentials", "sync/begin", "sync/release"]
