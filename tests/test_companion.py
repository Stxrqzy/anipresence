"""Direct AniList transport and cloud-snapshot failure boundaries."""
import pytest
from src.anime import companion
from src.ui import companion as panel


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
