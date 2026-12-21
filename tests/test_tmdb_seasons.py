"""AniList and TMDB often disagree about where a new TV season starts."""
import json
import time
from datetime import date, timedelta

import pytest

from src.anime.details import release_stills
from src.anime.tmdb import TMDBClient
from src.anime.tmdb_seasons import episode_position
from src.core.artwork import ArtworkService


def release(title, premiere, count=12):
    day = date.fromisoformat(premiere)
    return dict(anilist_id=333, title=title, format="TV", episodes=count, episode=1,
                start_date=dict(year=day.year, month=day.month, day=day.day),
                season_year=day.year, cover="release.jpg", banner_url="wide.jpg")


def season(number, premiere, count):
    return dict(season_number=number, air_date=premiere, episode_count=count, poster_path=f"/season{number}.jpg")


def run(first, premiere, count):
    start = date.fromisoformat(premiere)
    return [dict(episode_number=first+i, name=f"Name {first+i}", overview=f"Plot {first+i}",
                 air_date=(start+timedelta(weeks=i)).isoformat(), still_path=f"/still{first+i}.jpg")
            for i in range(count)]


def catalogue(monkeypatch, seasons, episodes, parent="Example"):
    calls = []

    def get(self, path, **params):
        calls.append(path)
        if path == "/search/tv":
            if params["query"] != parent:
                return {"results": []}
            return {"results": [dict(id=72, name=parent, genre_ids=[16], first_air_date="2020-01-01",
                                     poster_path="/series.jpg", backdrop_path="/series-wide.jpg")]}
        if path == "/tv/72":
            return {"seasons": [season(0, "2019-01-01", 9), *reversed(seasons)]}
        if path == "/tv/72/images":
            return {"logos": []}
        if path.startswith("/tv/72/season/"):
            return {"episodes": list(reversed(episodes[int(path.split("/")[-1])]))}
        pytest.fail(f"Unexpected request {path}")

    monkeypatch.setattr(TMDBClient, "get", get)
    return TMDBClient("test"), calls


@pytest.mark.parametrize("title", ["Example Season 2 -Subtitle-", "Example 2nd Season", "Example: The Return",
                                   "Example S2", "Example Part 2", "Example 2nd Cour"])
def test_merged_seasons_translate_all_episode_fields(monkeypatch, title):
    episodes = run(1, "2020-01-01", 13) + run(14, "2023-07-06", 12)
    client, calls = catalogue(monkeypatch, [season(1, "2020-01-01", 25)], {1: episodes})
    show = client.match(release(title, "2023-07-07"))
    assert show["title_english"] == title
    assert not show["poster"] and not show["backdrop"] and not client.logo(show)
    assert client.episode(show, 1) == dict(episode_title="Name 14", episode_description="Plot 14",
                                          episode_art=client.image("/still14.jpg"), episode_air_date="2023-07-06")
    assert client.episode(show, 12)["episode_title"] == "Name 25"
    assert client.episode(show, 13) == {}
    assert "/tv/72/season/2" not in calls


def test_split_cour_with_same_year_and_simultaneous_premiere(monkeypatch):
    rows = run(1, "2025-01-01", 12) + run(13, "2025-10-03", 12)
    rows[13]["air_date"] = rows[12]["air_date"]
    client, _ = catalogue(monkeypatch, [season(1, "2020-01-01", 24), season(3, "2025-01-01", 24)], {3: rows})
    entry = release("Example Season 3 Part 2", "2025-10-03")
    show = client.match(entry)
    assert episode_position(show, 1) == (3, 13)
    assert client.episode(show, 2)["episode_title"] == "Name 14"
    assert client.match(dict(entry, start_date={})) == {}
    assert episode_position(client.match(dict(entry, start_date={}, season="FALL")), 1) == (3, 13)


def test_same_year_releases_choose_by_premiere_and_keep_season_poster(monkeypatch):
    seasons = [season(1, "2020-01-01", 24), season(3, "2023-04-02", 12), season(4, "2023-10-01", 12)]
    client, calls = catalogue(monkeypatch, seasons, {4: run(37, "2023-10-01", 12)})
    entry = release("Example: Second Arc", "2023-10-01")
    show = client.match(entry)
    assert show["season"] == 4 and show["poster"].endswith("/season4.jpg") and not show["backdrop"]
    assert client.episode(show, 1)["episode_title"] == "Name 37"
    assert client.match(dict(entry, start_date={})) == {}
    assert "/tv/72/season/1" not in calls


def test_release_spans_multiple_tmdb_seasons_and_stops_at_its_own_end(monkeypatch):
    seasons = [season(1, "2020-01-01", 24), season(5, "2024-04-01", 35), season(6, "2024-12-02", 26),
               season(7, "2026-10-02", 40)]
    client, _ = catalogue(monkeypatch, seasons, {6: run(1, "2024-12-02", 26)})
    show = client.match(release("Example Series 2", "2024-04-01", 61))
    assert episode_position(show, 35) == (5, 35)
    assert client.episode(show, 36)["episode_air_date"] == "2024-12-02"
    assert episode_position(show, 61) == (6, 26)
    assert client.episode(show, 62) == {}


def test_missing_continuation_does_not_reuse_the_original_run(monkeypatch):
    client, _ = catalogue(monkeypatch, [season(1, "2020-01-01", 12)], {1: run(1, "2020-01-01", 12)})
    assert not client.match(release("Example Season 2", "2026-10-01"))
    assert not client.match(dict(title="Example Part 2", format="TV"))
    assert not client.match(dict(title="Example: The Finale", format="TV"))


