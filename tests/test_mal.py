"""MyAnimeList API, isolated profiles, measured playback and artwork."""
import json
import threading
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from src.anime import mal
from src.anime.anilist import Media
from src.browser.detectors import Detection, VideoState
from src.config import ConfigManager
from src.core.artwork import ArtworkService
from src.core.controller import CurrentSession
from src.core.media import MediaKey
from src.core.private_store import PrivateStore
from src.core.timeline import Timeline
from src.credentials import redact_credentials
from test_controller_extension import make_controller
from test_oauth import post
from test_ui_effects import make_window


CLIENT = "a"*32
COVER = "https://cdn.myanimelist.net/images/anime/10/12345l.jpg"


def session():
    return dict(id=101, name="TestMAL", client_id=CLIENT, access_token="test-access-value",
                refresh_token="test-refresh-value", expires_at=time.time()+3600)


def wait_for(predicate):
    deadline = time.monotonic()+6
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(25)
    assert predicate()


def test_mal_pkce_callback_validates_state_and_verifies_viewer(monkeypatch):
    done = threading.Event()
    result = []
    flow = mal.MALLogin(CLIENT, lambda value: (result.append(value), done.set()), port=0)
    query = parse_qs(urlsplit(flow.url).query)
    assert query["response_type"] == ["code"] and query["code_challenge_method"] == ["plain"]
    assert query["redirect_uri"] == [flow.redirect_uri] and query["state"] == [flow.state]

    def exchange(method, url, **kwargs):
        if method == "POST":
            assert url == mal.AUTH + "/token"
            assert kwargs["data"] == dict(client_id=CLIENT, grant_type="authorization_code", code="accepted",
                                          redirect_uri=flow.redirect_uri, code_verifier=query["code_challenge"][0])
            return session()
        assert url == mal.API + "/users/@me"
        assert kwargs["headers"]["Authorization"] == "Bearer test-access-value"
        return dict(id=101, name="TestMAL")

    monkeypatch.setattr(mal, "_request", exchange)
    flow.start()
    try:
        assert post(flow, dict(state="wrong", code="secret")) == 403
        assert post(flow, dict(state=flow.state, code="secret"), "https://example.org") == 403
        assert post(flow, dict(state=flow.state, code="accepted")) == 200
        assert done.wait(5)
        assert result[0]["session"]["id"] == 101 and not result[0]["session"]["enabled"]
        assert not flow._client_secret
    finally:
        flow.cancel()


def test_mal_token_refresh_pagination_and_no_credential_redirects(monkeypatch):
    seen, saved = [], []

    def request(method, url, **kwargs):
        assert kwargs["allow_redirects"] is False
        seen.append(url)
        if url == mal.AUTH + "/token":
            assert kwargs["data"]["refresh_token"] == "test-refresh-value"
            data = dict(access_token="new", refresh_token="second", expires_in=3600)
        else:
            assert url == mal.API + "/users/@me/animelist"
            assert kwargs["headers"]["Authorization"] == "Bearer new"
            offset = kwargs["params"]["offset"]
            data = {"data": [{"node": {"title": "Anime", "id": offset+1},
                              "list_status": {"num_watched_episodes": 3, "status": "watching"}}],
                    "paging": {} if offset else {"next": "https://example.org/untrusted"}}
        from contextlib import nullcontext
        return nullcontext(SimpleNamespace(status_code=200, json=lambda: data))

    monkeypatch.setattr("requests.request", request)
    client = mal.MALClient(dict(session(), expires_at=0), lambda: None, saved.append)
    rows = client.library(True)
    assert len(seen) == 3 and len(rows) == 2 and rows[2]["progress"] == 3
    assert saved[0]["refresh_token"] == "second"


