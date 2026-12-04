"""Deterministic TMDB fixtures; these are never bundled as production metadata."""
import copy
import time
import pytest
import requests
from src.anime.tmdb import TMDBClient
from src.anime.tmdb_arcs import TMDBArcProvider, episode_index
from src.core.arcs import ArcService, progress
from src.core.artwork import ArtworkService
from src.config import Config


def fixture_data():
    entry = {"anilist_id": 11061, "title": "Example Anime", "episodes": 6, "season_year": 2011}
    show = {"tmdb_id": 42, "tmdb_kind": "tv"}
    seasons, episodes = [], []
    for season in (1, 2):
        seasons.append({"season_number": season, "episode_count": 3, "air_date": f"{2010+season}-01-01",
                        "poster_path": f"/season-{season}.jpg"})
        for number in (1, 2, 3):
            episodes.append({"id": season*1000+number, "show_id": 42, "season_number": season,
                "episode_number": number, "name": f"Episode {season}/{number}", "still_path": "/still.jpg",
                "air_date": f"{2010+season}-01-0{number}", "overview": "An episode."})
    def group(identity, name, order, ids):
        return {"id": identity, "name": name, "order": order, "description": "Provider description.",
                "episodes": [dict(next(e for e in episodes if e["id"] == ep), order=i) for i, ep in enumerate(ids)]}
    collection = {"id": "collection", "type": 5, "name": "Story Arcs", "groups": [
        group("a", "First Arc", 0, [1001, 1003, 2001]),
        group("b", "Second Arc", 1, [1002, 2002, 2003])]}
    responses = {"/tv/42": {"id": 42, "name": "Example Anime", "first_air_date": "2011-01-01",
                              "genres": [{"id": 16}], "seasons": seasons},
                 "/tv/42/episode_groups": {"id": 42, "results": [{"id": "collection", "type": 5}]},
                 "/tv/episode_group/collection": collection}
    for season in (1, 2):
        responses[f"/tv/42/season/{season}"] = {"episodes": [e for e in episodes if e["season_number"] == season]}
    return entry, show, responses


def client_for(responses, monkeypatch):
    client = TMDBClient("test-token")
    calls = []
    def get(path, **_):
        calls.append(path)
        return copy.deepcopy(responses.get(path, {}))
    monkeypatch.setattr(client, "get", get)
    client.calls = calls
    return client


def test_retrieval_preserves_ids_names_order_and_nonconsecutive_membership(monkeypatch):
    entry, show, responses = fixture_data()
    doc = TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, entry)
    assert doc["provider"] == "tmdb" and doc["anilist_id"] == 11061
    a, b = doc["arcs"]
    assert a["id"] == "tmdb:collection:a" and a["name"] == "First Arc"
    assert a["episode_numbers"] == [1, 3, 4] and a["ranges"] == [[1, 1], [3, 4]]
    assert a["seasons"] == [1, 2] and a["source_count"] == 3
    assert a["episodes"][2]["tmdb_episode_id"] == 2001
    assert b["episode_numbers"] == [2, 5, 6]


@pytest.mark.parametrize("kind", [None, 1, 2, 6, 7])
def test_no_arcs_never_substitutes_seasons(monkeypatch, kind):
    entry, show, responses = fixture_data()
    responses["/tv/42/episode_groups"]["results"] = [] if kind is None else [{"id": "collection", "type": kind}]
    client = client_for(responses, monkeypatch)
    assert TMDBArcProvider().fetch(client, show, entry) is None
    assert client.calls == ["/tv/42/episode_groups"]


def test_competing_collections_select_coverage_without_merging(monkeypatch):
    entry, show, responses = fixture_data()
    other = copy.deepcopy(responses["/tv/episode_group/collection"])
    other.update(id="partial", name="Story Arcs", groups=other["groups"][:1])
    responses["/tv/episode_group/partial"] = other
    responses["/tv/42/episode_groups"]["results"].append({"id": "partial", "type": 5})
    doc = TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, entry)
    assert doc["collection_id"] == "collection" and len(doc["arcs"]) == 2
    other["groups"] = copy.deepcopy(responses["/tv/episode_group/collection"]["groups"])
    other["groups"][0]["name"] = "Conflicting classification"
    assert TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, entry) is None


