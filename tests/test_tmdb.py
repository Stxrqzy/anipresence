import json
import time
from types import SimpleNamespace
import pytest
import requests
from src.anime.tmdb import TMDBClient
from src.core.artwork import ArtworkService


@pytest.mark.parametrize("credential,is_key", [("a"*32, True), ("read-access-token", False)])
def test_tmdb_auth_supports_keys_and_read_access_tokens(monkeypatch, credential, is_key):
    client = TMDBClient(credential)
    def get(url, **kwargs):
        assert url == "https://api.themoviedb.org/3/search/tv"
        assert (kwargs["params"].get("api_key") == credential) is is_key
        assert kwargs["headers"] == ({} if is_key else {"Authorization": "Bearer "+credential})
        return type("Response", (), {"status_code": 200, "raise_for_status": lambda self: None,
                                     "json": lambda self: {"results": []}})()
    monkeypatch.setattr(client.session, "get", get)
    assert client.get("/search/tv", query="Example") == {"results": []}


def test_tmdb_matches_alias_year_and_maps_absolute_episode(monkeypatch):
    client = TMDBClient("token")
    calls = []
    def get(path, **kwargs):
        calls.append(path)
        if path == "/search/tv":
            return {"results": [{"id": 20, "name": "Naruto", "first_air_date": "2002-10-03",
                                 "genre_ids": [16], "poster_path": "/naruto.jpg"}]}
        if path == "/search/movie":
            return {"results": []}
        if path == "/tv/20":
            return {"seasons": [{"season_number": 0, "episode_count": 2},
                                {"season_number": 1, "episode_count": 52, "air_date": "2002-10-03"},
                                {"season_number": 2, "episode_count": 52, "air_date": "2003-10-03"}]}
        if path == "/tv/20/season/2": return {}
        assert path == "/tv/20/season/2/episode/44"
        return {"name": "Deadlock! Sannin Showdown!", "still_path": "/episode.jpg"}
    monkeypatch.setattr(client, "get", get)
    show = client.match({"title": "NARUTO", "season_year": 2002})
    assert show["season"] is None
    episode = client.episode(show, 96)
    assert episode["episode_title"] == "Deadlock! Sannin Showdown!"
    assert episode["episode_art"].endswith("/original/episode.jpg")


def test_tmdb_ambiguous_remakes_and_non_animation_use_fallback(monkeypatch):
    client = TMDBClient("token")
    items = [{"id": 1, "name": "Hunter x Hunter", "genre_ids": [16], "first_air_date": "1999-01-01"},
             {"id": 2, "name": "Hunter x Hunter", "genre_ids": [16], "first_air_date": "2011-01-01"},
             {"id": 3, "name": "Hunter x Hunter", "genre_ids": [18], "first_air_date": "2011-01-01"}]
    monkeypatch.setattr(client, "get", lambda path, **kw: {"results": items} if path == "/search/tv" else {})
    assert client.match({"title": "Hunter x Hunter"}) == {}
    assert client.match({"title": "Hunter x Hunter", "season_year": 2011})["tmdb_id"] == 2


def test_tmdb_explicit_season_uses_local_episode_number(monkeypatch):
    client = TMDBClient("token")
    def get(path, **kwargs):
        if path == "/search/tv":
            assert kwargs["query"] == "Example"
            return {"results": [{"id": 2, "name": "Example", "genre_ids": [16]}]}
        if path == "/search/movie": return {}
        if path == "/tv/2": return {"seasons": []}
        if path == "/tv/2/season/3": return {}
        if path.endswith("/images"): return {}
        assert path == "/tv/2/season/3/episode/2"
        return {"name": "Episode name", "still_path": None}
    monkeypatch.setattr(client, "get", get)
    show = client.match({"title": "Example 3rd Season"})
    assert client.episode(show, 2) == {"episode_title": "Episode name", "episode_art": ""}


@pytest.fixture
def artwork(tmp_path, monkeypatch):
    # Run queued work explicitly so tests can inspect the pre-completion state.
    class Thread:
        def __init__(self, **kwargs): pass
        def start(self): pass
    monkeypatch.setattr("src.core.artwork.threading.Thread", Thread)
    return ArtworkService(tmp_path, lambda: None)


def drain(service):
    service.jobs.put((99999, next(service.sequence), None))
    service._run()