def test_mal_rechecks_owner_after_token_rotation(monkeypatch):
    writes = []

    def request(method, url, **kwargs):
        if method == "POST":
            return dict(access_token="rotated", refresh_token="next", expires_in=3600)
        token = kwargs["headers"]["Authorization"]
        if url.endswith("/users/@me"):
            return dict(id=202 if token == "Bearer rotated" else 101)
        writes.append(token)
        raise PermissionError()

    monkeypatch.setattr(mal, "_request", request)
    client = mal.MALClient(session(), lambda: None, lambda _: None)
    client.verify()
    with pytest.raises(mal.MALError, match="account changed"):
        client.update(dict(id=91234, total=4), "watching", 3)
    assert writes == ["Bearer test-access-value"]


@pytest.fixture
def ctrl(tmp_path, monkeypatch):
    monkeypatch.setattr("src.core.controller.APP_DIR", tmp_path)
    controller = make_controller(tmp_path)
    controller.mal.connect(controller.mal.binding(), session())
    yield controller
    controller.request_stop()


def test_mal_login_is_protected_local_and_per_profile(ctrl):
    sync = ctrl.mal
    sync.enable(True)
    raw = ctrl.cfg.path.read_text()
    assert "test-access-value" not in raw and "test-refresh-value" not in raw
    assert "mal_sessions" not in raw and "TestMAL" not in raw
    assert redact_credentials("test-access-value test-refresh-value") == "[credential] [credential]"
    assert ConfigManager(ctrl.cfg.path).data.mal_sessions["local"] == sync.session()
    binding = sync.binding()
    ctrl.switch_anilist_account("Alice")
    assert not sync.session() and not sync.automatic()
    with pytest.raises(mal.MALError):
        sync.connect(binding, session())
    sync.connect(sync.binding(), dict(session(), id=200))
    ctrl.remove_anilist_account("Alice")
    assert sync.session()["id"] == 101 and list(ctrl.cfg.data.mal_sessions) == ["local"]


def test_plaintext_config_cannot_link_mal(tmp_path):
    path = tmp_path/"config.json"
    path.write_text(json.dumps({"mal_sessions": {"local": dict(session(), enabled=True)}}))
    assert not ConfigManager(path).data.mal_sessions


@pytest.fixture
def api(monkeypatch):
    calls = []
    status = dict(status="watching", num_episodes_watched=2, updated_at="2020-01-02T14:00:00+00:00")
    node = dict(id=91234, title="Example", num_episodes=4, nsfw="white")

    def request(method, url, **kw):
        calls.append((method, url, kw))
        if url == mal.API + "/users/@me":
            return {"id": 101}
        if url == mal.API + "/users/@me/animelist":
            return dict(data=[dict(node=node, list_status=status)])
        if method == "GET":
            assert url == mal.API + "/anime/91234"
            return dict(node, my_list_status=status)
        assert method == "PATCH" and url == mal.API + "/anime/91234/my_list_status"
        fields = kw["data"]
        assert sorted(fields) == ["num_watched_episodes", "status"]
        status.update(status=fields["status"], num_episodes_watched=fields["num_watched_episodes"], updated_at="two")
        return status

    monkeypatch.setattr(mal, "_request", request)
    return SimpleNamespace(calls=calls, status=status, node=node, request=request)


def test_mal_only_auto_sync_requires_measured_playback_and_deduplicates(ctrl, api):
    media = Media.from_dict({"id": 42, "idMal": 91234, "episodes": 4})
    video = VideoState(has_video=True, current_time=91, duration=100)
    current = CurrentSession(Detection("site", "url", episode=4, video=video), media, 99, 123, "key")
    ctrl.mal.enable(True)
    assert not ctrl.cfg.data.anilist_sync_enabled
    ctrl._maybe_sync_anilist(current, video)
    assert not api.calls and not ctrl.mal.session()["pending"]
    timeline = Timeline(PrivateStore(ctrl.private_path, ""))
    for start in range(0, 90, 10):
        timeline.record(MediaKey("ANIME", 42), "4", 100, (start, start+10, 10))
    ctrl._maybe_sync_anilist(current, video)
    wait_for(lambda: not ctrl.mal.busy)
    ctrl._maybe_sync_anilist(current, video)
    assert [m for m, _, _ in api.calls] == ["GET", "GET", "PATCH"]
    assert api.calls[-1][2]["data"] == dict(status="completed", num_watched_episodes=4)
    assert not ctrl.mal.session()["pending"]