@pytest.mark.parametrize("case", ["movie", "wrong_id", "wrong_title", "missing_year", "missing_episode", "number_gap"])
def test_missing_incorrect_or_incomplete_mapping_is_unavailable(monkeypatch, case):
    entry, show, responses = fixture_data()
    if case == "movie": show["tmdb_kind"] = "movie"
    if case == "wrong_id": responses["/tv/42"]["id"] = 99
    if case == "wrong_title": entry["title"] = "Another Anime"
    if case == "missing_year": entry.pop("season_year")
    if case == "missing_episode": responses["/tv/42/season/1"]["episodes"].pop()
    if case == "number_gap": responses["/tv/42/season/1"]["episodes"][1]["episode_number"] = 8
    assert TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, entry) is None


def test_split_season_cour_and_absolute_mapping(monkeypatch):
    entry, show, responses = fixture_data()
    client = client_for(responses, monkeypatch)
    index, _, _ = episode_index(client, show, dict(entry, episodes=3, season_year=2012))
    assert index[2001]["anilist_episode"] == 1 and 1001 not in index
    # A two-episode cour inside a TMDB season needs an exact entry boundary.
    assert not episode_index(client, show, dict(entry, episodes=2))[0]
    index, _, _ = episode_index(client, show, dict(entry, episodes=2, start_date={"year": 2011, "month": 1, "day": 2}))
    assert {k: v["anilist_episode"] for k, v in index.items()} == {1002: 1, 1003: 2}
    for ep in responses["/tv/42/season/2"]["episodes"]:
        ep["episode_number"] += 3
    for arc in responses["/tv/episode_group/collection"]["groups"]:
        for ep in arc["episodes"]:
            if ep["season_number"] == 2: ep["episode_number"] += 3
    assert TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, entry)["covered_episodes"] == 6


def test_specials_only_map_through_explicit_episode_ids(monkeypatch):
    entry, show, responses = fixture_data()
    special = dict(responses["/tv/42/season/1"]["episodes"][0], id=99, season_number=0)
    responses["/tv/42"]["seasons"].append({"season_number": 0, "episode_count": 1})
    responses["/tv/42/season/0"] = {"episodes": [special]}
    client = client_for(responses, monkeypatch)
    assert 99 not in episode_index(client, show, entry)[0]
    mapped, _, _ = episode_index(client, dict(show, anilist_id=11061, episode_map={"1": 99}), entry)
    assert mapped[99]["anilist_episode"] == 1


def test_overlap_is_unassigned_and_progress_uses_membership(monkeypatch):
    entry, show, responses = fixture_data()
    group = responses["/tv/episode_group/collection"]["groups"]
    group[1]["episodes"].append(dict(group[0]["episodes"][1], order=3))
    doc = TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, entry)
    assert doc["ambiguous_episodes"] == [3]
    assert all(3 not in arc["episode_numbers"] for arc in doc["arcs"])
    state = {"progress": 4, "episodes": {3: {"fraction": 0}, 4: {"watched": True}}}
    assert progress([1, 3, 4], state) == 2
    stats = ArcService.completion(doc["arcs"][0], state)
    assert stats["watched"] == 2 and stats["unknown_count"] == 1 and stats["percentage"] is None


@pytest.mark.parametrize("season_art", [True, False])
def test_missing_artwork_has_honest_fallback(monkeypatch, season_art):
    entry, show, responses = fixture_data()
    for arc in responses["/tv/episode_group/collection"]["groups"]:
        for ep in arc["episodes"]: ep["still_path"] = None
    if not season_art:
        for season in responses["/tv/42"]["seasons"]: season.pop("poster_path")
    doc = TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, dict(entry, cover="https://example.org/anime.jpg"))
    assert doc["arcs"][0]["artwork"]["kind"] == ("Season poster" if season_art else "Anime artwork")


