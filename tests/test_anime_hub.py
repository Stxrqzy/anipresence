import pytest
from src.core.anime_hub import snapshot, save_soundtrack, soundtrack_key
from src.core.media import MediaKey
from src.core.private_store import PrivateStore
from src.core.timeline import Timeline


def test_radar_taste_universe_and_achievements_only_use_eligible_account_data(tmp_path):
    store = PrivateStore(tmp_path / "private.sqlite3", "Alice")
    media = MediaKey("ANIME", 1)
    timeline = Timeline(store)
    timeline.record(media, "1", 10, (0, 9, 9))
    for kind in ("episode", "arc"):
        store.put("reactions", f"{media.key}:{kind}:1",
                  dict(media=media.key, kind=kind, unit="1", rating=10, favorite=True))
    before = store.list("reactions")
    rows = [{"anilist_id": 1, "title": "A", "genres": ["Mystery"], "status": "CURRENT",
             "next_airing_episode": 2, "next_airing_at": 1100},
            {"anilist_id": 2, "title": "B", "genres": ["Mystery"]},
            {"anilist_id": 3, "title": "Private", "genres": ["Mystery"], "is_adult": True},
            {"anilist_id": 4, "title": "Other", "genres": ["Mystery"], "media_type": "MANGA"}]
    result = snapshot(store, rows, {}, now=1000)
    assert result["universe"] == [("Genre", "Mystery", [1, 2])]
    assert result["radar"] == [dict(title="A", media=1, episode=2, at=1100, provider="AniList",
                                    source="https://anilist.co/anime/1")]
    assert result["dna"] == [("Mystery", .8)] and not result["achievements"]
    assert "reactions" not in result
    store.put("workspace", "achievements", {"enabled": True})
    assert snapshot(store, rows, {})["achievements"][0][1] == 1
    assert not snapshot(PrivateStore(store.path, "Bob"), rows, {})["achievements"]
    assert store.list("reactions") == before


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