@pytest.mark.parametrize("status,progress,rewatch,total", [
    ("watching", 4, False, 4), ("watching", 2, True, 4), ("on_hold", 1, False, 4),
    ("dropped", 1, False, 4), ("completed", 2, False, 4), ("watching", 1, False, 12)])
def test_mal_auto_skips_conflicts(ctrl, api, status, progress, rewatch, total):
    ctrl.mal.enable(True)
    api.status.update(status=status, num_episodes_watched=progress, is_rewatching=rewatch)
    ctrl.mal.enqueue(Media(42, episodes=total, mal_id=91234), 3, 100)
    wait_for(lambda: not ctrl.mal.busy)
    assert len(api.calls) == 2 and not ctrl.mal.session()["pending"]


def test_mal_private_or_switched_profile_cannot_write(ctrl, api, monkeypatch):
    ctrl.mal.enable(True)
    ctrl.set_incognito(True)
    media = Media(42, episodes=4, mal_id=91234)
    ctrl.mal.enqueue(media, 3, 100)
    assert not ctrl.mal.submit("library") and not api.calls
    ctrl.set_incognito(False)
    reading, resume = threading.Event(), threading.Event()

    def switch(method, url, **kwargs):
        result = api.request(method, url, **kwargs)
        if url.endswith("/anime/91234"):
            reading.set()
            assert resume.wait(10)
        return result
    monkeypatch.setattr(mal, "_request", switch)
    ctrl.mal.enqueue(media, 3, 101)
    assert reading.wait(5)
    try:
        ctrl.switch_anilist_account("Bob")
    finally:
        resume.set()
    wait_for(lambda: not ctrl.mal.busy)
    assert len(api.calls) == 2 and not ctrl.mal.session()
    assert ctrl.cfg.data.mal_sessions["local"]["pending"]["42"]["episode"] == 3


def test_mal_late_retry_respects_newer_remote_edit(ctrl, api, monkeypatch):
    ctrl.mal.enable(True)
    def offline(*args, **kwargs):
        raise mal.MALError("offline")
    monkeypatch.setattr(mal, "_request", offline)
    ctrl.mal.enqueue(Media(42, episodes=4, mal_id=91234), 3, 100)
    wait_for(lambda: not ctrl.mal.busy)
    assert ConfigManager(ctrl.cfg.path).data.mal_sessions["local"]["pending"]["42"]["episode"] == 3
    api.status.update(updated_at="2099-03-01T01:01:01Z", num_episodes_watched=1)
    monkeypatch.setattr(mal, "_request", api.request)
    ctrl.mal.tick()
    assert not api.calls
    ctrl.mal.enable(True)
    ctrl.mal.tick()
    wait_for(lambda: not ctrl.mal.busy)
    assert len(api.calls) == 2 and not ctrl.mal.session()["pending"]
    assert api.status["num_episodes_watched"] == 1


def test_mal_fallback_requires_exact_mapping(monkeypatch):
    value = {"id": 42, "idMal": 91234}
    monkeypatch.setattr(mal.AniListClient, "_query", lambda *args: {"Media": value})
    assert mal.resolve_id(42) == 91234
    with pytest.raises(mal.NoMatch):
        mal.resolve_id(43)
    value["idMal"] = None
    with pytest.raises(mal.NoMatch):
        mal.resolve_id(42)