def test_service_dedup_persistence_progress_navigation_and_offline(tmp_path, monkeypatch):
    entry, show, responses = fixture_data()
    client = client_for(responses, monkeypatch)
    monkeypatch.setattr(client, "match", lambda _: show)
    monkeypatch.setattr(client, "logo", lambda _: "")
    monkeypatch.setattr("src.core.artwork.TMDBClient", lambda _: client)
    class Thread:
        def __init__(self, **_): pass
        def start(self): pass
    monkeypatch.setattr("src.core.artwork.threading.Thread", Thread)
    art = ArtworkService(tmp_path, lambda: None); art.configure("secret")
    service = ArcService(art, Config())
    assert service.get(entry) is None
    assert service.get(entry) is None and art.jobs.qsize() == 1
    art.jobs.put((999, next(art.sequence), None)); art._run()
    doc = service.get(entry)
    assert service.available(11061) and doc["covered_episodes"] == 6
    current = service.resolve(11061, 4)
    assert service.presence(dict(entry, episode=4), {"progress": 0})["arc_episode"] == 3
    assert service.episodes(11061, current["id"])[1]["anilist_episode"] == 3
    previous, following = service.adjacent(11061, current["id"])
    assert previous is None and following["name"] == "Second Arc"
    assert service.summary(11061, 4, {"progress": 6})["completed_arcs"] == 2
    assert service.get(dict(entry, episode=5, progress=4)) == doc and art.jobs.qsize() == 0
    restored = ArtworkService(tmp_path, lambda: None)
    assert ArcService(restored, Config()).get(entry)["arcs"] == doc["arcs"]
    assert "secret" not in (tmp_path / "tmdb.json").read_text()
    art.cache[service.key(11061)]["at"] = 0
    assert service.get(entry)["stale"] and art.jobs.qsize() == 1
    monkeypatch.setattr(service.provider, "fetch", lambda *_: (_ for _ in ()).throw(OSError("Offline")))
    art.jobs.put((999, next(art.sequence), None)); art._run()
    assert service.get(entry)["arcs"] == doc["arcs"] and art.jobs.qsize() == 0
    service.get(entry, refresh=True); assert art.jobs.qsize() == 1


def test_negative_cache_and_shorter_airing_expiration(tmp_path, monkeypatch):
    entry, show, responses = fixture_data()
    client = client_for(responses, monkeypatch)
    responses["/tv/42/episode_groups"]["results"] = []
    monkeypatch.setattr(client, "match", lambda _: show); monkeypatch.setattr(client, "logo", lambda _: "")
    monkeypatch.setattr("src.core.artwork.TMDBClient", lambda _: client)
    class Thread:
        def __init__(self, **_): pass
        def start(self): pass
    monkeypatch.setattr("src.core.artwork.threading.Thread", Thread)
    art = ArtworkService(tmp_path, lambda: None); art.configure("secret")
    config = Config(tmdb_arc_negative_hours=2, tmdb_arc_airing_hours=1, tmdb_arc_completed_days=14)
    service = ArcService(art, config)
    service.get(dict(entry, media_status="RELEASING"))
    art.jobs.put((999, next(art.sequence), None)); art._run()
    assert art.cache[service.key(11061)]["ttl"] == 7200
    assert service.get(entry) is None and art.jobs.qsize() == 0
    assert client.cache_ttl == 3600


def test_tmdb_rate_limits_backoff_separate_cache_and_stale(monkeypatch):
    client = TMDBClient("a"*32); calls, delays = [], []
    class Response:
        status_code = 429
        headers = {"Retry-After": "1"}
        def raise_for_status(self):
            if self.status_code != 200: raise requests.HTTPError("URL with secret")
        def json(self): return {"id": 42, "results": []}
    response = Response()
    def get(*_, **__):
        calls.append(True)
        if len(calls) == 3: response.status_code = 200
        return response
    monkeypatch.setattr(client.session, "get", get)
    monkeypatch.setattr("src.anime.tmdb.time.sleep", delays.append)
    assert client.episode_groups(42)["id"] == 42
    assert delays == [1, 2] and len(calls) == 3
    client.episode_group("another")
    assert len(client.response_cache) == 2
    client.cache_ttl = 0; response.status_code = 429; response.headers["Retry-After"] = "120"
    assert client.episode_groups(42)["id"] == 42 and client.stale
    before = len(calls); client.episode_groups(42); assert len(calls) == before
    with pytest.raises(requests.RequestException, match="temporarily unavailable") as exc:
        client.episode_groups(99)
    assert "secret" not in str(exc.value) and "a"*32 not in str(client.response_cache)


