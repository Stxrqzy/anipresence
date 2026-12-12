import pytest
from src.core.anime_hub import snapshot, save_soundtrack, soundtrack_key
from src.core.media import MediaKey
from src.core.private_store import PrivateStore, RevisionConflict
from src.core.timeline import Timeline, segments


def test_radar_taste_universe_and_achievements_only_use_eligible_account_data(tmp_path):
    store = PrivateStore(tmp_path / "private.sqlite3", "Alice")
    media = MediaKey("ANIME", 1)
    timeline = Timeline(store)
    timeline.record(media, "1", 10, (0, 9, 9))
    timeline.react(media, "episode", "1", 10, True, 0)
    timeline.react(media, "arc", "1", 7, False, 0)
    with pytest.raises(RevisionConflict):
        timeline.react(media, "episode", "1", 2, False, 0)
    rows = [{"anilist_id": 1, "title": "A", "genres": ["Mystery"], "next_airing_episode": 2, "next_airing_at": 1100},
            {"anilist_id": 2, "title": "B", "genres": ["Mystery"]},
            {"anilist_id": 3, "title": "Private", "genres": ["Mystery"], "is_adult": True},
            {"anilist_id": 4, "title": "Other", "genres": ["Mystery"], "media_type": "MANGA"}]
    result = snapshot(store, rows, {}, now=1000)
    assert result["universe"] == [("Genre", "Mystery", [1, 2])]
    assert result["radar"] == [dict(title="A", media=1, episode=2, at=1100, provider="AniList",
                                    source="https://anilist.co/anime/1")]
    assert result["dna"] == [("Mystery", 2.4)] and not result["achievements"]
    assert len(result["reactions"]) == 2
    store.put("workspace", "achievements", {"enabled": True})
    assert snapshot(store, rows, {})["achievements"][0][1] == 1
    assert not snapshot(PrivateStore(store.path, "Bob"), rows, {})["reactions"]


def test_soundtracks_are_source_bound_and_private(tmp_path):
    store = PrivateStore(tmp_path / "private.sqlite3", "Alice")
    theme = dict(title="Track", source="https://animethemes.moe/anime/example", type="OP",
                 sequence=1, adult=False, spoiler=True)
    identity = save_soundtrack(store, 1, theme, "Running")
    assert save_soundtrack(store, 1, theme, "Running") == identity
    assert len(store.list("soundtracks")) == 1
    assert soundtrack_key(store.get("soundtracks", identity)["body"]) == identity
    with pytest.raises(ValueError):
        save_soundtrack(store, 1, dict(theme, source="https://example.com"), "Running")
    assert not snapshot(PrivateStore(store.path, "Bob"), [], {}, hide_adult=False)["music"]


def test_timeline_gaps_keep_bookmark_and_provider_information_distinct():
    body = {"intervals": [[5, 10], [15, 30]], "duration": 35}
    rows = segments(body, [{"timestamp": 6}], [{"start": 12, "end": 16, "duration": 35, "category": "op"}])
    assert rows == [(0, 5, "Unwatched"), (5, 10, "Watched"), (6, 6, "Scene bookmark"),
                    (10, 15, "Unwatched"), (12, 16, "AniSkip · op"), (15, 30, "Watched"), (30, 35, "Unwatched")]