def test_mal_list_edits_and_profile_switch(make_window, api):
    app, window = make_window(smooth_animations=False, mal_client_id=CLIENT)
    window.show()
    panel = window.mal_panel
    panel.open_list()
    assert window.stack.currentIndex() == window._settings_tab_index and panel.isVisible()
    panel.sync.connect(panel.sync.binding(), session())
    panel.refresh()
    assert panel.open_button.isEnabled() and not panel.auto.isChecked()
    panel.open_button.click()
    dialog = panel.dialog
    wait_for(lambda: dialog.current)
    assert dialog.current["id"] == 91234 and dialog.progress.value() == 2
    dialog.search.setText("hidden")
    assert not dialog.save.isEnabled()
    dialog.search.clear()
    dialog.state.setCurrentIndex(dialog.state.findData("completed"))
    assert dialog.progress.value() == 4
    dialog.save.click()
    wait_for(lambda: dialog.request is None)
    assert dialog.current["status"] == "completed" and dialog.current["progress"] == 4
    api.status["updated_at"] = "three"
    dialog.save.click()
    wait_for(lambda: dialog.request is None)
    assert "changed" in dialog.feedback.text() and api.calls[-1][0] == "GET"
    window.controller.switch_anilist_account("Bob")
    panel.refresh()
    assert panel.dialog is None and not panel.open_button.isEnabled() and "TestMAL" not in panel.account.text()


def test_details_can_add_to_mal_without_anilist_login(make_window, api, monkeypatch):
    from PySide6.QtCore import QPoint

    def missing(method, url, **kwargs):
        result = api.request(method, url, **kwargs)
        if method == "GET" and url.endswith("/anime/91234"):
            result.pop("my_list_status")
        return result

    monkeypatch.setattr(mal, "_request", missing)
    app, window = make_window(smooth_animations=False)
    window.show()
    panel = window.mal_panel
    panel.client.setText(CLIENT)
    panel.client.editingFinished.emit()
    assert window._artwork.mal_client_id == CLIENT
    panel.sync.connect(panel.sync.binding(), session())
    panel.refresh()
    window._details.show_status_menu(dict(anilist_id=42, mal_id=91234, title="Example"), QPoint(50, 50))
    menu = window._library_modern._status_menu
    next(item for item in menu.actions() if "MyAnimeList" in item.text()).trigger()
    menu.close()
    dialog = panel.dialog
    wait_for(lambda: dialog.current)
    assert dialog.current["status"] == "" and dialog.progress.value() == 0
    dialog.state.setCurrentIndex(dialog.state.findData("plan_to_watch"))
    dialog.save.click()
    wait_for(lambda: dialog.request is None)
    assert api.calls[-1][2]["data"] == dict(status="plan_to_watch", num_watched_episodes=0)
    assert not window.cfg.data.anilist_access_token and not panel.sync.automatic()
    dialog.reject()


def test_mal_artwork_without_tmdb_or_login(tmp_path, monkeypatch):
    calls = []
    def request(method, url, **kwargs):
        calls.append(url)
        assert kwargs["headers"] == {"X-MAL-CLIENT-ID": CLIENT}
        assert url == mal.API + "/anime/91234"
        return dict(id=91234, main_picture={"large": COVER})
    image = QImage(20, 30, QImage.Format_ARGB32)
    image.fill(0xff338877)
    assert image.save(str(tmp_path/"poster.jpg"))
    def download(_, url, **kwargs):
        calls.append(url)
        assert url == COVER and not kwargs.get("headers")
        return SimpleNamespace(content=(tmp_path/"poster.jpg").read_bytes(), raise_for_status=lambda: None)
    monkeypatch.setattr(mal, "_request", request)
    monkeypatch.setattr("requests.Session.get", download)
    ready = threading.Event()
    art = ArtworkService(tmp_path, ready.set)
    art.configure("", "mal", CLIENT)
    entry = dict(title="Example", anilist_id=42, mal_id=91234, cover_url="anilist.jpg")
    assert art.enrich(entry, request=False) == entry and art.worker is None
    assert art.enrich(entry)["cover_url"] == "anilist.jpg"
    assert ready.wait(5)
    result = art.enrich(entry)
    assert result["cover_url"] == COVER and result["cover"] == COVER
    assert result["anilist_cover"] == "anilist.jpg"
    assert len(calls) == 2
    art.close()
    art = ArtworkService(tmp_path, ready.set)
    art.configure("", "mal", CLIENT)
    assert art.enrich(entry)["cover_url"] == COVER and art.worker is None
    art.configure("", "anilist")
    assert art.enrich(result)["cover_url"] == "anilist.jpg"
    assert not mal.valid_picture("https://cdn.myanimelist.net.example/images/anime/1/2.jpg")
    art.close()


