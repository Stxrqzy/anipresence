from src.anime.taste import profile, rank_candidates
from src.anime import browse


def test_taste_uses_ratings_drops_and_explicit_feedback():
    library = [
        {"anilist_id": 1, "status": "COMPLETED", "score": 100, "genres": ["Fantasy"]},
        {"anilist_id": 2, "status": "DROPPED", "score": 90, "genres": ["Drama"]},
    ]
    preferences = {"favorite_genres": ["Adventure"], "avoid_genres": ["Horror"],
                   "feedback": {"6": {"vote": "hide", "genres": ["Drama"]}}}
    candidates = [{"anilist_id": i, "genres": [genre], "mean_score": 80}
                  for i, genre in [(1, "Fantasy"), (3, "Fantasy"), (4, "Drama"), (5, "Horror"), (6, "Drama")]]
    rows = rank_candidates(candidates, library, preferences)
    assert [row["anilist_id"] for row in rows] == [3, 4]
    assert "Fantasy" in rows[0]["suggestion_reason"]
    assert profile(library)["Drama"] < 0
    assert "affinity" not in candidates[0]


def test_cold_start_uses_preferences_and_popular_candidates(monkeypatch):
    monkeypatch.setattr(browse, "catalogue", lambda *args: {
        "entries": [{"anilist_id": 3, "genres": ["Fantasy"]},
                    {"anilist_id": 4, "genres": ["Drama"]}], "hasNextPage": True})
    result = browse.recommendations([], preferences={"favorite_genres": ["Fantasy"]})
    assert result["entries"][0]["anilist_id"] == 3
    assert not result["hasNextPage"]


def test_airing_schedule_filters_adult_and_retains_time_and_episode(monkeypatch):
    browse._query_cache.clear()
    class Client:
        def __init__(self):
            self._session = type("Session", (), {"close": lambda _: None})()
        def _query(self, query, variables):
            assert variables == {"start": 10, "end": 20, "page": 1}
            return {"Page": {"pageInfo": {"hasNextPage": False}, "airingSchedules": [
                {"episode": 4, "airingAt": 15, "media": {"id": 7, "title": {"english": "Show"}}},
                {"episode": 2, "airingAt": 16, "media": {"id": 8, "isAdult": True}},
            ]}}
    monkeypatch.setattr(browse, "AniListClient", Client)
    result = browse.airing_schedule(10, 20)
    assert len(result["entries"]) == 1
    assert result["entries"][0]["airing_at"] == 15
    assert result["entries"][0]["next_episode"] == 4
    assert len(browse.airing_schedule(10, 20, hide_adult=False)["entries"]) == 2
    browse._query_cache.clear()
