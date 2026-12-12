from datetime import date
from src.core.insights import build_insights


def test_anime_analytics_preserves_provenance_and_undated_boundaries():
    anime = {"days": {"2026-01-01": 120},
             "titles": [{"title": "Anime", "media_id": 1, "seconds": 500, "days": {"2026-01-01": 120},
                         "estimated_days": {"2026-01-01": 30}, "genres": ["Drama"]}],
             "episodes": {(1, 1): "2026-01-01"}}
    result = build_insights(anime, date(2026, 1, 1), date(2026, 1, 31))
    assert result["totals"] == {"anime_measured": 90, "anime_estimated": 30, "undated": 0}
    assert len(result["titles"]) == 1
    assert result["schema"] == 2 and result["mode"] == "Anime"
    assert result["unique_dated_episodes"] == 1
    assert result["genres"] == {"Drama": 90}
    result = build_insights(anime, date(2026, 1, 1), date(2026, 1, 31), all_time=True)
    assert result["totals"]["undated"] == 380
    result = build_insights(anime, date(2026, 2, 1), date(2026, 2, 28))
    assert result["unique_dated_episodes"] == 0
    assert result["totals"]["anime_measured"] == 0


def test_wrapped_export_has_independent_canvas():
    from src.ui.insights import wrapped_image, activity_image
    result = build_insights({}, date(2026, 1, 1), date(2026, 1, 31))
    image = wrapped_image(result)
    assert (image.width(), image.height()) == (1920, 1080)
    assert not image.isNull()
    image = activity_image(result, 3840, 2160)
    assert (image.width(), image.height()) == (3840, 2160)


def test_exports_preserve_anime_sources(tmp_path):
    import csv
    import json
    from src.core.insights import export_insights
    snapshot = build_insights({"days": {"2026-01-01": 60}}, date(2026, 1, 1), date(2026, 1, 31))
    export_insights(snapshot, tmp_path / "activity.json", "JSON")
    assert json.loads((tmp_path / "activity.json").read_text()) == snapshot
    export_insights(snapshot, tmp_path / "activity.csv", "CSV")
    with (tmp_path / "activity.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows == [{"date": "2026-01-01", "anime_measured_seconds": "60.0",
                     "anime_estimated_seconds": "0.0"}]
