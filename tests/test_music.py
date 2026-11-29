import pytest
from src.anime import music


def test_music_requires_explicit_id_and_retains_sources_and_unknowns(monkeypatch):
    row = {"slug": "example", "siteUrl": "https://animethemes.moe/anime/example",
           "title": {"romaji": "Example"}, "resourcesV2": [{"site": "ANILIST", "externalId": 20}],
           "themes": [{"type": "OP", "sequence": 1, "song": {"title": {"romaji": "Song"},
                       "resourcesV2": [{"site": "SPOTIFY", "link": "https://open.spotify.com/track/exact"},
                                       {"site": "Bad", "link": "javascript:alert(1)"}]}, "entries": []}]}
    monkeypatch.setattr(music, "_query", lambda q, v: {"anime": row, "filterAnimeByExternalSite": [row]})
    assert music.editions(20)["editions"][0]["slug"] == "example"
    assert music.editions(21)["editions"] == []
    result = music.themes(20, "example")["themes"][0]
    assert result["episodes"] == [] and result["credits"] == []
    assert result["links"] == [{"site": "SPOTIFY", "url": "https://open.spotify.com/track/exact"}]
    with pytest.raises(ValueError, match="mapping"):
        music.themes(21, "example")