def cached_images(artwork):
    urls = {field: TMDBClient.image(f"/{field}.png")
            for field in ("title_logo", "poster", "backdrop", "episode_art")}
    stamp = time.time() - 2*86400
    artwork.cache = {
        "anime:42": {"at": stamp, "value": {k: v for k, v in urls.items() if k != "episode_art"}},
        "anime:42:episode:3": {"at": stamp, "value": {
            "episode_art": urls["episode_art"], "episode_title": "Three", "episode_air_date": "2022-01-02"}},
    }
    return urls, {"anilist_id": 42, "title": "Example", "episode": 3, "cover": "original.jpg"}


@pytest.fixture
def png(tmp_path):
    from PySide6.QtGui import QImage
    image = QImage(16, 9, QImage.Format_ARGB32)
    image.fill(0xffbbaaff)
    path = tmp_path / "image.png"
    assert image.save(str(path))
    return path.read_bytes()


@pytest.mark.parametrize("cached", [True, False])
def test_bleach_uses_original_banner_and_season_poster(artwork, monkeypatch, png, cached):
    banner = "https://s4.anilist.co/file/anilistcdn/media/anime/banner/269-08ar2HJOUAuL.jpg"
    poster = TMDBClient.image("/5iVUUnE2tgBPypACYNobCKHagfV.jpg")
    logo = TMDBClient.image("/21zm3sP3j6rmpbZR3j0quusRe6h.png")
    shared = dict(tmdb_id=30984, tmdb_kind="tv", poster=TMDBClient.image("/tybw.jpg"),
                  backdrop=TMDBClient.image("/quincy.jpg"), title_logo=TMDBClient.image("/tybw.png"))
    stamp = time.time()
    entries = {"anime:116674": dict(at=stamp, value=shared),
               "anime:269:episode:1": dict(at=stamp, value={"episode_title": "A Shinigami is Born!"})}
    if cached:
        entries["anime:269"] = dict(at=stamp, value=shared)
    (artwork.directory/"tmdb.json").write_text(json.dumps({"version": 3, "entries": entries}))
    service = ArtworkService(artwork.directory, lambda: None)
    service.configure("token")
    calls = []
    def match(*args):
        assert not cached
        return dict(shared)
    def download(_, url, **kwargs):
        calls.append(url)
        return SimpleNamespace(content=png, raise_for_status=lambda: None)
    monkeypatch.setattr(TMDBClient, "match", match)
    monkeypatch.setattr(requests.Session, "get", download)
    service.image_path(logo).parent.mkdir()
    for field in ("poster", "backdrop", "title_logo"):
        service.image_path(shared[field]).write_bytes(png)
    entry = dict(title="Bleach", anilist_id=269, episode=1, backdrop=shared["backdrop"],
                 cover_url=shared["poster"], anilist_cover="anilist.jpg")
    waiting = service.enrich(entry, episode=True)
    assert not waiting.get("backdrop") and waiting["banner_url"] == banner
    assert waiting["cover_url"] == "anilist.jpg"
    drain(service)
    assert calls == [logo, poster]
    result = service.enrich(entry, episode=True)
    assert not result.get("backdrop") and result["banner_url"] == banner
    assert result["cover_url"] == result["cover"] == result["cover_extra_url"] == poster
    assert result["episode_title"] == "A Shinigami is Born!"
    assert service.enrich(dict(title="Bleach", media_id=269))["banner_url"] == banner
    sequel = service.enrich(dict(title="Bleach: TYBW", anilist_id=116674))
    assert sequel["cover"] == shared["poster"] and sequel["backdrop"] == shared["backdrop"]
    service.configure("token", "anilist")
    assert service.enrich(result)["cover"] == "anilist.jpg"
    assert service.jobs.empty()