def test_calendar_discrepancy_requires_season_endpoint(monkeypatch):
    entry, show, responses = fixture_data()
    client = client_for(responses, monkeypatch)
    # Exact start/count, but TMDB and AniList use different days for the finale.
    entry.update(start_date="2011-01-01", end_date="2012-01-04")
    assert len(episode_index(client, show, entry)[0]) == 6
    assert not episode_index(client, show, dict(entry, end_date="2012-01-05"))[0]
    assert not episode_index(client, show, dict(entry, episodes=2, end_date="2011-01-03"))[0]
    # Two compatible start dates are still ambiguous, even with matching counts.
    responses["/tv/42/season/1"]["episodes"][1]["air_date"] = "2011-01-01"
    assert not episode_index(client, show, dict(entry, episodes=2, end_date=None))[0]


def test_collection_selection_penalizes_unmapped_specials(monkeypatch):
    entry, show, responses = fixture_data()
    other = copy.deepcopy(responses["/tv/episode_group/collection"])
    other.update(id="extra")
    other["groups"].append({"id": "special", "name": "Special", "order": 2,
                           "episodes": [{"id": 99, "show_id": 42, "season_number": 0, "episode_number": 1, "order": 0}]})
    responses["/tv/episode_group/extra"] = other
    responses["/tv/42/episode_groups"]["results"].append({"id": "extra", "type": 5})
    doc = TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, entry)
    assert doc["collection_id"] == "collection"
    assert doc["arcs"][0]["source_episodes"][0]["id"] == 1001


@pytest.mark.parametrize("failure", ["timeout", "server", "unauthorized", "invalid_json"])
def test_request_failures_are_bounded_sanitized_and_use_stale_cache(monkeypatch, failure):
    client = TMDBClient("private-credential"); calls, sleeps = [], []
    class Response:
        status_code = 503 if failure == "server" else 401 if failure == "unauthorized" else 200
        headers = {}
        def raise_for_status(self):
            if self.status_code != 200: raise requests.HTTPError("private-credential")
        def json(self): raise ValueError("private-credential")
    def get(*_, **__):
        calls.append(True)
        if failure == "timeout": raise requests.Timeout("private-credential")
        return Response()
    monkeypatch.setattr(client.session, "get", get)
    monkeypatch.setattr("src.anime.tmdb.time.sleep", sleeps.append)
    with pytest.raises(requests.RequestException) as exc:
        client.episode_groups(42)
    assert "private-credential" not in str(exc.value)
    assert len(calls) == (3 if failure in ("server", "timeout") else 1)
    assert len(sleeps) <= 2
    before = len(calls)
    with pytest.raises(requests.RequestException): client.episode_groups(42)
    assert len(calls) == before
    client.response_cache["/tv/42/episode_groups[]"].update(value={"id": 42, "results": []}, at=0)
    assert client.episode_groups(42)["id"] == 42 and client.stale


def test_artwork_does_not_reveal_later_member_still(monkeypatch):
    entry, show, responses = fixture_data()
    responses["/tv/episode_group/collection"]["groups"][0]["episodes"][0]["still_path"] = None
    doc = TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, entry)
    assert doc["arcs"][0]["artwork"]["episode"] == 3


def test_new_mapping_evidence_does_not_reuse_old_presence(tmp_path, monkeypatch):
    entry, show, responses = fixture_data()
    doc = TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, entry)
    art = ArtworkService(tmp_path, lambda: None)
    service = ArcService(art, Config())
    art.cache[service.key(11061)] = {"at": time.time(), "ttl": 86400,
        "value": {"signature": service.signature(entry), "entry": entry, "document": doc}}
    assert service.presence(dict(entry, episode=1), {"progress": 0})
    assert service.presence(dict(entry, episodes=3, episode=1), {"progress": 0}) == {}
    assert service.presence(dict(entry, anilist_id=99, episode=1), {"progress": 0}) == {}