def test_mal_cover_requires_client_and_privacy_permission(ctrl):
    art = ctrl.artwork
    row = dict(title="Example", anilist_id=42, mal_id=91234, cover="anilist.jpg")
    art.configure("", "mal")
    assert art.enrich(row) == row and art.worker is None
    art.configure("", "mal", CLIENT)
    ctrl.set_incognito(True)
    assert art.enrich(row) == row and art.worker is None
    ctrl.set_incognito(False)
    ctrl.cfg.set(privacy_mode=True)
    assert art.enrich(row) == row and art.worker is None


def test_bleach_original_corrects_old_cache_without_changing_sequel(tmp_path, monkeypatch):
    logo = "https://image.tmdb.org/t/p/original/21zm3sP3j6rmpbZR3j0quusRe6h.png"
    sequel = "https://image.tmdb.org/t/p/original/jEImh4O7mcYuwuAeryGZo3G6hg6.png"
    show = dict(tmdb_id=30984, tmdb_kind="tv", title_logo=sequel)
    cached = dict(at=time.time(), value=show)
    (tmp_path/"tmdb.json").write_text(json.dumps(dict(version=3, entries={
        "anime:269": cached, "anime:116674": cached})))
    art = ArtworkService(tmp_path, lambda: None)
    art.configure("token", "anilist")
    original = dict(title="Bleach", anilist_id=269, title_logo=sequel)
    art.image_path(logo).parent.mkdir()
    art.image_path(sequel).write_bytes(b"sequel")
    assert not art.enrich(original, request=False).get("title_logo")
    art.image_path(logo).write_bytes(b"original")
    assert art.enrich(original)["title_logo"] == logo
    assert art.enrich(dict(original, anilist_id=116674))["title_logo"] == sequel
    monkeypatch.setattr("src.anime.tmdb.TMDBClient.match", lambda *_: dict(show, title_logo=""))
    art.cache.clear()
    done = threading.Event()
    art.ready = done.set
    art.enrich(original)
    assert done.wait(5) and art.enrich(original)["title_logo"] == logo
    art.close()


def test_bleach_banner_keeps_profile_logo(make_window, tmp_path):
    from src.core.artwork import _BLEACH_BANNER, _BLEACH_LOGO
    local = tmp_path/"custom.png"
    image = QImage(200, 100, QImage.Format_ARGB32)
    image.fill(0xff338877)
    assert image.save(str(local))
    app, window = make_window(smooth_animations=False, tmdb_credential="test",
                              banner_preferences={"local": {"logos": {"anime:269": str(local)},
                                                            "images": {"anime:269": str(local)}}})
    art = window._artwork
    art.cache["anime:269"] = dict(at=time.time(), value=dict(title_logo=_BLEACH_LOGO))
    remote = art.image_path(_BLEACH_LOGO)
    remote.parent.mkdir(exist_ok=True)
    image.fill(0xff997766)
    assert image.save(str(remote))
    assert image.save(str(art.image_path(_BLEACH_BANNER)))
    window.show()
    window._on_detection(dict(title="Bleach", anilist_id=269))
    hero = window._cinema_overview.hero
    window._images.pool.waitForDone()
    app.processEvents()
    window._repaint_artwork()
    assert hero.url == _BLEACH_BANNER and hero.local_image == str(local)
    assert hero.logo.url == _BLEACH_LOGO and hero.logo.local_path == str(local)
    assert hero.logo.pixmap().toImage().pixelColor(0, 0).name() == "#338877"
