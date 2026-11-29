from datetime import date
from src.core.insights import build_insights


def test_combined_analytics_preserves_provenance_and_undated_boundaries():
    anime = {"days": {"2026-01-01": 120},
             "titles": [{"title": "Anime", "media_id": 1, "seconds": 500, "days": {"2026-01-01": 120},
                         "estimated_days": {"2026-01-01": 30}, "genres": ["Drama"]}],
             "episodes": {(1, 1): "2026-01-01"}}
    reading = {"days": {"2026-01-01": 60}, "titles": {"anilist:MANGA:1": 60}, "completed_chapters": 1}
    entries = [{"anilist_id": 1, "title": "Manga", "genres": ["Comedy"]}]
    result = build_insights(anime, reading, entries, date(2026, 1, 1), date(2026, 1, 31))
    assert result["totals"] == {"anime_measured": 90, "anime_estimated": 30, "reading_measured": 60, "undated": 0}
    assert len(result["titles"]) == 2
    result = build_insights(anime, reading, entries, date(2026, 1, 1), date(2026, 1, 31), all_time=True)
    assert result["totals"]["undated"] == 380
    result = build_insights(anime, reading, entries, date(2026, 1, 1), date(2026, 1, 31), mode="Reading")
    assert result["unique_dated_episodes"] == 0
    assert result["totals"]["anime_measured"] == 0


def test_wrapped_export_has_independent_canvas():
    from src.ui.insights import wrapped_image, activity_image
    result = build_insights({}, {"days": {}, "titles": {}, "completed_chapters": 0}, [],
                            date(2026, 1, 1), date(2026, 1, 31))
    image = wrapped_image(result)
    assert (image.width(), image.height()) == (1920, 1080)
    assert not image.isNull()
    image = activity_image(result, 3840, 2160)
    assert (image.width(), image.height()) == (3840, 2160)