def test_pruned_artwork_recovers_without_refreshing_metadata(artwork, monkeypatch, png):
    from src.ui.image_cache import prune_covers
    import os
    urls, entry = cached_images(artwork)
    metadata = artwork.directory / "tmdb.json"
    original = json.dumps({"version": 3, "entries": artwork.cache}).encode()
    metadata.write_bytes(original)
    for field, url in urls.items():
        path = artwork.image_path(url)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(png)
        if field != "backdrop":
            os.utime(path, (time.time()-172800,)*2)
    prune_covers(path.parent, budget=len(png))
    service = ArtworkService(artwork.directory, lambda: None)
    service.configure("token")
    calls = []

    def download(_, url, **kwargs):
        calls.append(url)
        return SimpleNamespace(content=png, raise_for_status=lambda: None)

    monkeypatch.setattr(requests.Session, "get", download)
    row = service.enrich(entry, episode=True, request=False)
    assert row["episode_title"] == "Three" and row["backdrop"] == urls["backdrop"]
    assert "episode_art" not in row and "title_logo" not in row and row["cover"] == "original.jpg"
    assert service.jobs.empty()
    for _ in range(5):
        service.enrich(entry, episode=True)
    assert service.jobs.qsize() == 1
    drain(service)
    result = service.enrich(entry, episode=True)
    assert result["title_logo"] == urls["title_logo"] and result["episode_art"] == urls["episode_art"]
    assert result["cover"] == urls["poster"] and result["episode_air_date"] == "2022-01-02"
    assert sorted(calls) == sorted(urls[k] for k in ("poster", "title_logo", "episode_art"))
    assert service.jobs.empty() and service.cache == artwork.cache and metadata.read_bytes() == original


