from src.anime.smart_search import interpret


def test_visible_deterministic_interpretation():
    parsed = interpret("find short completed fantasy anime from 2020 rated 8+ without horror")
    assert parsed.filters["genre"] == "Fantasy"
    assert parsed.filters["exclude_genres"] == ["Horror"]
    assert parsed.filters["episodes_max"] == 12
    assert parsed.filters["status"] == "FINISHED"
    assert parsed.filters["year"] == 2020 and parsed.filters["score"] == 79
    assert parsed.remainder == ""
    assert any("12 episodes" in label for label in parsed.labels)


def test_uninterpreted_terms_stay_visible_in_anime_search():
    parsed = interpret("ongoing manhwa under 50 chapters Tower")
    assert parsed.filters["media_type"] == "ANIME"
    assert "country" not in parsed.filters and "chapters_max" not in parsed.filters
    assert parsed.filters["search"] == "manhwa under 50 chapters Tower"