def test_legacy_year_only_history_recovers_merged_season(monkeypatch):
    client, _ = catalogue(monkeypatch, [season(1, "2020-01-01", 24)],
                          {1: run(1, "2020-01-01", 12) + run(13, "2025-04-07", 12)})
    show = client.match(dict(title="Example Season 2", season_year=2025))
    assert client.episode(show, 1)["episode_title"] == "Name 13"


def test_undated_season_uses_episode_dates_for_roman_numeral_sequel(monkeypatch):
    client, _ = catalogue(monkeypatch, [season(1, None, 24)],
                          {1: run(1, "2020-01-01", 12) + run(13, "2025-04-07", 12)})
    show = client.match(release("Example II", "2025-04-07"))
    assert client.episode(show, 1)["episode_title"] == "Name 13"
    assert client.episode(show, 1.5) == {}


def test_movie_with_part_number_is_searched_by_its_full_name(monkeypatch):
    client = TMDBClient("test")
    title = "Example: The Movie Part 2"
    def get(path, **params):
        assert path == "/search/movie" and params["query"] == title
        return dict(results=[dict(id=73, genre_ids=[16], title=title, poster_path="/film.jpg")])
    monkeypatch.setattr(client, "get", get)
    assert client.match(dict(title=title, format="MOVIE"))["poster"].endswith("/film.jpg")


def test_absolute_run_crossing_into_a_longer_locally_numbered_season(monkeypatch):
    client, _ = catalogue(monkeypatch, [season(1, "2020-01-01", 12), season(2, "2021-01-01", 24)],
                          {2: run(1, "2021-01-01", 24)})
    show = client.match(release("Example", "2020-01-01", 36))
    assert client.episode(show, 13)["episode_title"] == "Name 1"


def test_legacy_cache_and_sparse_history_are_replaced_together(monkeypatch, tmp_path):
    from test_tmdb import drain
    monkeypatch.setattr("src.core.artwork.threading.Thread", lambda **kwargs: type("Worker", (), {"start": lambda _: None})())
    client, _ = catalogue(monkeypatch, [season(1, "2020-01-01", 24)],
                          {1: run(1, "2020-01-01", 12) + run(13, "2025-04-07", 12)})
    stamp = time.time()
    cache = {"anime:333": dict(at=stamp, value=dict(tmdb_kind="tv", seasons=[season(1, "2020-01-01", 24)])),
             "anime:333:episode:1": dict(at=stamp, value=dict(episode_title="Wrong premiere")),
             "mal:anime:333": dict(at=stamp, value=dict(poster="other.jpg"))}
    (tmp_path/"tmdb.json").write_text(json.dumps(dict(version=3, entries=cache)))
    service = ArtworkService(tmp_path, lambda: None)
    service.configure("token")
    assert set(service.cache) == {"mal:anime:333"}
    entry = release("Example Season 2", "2025-04-07")
    old = dict(entry, title="Example", episode_title="Wrong premiere", episode_art=client.image("/wrong.jpg"),
               backdrop=client.image("/wrong.jpg"), title_logo=client.image("/wrong.png"))
    for field in ("start_date", "season_year", "episodes", "banner_url"):
        old.pop(field)
    waiting = service.enrich(old, episode=True, images=())
    assert not any(waiting.get(k) for k in ("episode_title", "episode_art", "title_logo", "backdrop"))
    drain(service)
    assert service.enrich(old, episode=True, images=())["episode_title"] == "Name 1"
    assert "episode_title" not in service.enrich(entry, episode=True, images=())
    drain(service)
    restored = ArtworkService(tmp_path, lambda: None)
    restored.configure("token")
    corrected = restored.enrich(old, episode=True, images=())
    assert corrected["episode_title"] == "Name 13" and corrected["banner_url"] == "wide.jpg"
    assert corrected["cover"] == "release.jpg" and restored.jobs.empty()


def test_streaming_fallback_rejects_repeated_first_run_and_maps_absolute_numbers():
    source = dict(episodes=12, streamingEpisodes=[dict(title="Episode 1 - First run", thumbnail="https://old")])
    assert release_stills(source)[1]["episode_title"] == "First run"
    source["relations"] = dict(edges=[dict(relationType="PREQUEL", node=dict(type="ANIME", format="TV", episodes=12))])
    assert release_stills(source) == {}
    source["streamingEpisodes"] = [dict(title="Episode 13 - Return", thumbnail="https://new")]
    assert release_stills(source) == {1: dict(episode_title="Return", episode_art="https://new")}
    source["streamingEpisodes"].append(dict(title="Episode 40 - Unrelated"))
    assert release_stills(source) == {}


def test_release_date_survives_library_cache_and_history_merge():
    from dataclasses import asdict
    from src.anime.anilist import Media
    from src.core.controller import Controller
    from src.core.history import combined_history

    start = dict(year=2025, month=10, day=3)
    media = Media.from_dict(dict(id=333, title=dict(english="Example Season 3 Part 2"), seasonYear=2025,
                                 startDate=start, episodes=12, format="TV", bannerImage="wide.jpg"))
    cached = Media.from_dict(asdict(media))
    sections = Controller._build_library_sections([dict(media=cached, status="CURRENT")])
    local = [dict(title="Example", anilist_id=333, episode=1, last_watched=100)]
    row, = combined_history(local, {}, sections["Watching"])
    assert row["start_date"] == start and row["episodes"] == 12
    assert row["banner_url"] == "wide.jpg" and row["format"] == "TV"