def test_missing_artwork_failure_retries_without_losing_url(artwork, monkeypatch, png):
    urls, entry = cached_images(artwork)
    artwork.configure("test", "anilist")
    calls = []
    now = time.time()
    monkeypatch.setattr("src.core.artwork.time.time", lambda: now)

    def download(_, url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            raise requests.ConnectionError()
        return SimpleNamespace(content=b"invalid" if len(calls) == 2 else png, raise_for_status=lambda: None)

    monkeypatch.setattr(requests.Session, "get", download)
    for _ in range(2):
        artwork.enrich(entry, episode=True, images=("episode_art",))
        drain(artwork)
        row = artwork.enrich(entry, episode=True, images=("episode_art",))
        assert row["episode_title"] == "Three" and "episode_art" not in row and artwork.jobs.empty()
        now += 301
    artwork.enrich(entry, episode=True, images=("episode_art",))
    drain(artwork)
    assert artwork.enrich(entry, episode=True, images=("episode_art",))["episode_art"] == urls["episode_art"]
    assert calls == [urls["episode_art"]]*3


def test_artwork_repair_stops_after_credential_change(artwork, monkeypatch, png):
    urls, entry = cached_images(artwork)
    artwork.enrich(entry, episode=True)
    assert artwork.jobs.empty()
    artwork.configure("test")
    calls = []

    def download(_, url, **kwargs):
        calls.append(url)
        artwork.configure("")
        return SimpleNamespace(content=png, raise_for_status=lambda: None)

    monkeypatch.setattr(requests.Session, "get", download)
    artwork.enrich(entry, episode=True)
    drain(artwork)
    assert len(calls) == 1 and not artwork.pending
    assert all(not artwork.image_path(url).exists() for url in urls.values())
    assert artwork.enrich(entry, episode=True) == entry and artwork.jobs.empty()


def test_poster_grid_only_repairs_poster_and_respects_cover_source(artwork, monkeypatch, png):
    urls, entry = cached_images(artwork)
    calls = []

    def download(_, url, **kwargs):
        calls.append(url)
        return SimpleNamespace(content=png, raise_for_status=lambda: None)

    monkeypatch.setattr(requests.Session, "get", download)
    artwork.configure("test", "anilist")
    artwork.enrich(entry, images=("poster",))
    assert artwork.jobs.empty()
    artwork.configure("test", "tmdb")
    artwork.enrich(entry, images=("poster",))
    drain(artwork)
    assert calls == [urls["poster"]]
    assert artwork.enrich(entry, images=("poster",))["cover"] == urls["poster"]
    assert artwork.jobs.empty()
    artwork.enrich(entry)
    drain(artwork)
    assert sorted(calls) == sorted(urls[k] for k in ("poster", "title_logo", "backdrop"))


def test_artwork_is_tmdb_first_cached_and_uses_original_on_image_failure(artwork, monkeypatch):
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage, QColor
    image = QImage(8, 8, QImage.Format_ARGB32); image.fill(QColor("red"))
    buffer = QBuffer(); buffer.open(QIODevice.WriteOnly); image.save(buffer, "PNG")
    content = bytes(buffer.data())
    calls = []
    class Session:
        def get(self, url, **kwargs):
            calls.append(url)
            return type("Response", (), {"content": content if "poster" in url else b"bad-image",
                                         "raise_for_status": lambda self: None})()
        def close(self): pass
    class Client:
        def __init__(self, credential): self.session = Session()
        def match(self, entry): return {"poster": "https://image.tmdb.org/t/p/w500/poster.jpg", "tmdb_id": 20}
        def episode(self, show, episode): return {"episode_title": "The episode", "episode_art": "https://image.tmdb.org/t/p/w780/broken.jpg"}
    monkeypatch.setattr("src.core.artwork.TMDBClient", Client)
    entry = {"title": "Naruto", "anilist_id": 20, "cover": "anilist.jpg", "episode": 3}
    assert artwork.enrich(entry, episode=True) == entry
    artwork.configure("secret")
    assert artwork.enrich(entry, episode=True) == entry
    artwork.enrich(entry, episode=True)
    assert artwork.jobs.qsize() == 1
    drain(artwork)
    result = artwork.enrich(entry, episode=True)
    assert "tmdb.org" in result["cover"]
    assert result["anilist_cover"] == "anilist.jpg"
    assert "episode_art" not in result
    assert artwork.cache["anime:20:episode:3"]["value"]["episode_art"].endswith("/broken.jpg")
    assert artwork.jobs.empty()
    assert result["episode_title"] == "The episode"
    assert entry["cover"] == "anilist.jpg"
    assert "secret" not in (artwork.directory / "tmdb.json").read_text()
    restored = ArtworkService(artwork.directory, lambda: None)
    restored.configure("secret")
    assert restored.enrich(entry, episode=True) == result
    assert len(calls) == 2
    artwork.configure("secret", "anilist")
    chosen = artwork.enrich(result, episode=True)
    assert chosen["cover"] == "anilist.jpg"
    assert chosen["episode_title"] == "The episode"
    artwork.configure("")
    assert artwork.enrich(entry, episode=True) == entry


def test_network_failure_is_throttled_and_new_credentials_retry(artwork, monkeypatch):
    calls = []
    class Client:
        def __init__(self, credential):
            self.session = type("Session", (), {"close": lambda self: None})()
        def match(self, entry):
            calls.append(entry)
            raise OSError("offline")
    monkeypatch.setattr("src.core.artwork.TMDBClient", Client)
    entry = {"title": "Example", "cover": "anilist", "episode": 1}
    artwork.configure("first")
    artwork.enrich(entry, episode=True); drain(artwork)
    assert artwork.enrich(entry, episode=True) == entry
    artwork.enrich(dict(entry, episode=2), episode=True); drain(artwork)
    assert len(calls) == 1
    artwork.configure("second")
    artwork.enrich(entry, episode=True); drain(artwork)
    assert len(calls) == 2


def test_old_credential_response_is_discarded(artwork, monkeypatch):
    class Client:
        def __init__(self, credential):
            self.session = type("Session", (), {"close": lambda self: None})()
        def match(self, entry):
            artwork.configure("new-token")
            return {"tmdb_id": 123}
    monkeypatch.setattr("src.core.artwork.TMDBClient", Client)
    artwork.configure("old-token")
    artwork.enrich({"title": "Example"}); drain(artwork)
    assert artwork.cache == {}


def test_absolute_numbered_tmdb_season_and_local_sequel(monkeypatch):
    client = TMDBClient("token")
    episodes = [{"episode_number": n, "name": f"Chapter {n}", "still_path": "/still.jpg"}
                for n in range(1156, 1181)]
    monkeypatch.setattr(client, "get", lambda *args, **kw: {"episodes": episodes})
    show = {"tmdb_id": 37854, "tmdb_kind": "tv", "seasons": [
        {"season_number": 1, "episode_count": 1155}, {"season_number": 23, "episode_count": 25}]}
    assert client.episode(show, 1162)["episode_title"] == "Chapter 1162"
    assert client.episode(dict(show, season=23), 7)["episode_title"] == "Chapter 1162"


def test_episodic_entry_prefers_tv_over_identically_named_movie(monkeypatch):
    client = TMDBClient("token")
    def get(path, **kw):
        if path.startswith("/search/"):
            return {"results": [{"id": 1 if path.endswith("tv") else 2,
                                  "name": "Black Clover", "genre_ids": [16]}]}
        return {"seasons": []}
    monkeypatch.setattr(client, "get", get)
    assert client.match({"title": "Black Clover", "episode": 6})["tmdb_kind"] == "tv"


def test_visible_requests_jump_ahead_and_promote_queued_work(artwork, monkeypatch):
    calls = []
    class Client:
        def __init__(self, credential):
            self.session = type("Session", (), {"close": lambda self: None})()
        def match(self, entry):
            calls.append(entry["title"])
            return {}
    monkeypatch.setattr("src.core.artwork.TMDBClient", Client)
    artwork.configure("token")
    artwork.enrich({"title": "Old history"}, priority=50)
    artwork.enrich({"title": "Visible poster"}, priority=50)
    artwork.enrich({"title": "Visible poster"}, priority=5)
    artwork.enrich({"title": "Playing"}, priority=0)
    drain(artwork)
    assert calls == ["Playing", "Visible poster", "Old history"]


def test_upgrade_keeps_episode_metadata_and_drops_retired_group_cache(tmp_path):
    old = {"version": 3, "entries": {"anime:42": {}, "anime:42:episode:1": {}, "tmdb-arcs:v1:42": {}},
           "responses": {"/tv/42[]": {}, "/tv/42/episode_groups[]": {}, "/tv/episode_group/abc[]": {}}}
    (tmp_path / "tmdb.json").write_text(json.dumps(old))
    art = ArtworkService(tmp_path, lambda: None)
    assert set(art.cache) == {"anime:42", "anime:42:episode:1"}
    assert set(art.api_cache) == {"/tv/42[]"}


def test_tmdb_rate_limits_backoff_separate_cache_and_stale(monkeypatch):
    client = TMDBClient("a"*32)
    calls, delays = [], []

    class Response:
        status_code = 429
        headers = {"Retry-After": "1"}

        def raise_for_status(self):
            if self.status_code != 200:
                raise requests.HTTPError("URL with secret")

        def json(self):
            return {"id": 42, "results": []}

    response = Response()

    def get(*_, **__):
        calls.append(True)
        if len(calls) == 3:
            response.status_code = 200
        return response

    monkeypatch.setattr(client.session, "get", get)
    monkeypatch.setattr("src.anime.tmdb.time.sleep", delays.append)
    assert client.get("/tv/42")["id"] == 42
    assert delays == [1, 2] and len(calls) == 3
    client.get("/tv/42/season/1")
    assert len(client.response_cache) == 2
    client.cache_ttl = 0
    response.status_code = 429
    response.headers["Retry-After"] = "120"
    assert client.get("/tv/42")["id"] == 42 and client.stale
    before = len(calls)
    client.get("/tv/42")
    assert len(calls) == before
    with pytest.raises(requests.RequestException, match="temporarily unavailable") as exc:
        client.get("/tv/99")
    assert "secret" not in str(exc.value) and "a"*32 not in str(client.response_cache)


@pytest.mark.parametrize("failure", ["timeout", "server", "unauthorized", "invalid_json"])
def test_request_failures_are_bounded_sanitized_and_use_stale_cache(monkeypatch, failure):
    client = TMDBClient("private-credential")
    calls, sleeps = [], []

    class Response:
        status_code = 503 if failure == "server" else 401 if failure == "unauthorized" else 200
        headers = {}

        def raise_for_status(self):
            if self.status_code != 200:
                raise requests.HTTPError("private-credential")

        def json(self):
            raise ValueError("private-credential")

    def get(*_, **__):
        calls.append(True)
        if failure == "timeout":
            raise requests.Timeout("private-credential")
        return Response()

    monkeypatch.setattr(client.session, "get", get)
    monkeypatch.setattr("src.anime.tmdb.time.sleep", sleeps.append)
    with pytest.raises(requests.RequestException) as exc:
        client.get("/tv/42")
    assert "private-credential" not in str(exc.value)
    assert len(calls) == (3 if failure in ("server", "timeout") else 1)
    assert len(sleeps) <= 2
    before = len(calls)
    with pytest.raises(requests.RequestException):
        client.get("/tv/42")
    assert len(calls) == before
    client.response_cache["/tv/42[]"].update(value={"id": 42, "results": []}, at=0)
    assert client.get("/tv/42")["id"] == 42 and client.stale
