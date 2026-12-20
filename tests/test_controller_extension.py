"""Extension-bridge flow through the controller: an HTTP report from a
"normal browser" tab becomes the current detection session (no CDP involved)."""
import http.client
import json
import os
import sys
import time

import pytest
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src import __version__
from src.browser.detectors import VideoState
from src.browser.extension import ExtensionBridge
from src.config import ConfigManager
from src.core.controller import Controller
from src.core.recent import RecentHistory
from src.ui.bridge import UiBridge


@pytest.fixture(scope="module")
def app():
    existing = QApplication.instance()
    if existing is not None:
        return existing
    return QApplication(sys.argv)


@pytest.fixture(autouse=True)
def isolate_app_data(tmp_path, monkeypatch):
    monkeypatch.setattr('src.core.controller.APP_DIR', tmp_path)


def make_controller(tmp_path):
    cfg = ConfigManager(str(tmp_path / "config.json"))
    cfg.set(rpc_enabled=False, detection_enabled=True, extension_port=0)
    ctrl = Controller(cfg, UiBridge())
    ctrl.recent = RecentHistory(path=str(tmp_path / "recent.json"))
    return ctrl


def test_discord_reconnect_rebuilds_current_activity_per_channel(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(rpc_enabled=True, rpc_broadcast="both", discord_application_id="123")
    connection = ctrl.presence_connection
    sent, plugin = [], []

    class Pipe:
        is_connected = False
        online = True
        attempts = 0

        def connect(self, app_id):
            self.attempts += 1
            if not self.online:
                raise OSError("unavailable")
            self.is_connected = True

        def alive(self):
            self.is_connected = self.online
            return self.online

        def discard(self):
            self.is_connected = False

        close = discard

        def update(self, **kwargs):
            assert kwargs["current"]()
            sent.append(kwargs["details"])

    pipe = ctrl.discord = Pipe()
    monkeypatch.setattr(ctrl.vencord, "health", lambda: True)
    monkeypatch.setattr(ctrl.vencord, "clear", lambda: None)
    monkeypatch.setattr(ctrl.vencord, "send", lambda activity, *a, **kw: plugin.append(activity["details"]) or True)
    assert connection.maintain()
    ctrl.set_manual_presence("First")
    ctrl._sync_manual()
    assert sent == plugin == ["Watching: First"]
    pipe.online = False
    connection.next_check = 0
    assert not connection.maintain()
    ctrl._manual["title"] = "Second"
    ctrl._sync_manual()
    assert len(sent) == 1 and plugin[-1] == "Watching: Second"
    assert ctrl.discord_connection()["state"] == "Partial"
    assert "Second" not in str(ctrl.discord_connection())
    connection.next_check = 0
    assert not connection.maintain() and pipe.attempts == 2
    pipe.online = True
    connection.next_check = connection.retry["discord"] = 0
    assert connection.maintain()
    ctrl._sync_manual()
    assert sent == plugin == ["Watching: First", "Watching: Second"]
    ctrl.reconnect_discord()
    assert pipe.is_connected and ctrl.discord_connection()["pending"]
    assert connection.maintain() and pipe.attempts == 4
    assert ctrl.discord_connection()["state"] == "Connected"
    ctrl.cfg.set(rpc_enabled=False)
    connection.maintain()
    assert not pipe.is_connected and ctrl.discord_connection()["state"] == "Disabled"


def test_presence_context_uses_current_account_list_for_rewatch_and_spoiler_progress(tmp_path, app):
    from src.core.presence import build_presence
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(spoiler_protection=True, presence_design={"enabled": True})
    ctrl.watchlog.set_anilist_sections({"Watching": [
        {"media_id": 1, "status": "CURRENT", "progress": 12},
        {"anilist_id": 20, "status": "REPEATING", "progress": 3}]})
    data = dict(anilist_id=20, episode=3, episode_title="Known title")
    context = ctrl.presence_context(data)
    assert context == {"progress": 3, "rewatching": True}
    assert build_presence(dict(data, **context), ctrl.cfg.data)["state"].startswith("Rewatching")
    ctrl.cfg.set(presence_design={})
    assert "Known title" in build_presence(dict(data, **context), ctrl.cfg.data)["state"]
    assert "Known title" not in build_presence(dict(data, episode=4, **context), ctrl.cfg.data)["state"]
    ctrl.switch_anilist_account("Bob")
    assert ctrl.presence_context(data) == {"progress": 0, "rewatching": False}


def test_presence_retries_preserve_privacy_and_reject_bad_id(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(rpc_enabled=True, rpc_broadcast="both", discord_application_id="invalid")
    calls = []
    monkeypatch.setattr(ctrl.discord, "connect", lambda _: pytest.fail("invalid ID sent"))
    monkeypatch.setattr(ctrl.vencord, "health", lambda: None)
    monkeypatch.setattr(ctrl.vencord, "clear", lambda: None)
    monkeypatch.setattr(ctrl.vencord, "send", lambda *a, **k: calls.append(True) or True)
    connection = ctrl.presence_connection
    connection.maintain()
    report = ctrl.discord_connection()["channels"]
    assert report["discord"]["state"] == "Setup needed"
    assert report["vencord"]["state"] == "Waiting"
    ctrl._send_idle_presence()
    assert calls == [True] and ctrl.discord_connection()["state"] == "Partial"
    ctrl.set_incognito(True)
    ctrl.reconnect_discord()
    connection.maintain()
    ctrl._send_idle_presence()
    assert calls == [True] and ctrl.discord_connection()["state"] == "Private"


def test_discord_failed_send_does_not_cache_success(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(rpc_enabled=True, discord_application_id="123")
    def broken(*args):
        raise BrokenPipeError
    monkeypatch.setattr(ctrl, "_send_rpc", broken)
    for count in range(3):
        ctrl.presence_connection.retry.clear()
        ctrl._send_idle_presence()
        assert not ctrl._last_sent
        assert ctrl.discord_connection()["state"] == ("Disconnected" if count == 2 else "Reconnecting")
    assert "Retrying" in ctrl.detection_diagnostics()["rows"]["Discord RPC"]
    ctrl.presence_connection.retry.clear()
    monkeypatch.setattr(ctrl, "_send_rpc", lambda *args: None)
    ctrl._send_idle_presence()
    assert ctrl._last_sent["discord"] and ctrl.discord_connection()["channels"]["discord"]["last_send"]


def test_reserved_bridge_port_repaired_and_provisioned(tmp_path, app, monkeypatch):
    from src.browser import extension

    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(extension_port=54741)
    ctrl.extension = ExtensionBridge(54741, ctrl.cfg.data.extension_token)
    monkeypatch.setattr("src.core.controller.__file__", str(tmp_path/"src/core/controller.py"))
    server = extension._BridgeServer

    attempts = []

    def bind(address, handler):
        attempts.append(address[1])
        if address[1] == 54741:
            raise PermissionError(13, "Windows reserved this port")
        # Never reserve the real desktop's default port during tests.
        return server((address[0], 0), handler)

    monkeypatch.setattr(extension, "_BridgeServer", bind)
    try:
        ctrl._start_extension()
        fallback = ctrl.extension.bound_port
        assert attempts == [54741, 8793] and ctrl.extension.running and fallback
        assert ConfigManager(ctrl.cfg.path).data.extension_port == fallback
        settings = json.loads((tmp_path/"browser-extension/settings.json").read_bytes())
        assert settings == {"bridgePort": fallback, "bridgeToken": ctrl.cfg.data.extension_token}
    finally:
        ctrl.extension.stop()


def test_connection_maintenance_recovers_listener_and_pairing_without_reset(tmp_path, app, monkeypatch):
    from src.browser import extension
    from anipresence_sdk import packages
    ctrl = make_controller(tmp_path)
    monkeypatch.setattr("src.core.controller.__file__", str(tmp_path / "src/core/controller.py"))
    file = tmp_path / "browser-extension/settings.json"
    token = ctrl.extension.token
    try:
        with monkeypatch.context() as failure:
            def blocked(*args):
                raise PermissionError(13, "Reserved port")
            failure.setattr(extension, "_BridgeServer", blocked)
            ctrl._maintain_extension()
            assert not ctrl.extension.running and not file.exists()
            assert "Retrying" in ctrl.browser_connection()["hint"]
        with monkeypatch.context() as failure:
            failure.setattr(packages, "atomic_write", blocked)
            ctrl._bridge_check_at = 0
            ctrl._maintain_extension()
            assert "permissions" in ctrl.browser_connection()["hint"]
        listener = ctrl.extension._server
        ctrl._bridge_check_at = 0
        ctrl._maintain_extension()
        expected = {"bridgePort": ctrl.extension.bound_port, "bridgeToken": token}
        assert json.loads(file.read_bytes()) == expected
        ctrl.extension.note_activity("Edge")
        file.write_text("{}")
        ctrl._bridge_check_at = 0
        ctrl._maintain_extension()
        assert json.loads(file.read_bytes()) == expected
        file.unlink()
        ctrl.repair_bridge()
        assert ctrl.browser_connection()["repairing"] and not file.exists()
        ctrl._maintain_extension()
        assert ctrl.extension._server is listener
        assert json.loads(file.read_bytes()) == expected
        ctrl.extension.note_activity("Chrome")
        assert not ctrl.browser_connection()["repairing"]
        assert ctrl.browser_connection()["state"] == "Waiting for video"
        assert token not in str(ctrl.browser_connection())
    finally:
        ctrl.extension.stop()


def test_extension_precedes_opt_in_debugging_even_when_idle(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    probes = []
    monkeypatch.setattr(ctrl.chrome, "is_available", lambda: probes.append(ctrl.chrome.port) or True)
    monkeypatch.setattr(ctrl.chrome, "launch", lambda: pytest.fail("unexpected auto-launch"))
    monkeypatch.setattr(ctrl.chrome, "discover", lambda: [])
    ctrl.cfg.set(chrome_auto_launch=True)
    ctrl._tick()
    ctrl.cfg.set(detection_enabled=False)
    ctrl._tick()
    assert not probes
    ctrl.cfg.set(detection_enabled=True, remote_debugging_fallback=True, chrome_debugging_port=9211)
    ctrl._tick()
    assert probes == [9211] and ctrl.browser_connection()["fallback"]
    ctrl.extension.note_activity("Edge")
    ctrl._tick()
    assert probes == [9211] and not ctrl.browser_connection()["fallback"]
    assert ctrl.detection_diagnostics()["rows"]["Browser"] == "Edge"


def test_active_browser_precedes_other_heartbeats_and_configured_browser(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(browser="brave")
    monkeypatch.setattr(ctrl, "_resolve_anime", lambda detection: (None, 0.0))
    ctrl.extension.report(dict(_payload(), tab="Chrome:7", sampleAgeMs=0), "Chrome")
    ctrl.extension.note_activity("Firefox")
    ctrl._tick()
    assert ctrl.browser_connection()["state"] == "Connected"
    assert ctrl.browser_connection()["name"] == "Chrome"
    assert ctrl.detection_diagnostics()["rows"]["Browser"] == "Chrome"
    assert ctrl._current.detection.video.tab_id == "Chrome:7"
    ctrl.extension.prune_all()
    ctrl.extension.report(dict(_payload(), tab="7", browser="Edge"))
    ctrl._tick()
    assert ctrl.browser_connection()["name"] == "Bridge"
    assert ctrl.detection_diagnostics()["rows"]["Browser"] == "Extension browser"


def test_idle_bridge_keeps_connection_but_never_reuses_stale_video(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(chrome_auto_launch=True)
    monkeypatch.setattr(ctrl.chrome, "is_available", lambda: False)
    monkeypatch.setattr(ctrl.chrome, "launch", lambda: pytest.fail("unexpected browser launch"))
    ctrl.extension.report(dict(_payload(), tab="old", sampleAgeMs=15000))
    ctrl._tick()
    assert ctrl._last_chrome_state == (True, "Bridge · Connected")
    assert "waiting for video" in ctrl.detection_diagnostics()["title"]
    assert not ctrl.extension.live_tabs() and ctrl._current is None
    ctrl.cfg.set(detection_enabled=False)
    ctrl._tick()
    assert ctrl._last_chrome_state == (True, "Detection paused")
    ctrl.cfg.set(detection_enabled=True, chrome_auto_launch=False)
    ctrl.extension._last_activity -= 91
    ctrl._tick()
    assert ctrl._last_chrome_state[0] is False
    assert ctrl.detection_diagnostics()["title"] == "Browser not connected"


def test_account_switch_selects_own_token_and_removal_forgets_session(tmp_path, app):
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(anilist_access_token="alice-test", anilist_sync_account="Alice",
                 anilist_sessions={"bob": "bob-test"})
    ctrl.switch_anilist_account("Bob")
    assert ctrl.cfg.data.anilist_access_token == "bob-test"
    assert ctrl.cfg.data.anilist_sync_account == "Bob"
    ctrl.switch_anilist_account("Alice")
    assert ctrl.cfg.data.anilist_access_token == "alice-test"
    ctrl.switch_anilist_account("Public")
    assert not ctrl.cfg.data.anilist_access_token
    ctrl.switch_anilist_account("Bob")
    ctrl.remove_anilist_account("Bob")
    assert "bob" not in ctrl.cfg.data.anilist_sessions
    assert not ctrl.cfg.data.anilist_access_token
    ctrl.switch_anilist_account("Alice")
    assert ctrl.cfg.data.anilist_access_token == "alice-test"


def _payload(video=None):
    return {
        "url": "https://gogoanime.example/watch/demon-slayer-episode-5",
        "title": "Demon Slayer - Watch Episode 5",
        "visibility": "visible",
        "focused": True,
        "video": video
        or {
            "hasVideo": True,
            "currentTime": 45.0,
            "duration": 1200.0,
            "paused": False,
            "ended": False,
        },
    }


def test_controller_tick_extension_direct(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    monkeypatch.setattr(ctrl, "_resolve_anime", lambda detection: (None, 0.0))

    ctrl._tick_extension([("tab-1", _payload())])

    assert ctrl._current is not None
    detection = ctrl._current.detection
    assert detection.website == "GoGoAnime"
    assert detection.episode == 5
    assert detection.video.has_video


def test_extension_matrix_player_and_anilist_matching(tmp_path, app, monkeypatch):
    """Replay public title patterns and synthetic video; no commercial stream required."""
    from src.anime.anilist import Media
    from src.browser.official import packages
    ctrl = make_controller(tmp_path)
    searches = []
    def lookup(term, **kwargs):
        searches.append(term)
        return [Media(16498, title_english="Attack on Titan")]
    monkeypatch.setattr(ctrl.anilist, "search_media", lookup)
    monkeypatch.setattr(ctrl.anilist, "get_media", lambda media_id: Media(media_id, title_english="Attack on Titan"))
    delivered = []
    monkeypatch.setattr(ctrl, "_update_session", lambda *args: delivered.append(args))
    cases = {
        "crunchyroll": ("www.crunchyroll.com/en/watch/A", "Watch Attack on Titan Episode 1 on Crunchyroll"),
        "hidive": ("hidive.com/stream/attack-on-titan/season-1/1", ""),
        "netflix": ("netflix.com/watch/12", "Watching Attack on Titan S1E1 | Netflix"),
        "hulu": ("hulu.com/watch/12", "Watch Attack on Titan Episode 1 Streaming Online"),
        "gogoanime": ("gogoanime.example/watch/attack-on-titan-episode-1", ""),
        "animepahe": ("animepahe.pw/play/opaque/opaque", "Attack on Titan - Episode 1 - AnimePahe"),
        "miruro": ("miruro.cx/watch?id=16498&ep=1", "Attack on Titan - Miruro"),
        "anipm": ("ani.pm/ani/attack-on-titan-16498-share?ep=token", "Watch Attack on Titan Episode 1"),
        "bilibili": ("www.bilibili.tv/en/play/1", "Attack on Titan EP1 - BiliBili"),
        "prime-video": ("primevideo.com/detail/show", "Prime Video: Attack on Titan S1E1"),
        "disney-plus": ("disneyplus.com/play/item", "Attack on Titan S1:E1 | Disney+"),
        "wcofun": ("wcoflix.tv/attack-on-titan-episode-1-english-subbed", ""),
        "watchcartoononline": ("www.watchcartoononline.com/detail/4178", "Watch Cartoon Online - Attack on Titan"),
        "animetwist": ("animetwist.example/watch/item", "Attack on Titan Episode 1"),
        "kickassanime": ("kaa.lt/watch/item", "Attack on Titan Ep. 1 - KickAssAnime"),
        "retrocrush-episodes": ("www.retrocrush.tv/watch/item", "Attack on Titan Episode 1 | RetroCrush"),
    }
    assert {key.removeprefix("official-") for key in packages()} == set(cases)-{"retrocrush-episodes"}
    for name, (path, title) in cases.items():
        payload = dict(_payload(), url="https://"+path, title=title, episode=1 if name == "watchcartoononline" else None)
        ctrl._tick_extension([("tab", payload)])
        assert delivered, name
        detection, media, score, *_ = delivered.pop()
        assert detection.extension_id.removeprefix("official-") == name
        assert detection.cleaned_title.casefold() == "attack on titan" and detection.episode == 1, name
        assert media.id == 16498 and score >= ctrl.cfg.data.min_match_score
        assert (detection.video.current_time, detection.video.duration) == (45, 1200)
    ctrl._tick_extension([("tab", dict(_payload(), url="https://netflix.com/watch/1", title="Attack on Titan S2E4 | Netflix"))])
    assert searches[-1].casefold() == "attack on titan season 2"
    assert delivered[-1][0].season == 2


def test_manual_test_uses_only_current_bridge_video_without_publishing(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    monkeypatch.setattr(ctrl.extension, "live_tabs", lambda: [("1", _payload())])
    generation, epoch = ctrl._account_generation, ctrl.privacy.epoch
    assert "episode" in ctrl.test_extension("official-gogoanime", generation, epoch)
    assert "No matching" in ctrl.test_extension("official-netflix", generation, epoch)
    assert ctrl._current is None and not ctrl.integrations.health and not ctrl.integrations.attempts
    with pytest.raises(ValueError):
        ctrl.test_extension("official-gogoanime", generation-1, epoch)
    with pytest.raises(ValueError):
        ctrl.test_extension("official-gogoanime", generation, epoch-1)
    ctrl.cfg.set(detection_enabled=False)
    with pytest.raises(ValueError):
        ctrl.test_extension("official-gogoanime", generation, epoch)


def test_overlay_controller_validates_skips_bookmarks_and_account_boundary(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media
    from src.core.journal import Journal
    from src.core.media import MediaKey
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(browser_overlay_enabled=True, aniskip_enabled=True)
    media = Media(20, title_english="Example")
    monkeypatch.setattr(ctrl, "_resolve_anime", lambda detection: (media, 100))
    interval = {"start": 1, "end": 90, "duration": 1200, "category": "op",
                "source": "https://api.aniskip.com/v2/skip-times/20/5", "id": "one"}
    monkeypatch.setattr(ctrl.skip_service, "get", lambda *args: [interval])
    payload = dict(_payload(), documentID="document-one", tab="1")
    ctrl.extension.report(payload)
    ctrl._tick_extension([("1", payload)])
    ctrl._publish_overlay()
    state = ctrl.overlay.states([("1", payload)])["1"]
    assert state["media"] == "anilist:ANIME:20" and state["skip"] == interval
    ctrl.cfg.set(browser_overlay_enabled=False)
    ctrl._publish_overlay()
    state = ctrl.overlay.states([("1", payload)])["1"]
    assert state["overlayVisible"] is False
    assert state["duration"] == 1200 and state["paused"] is False
    def command(identity, name, **extra):
        request = dict(id=identity, command=name, tab="1", session=state["session"], **extra)
        ctrl.overlay.submit(request)
        ctrl.overlay.drain(ctrl._account_generation, ctrl._overlay_command)
        return ctrl.overlay.submit(request)
    assert command("auto-disabled", "skip", automatic=True)["status"] == "error"
    assert command("manual-skip", "skip")["playerAction"] == "seek"
    with pytest.raises(ValueError):
        command("bookmark", "bookmark")
    from src.core.bookmarks import Bookmarks
    from src.core.private_store import PrivateStore
    records = Bookmarks(PrivateStore(tmp_path / "private.sqlite3", "")).records()
    assert not records
    assert Journal(tmp_path / "private.sqlite3", "").get(MediaKey("ANIME", 20), "5") is None
    request = dict(id="stale-open", command="openDetails", tab="1", session=state["session"])
    ctrl.overlay.submit(request)
    ctrl.switch_anilist_account("Bob")
    assert not ctrl.overlay.states([("1", payload)])
    ctrl.overlay.drain(ctrl._account_generation, ctrl._overlay_command)
    assert ctrl.overlay.submit(request)["status"] == "error"
    assert Journal(tmp_path / "private.sqlite3", "Bob").get(MediaKey("ANIME", 20), "5") is None


def test_desktop_player_restore_requires_matching_episode_document_and_account(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media
    ctrl = make_controller(tmp_path)
    media = Media(20, title_english="Example")
    monkeypatch.setattr(ctrl, "_resolve_anime", lambda detection: (media, 100))
    payload = dict(_payload(), documentID="document-one", tab="1", playerVersion=1,
                   playerDocument="video-one", playerURL="https://player.example/watch")
    payload["video"]["playbackRate"] = 1.5
    rows = []
    ctrl.bridge.detection.connect(rows.append)
    ctrl.extension.report(payload); ctrl._tick_extension([("1", payload)])
    displayed = rows[-1]
    assert displayed["player_ready"] and displayed["playback_rate"] == 1.5
    with pytest.raises(ValueError, match="Playback changed"):
        ctrl.request_player_action("togglePause", ctrl._account_generation, expected=dict(displayed, episode=4))
    snapshot = ctrl.playback_snapshot()
    assert snapshot["body"]["unit"] == "5"
    assert snapshot["duration"] == 1200 and snapshot["paused"] is False
    assert set(snapshot["body"]) == {"media", "title", "unit", "url", "timestamp"}
    identity = ctrl.request_player_action("seekTo", ctrl._account_generation, snapshot["body"])
    assert ctrl.desktop_actions()[0]["id"] == identity
    assert ctrl.desktop_command({"id": identity, "command": "desktopConfirm"})["status"] == "ready"
    assert not ctrl.desktop_actions()
    with pytest.raises(ValueError):
        ctrl.desktop_command({"id": identity, "command": "desktopConfirm"})
    with pytest.raises(ValueError):
        ctrl.request_player_action("seekTo", ctrl._account_generation, dict(snapshot["body"], unit="6"))
    pending = ctrl.request_player_action("togglePause", ctrl._account_generation, expected=displayed)
    ctrl.extension.report(dict(payload, documentID="document-two"))
    with pytest.raises(ValueError, match="player changed"):
        ctrl.request_player_action("togglePause", ctrl._account_generation, expected=displayed)
    assert not ctrl.desktop_actions()
    with pytest.raises(ValueError):
        ctrl.desktop_command({"id": pending, "command": "desktopConfirm"})
    ctrl.switch_anilist_account("Bob")
    assert ctrl.playback_snapshot() is None


def test_handoff_and_replaced_player_do_not_create_coverage_or_sync(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media
    from src.core.media import MediaKey
    from src.core.private_store import PrivateStore
    from src.core.timeline import Timeline
    ctrl = make_controller(tmp_path)
    ctrl.switch_anilist_account("Alice")
    ctrl.cfg.set(anilist_sync_enabled=True, anilist_access_token="test-token", anilist_sync_account="Alice")
    media = Media(20, title_english="Example")
    monkeypatch.setattr(ctrl, "_resolve_anime", lambda detection: (media, 100))
    monkeypatch.setattr(ctrl, "_retry_pending_episodes", lambda: pytest.fail("Unexpected AniList sync"))
    timeline = Timeline(PrivateStore(ctrl.private_path, "Alice"))
    key = MediaKey("ANIME", 20)
    def tick(at, position, player, seeks=0):
        payload = dict(_payload(), documentID="top", tab="1", playerVersion=1,
                       playerDocument="child", playerURL="https://player.example/watch")
        payload["video"].update(currentTime=position, sampledAt=at, readyState=3, playerID=player, seekGeneration=seeks)
        ctrl.extension.report(payload)
        ctrl._tick_extension([("1", payload)])
    tick(0, 1100, "one")
    assert ctrl.recent.items()[0]["coverage"] == 0
    point = ctrl.handoff_position(ctrl._account_generation, key.key, "5")
    assert point == {"media": key.key, "unit": "5", "timestamp": 1100, "duration": 1200}
    tick(5, 1105, "two")
    assert timeline.episode(key, "5") is None
    ctrl.request_player_action("seekTo", ctrl._account_generation, dict(point, url=_payload()["url"]))
    assert ctrl.desktop_actions()[0]["playerID"] == "two"
    tick(10, 1110, "two", 1)
    assert timeline.episode(key, "5") is None
    tick(15, 1115, "two", 1)
    assert timeline.episode(key, "5")["intervals"] == [[1110, 1115]]
    ctrl.set_incognito(True)
    with pytest.raises(ValueError):
        ctrl.handoff_position(ctrl._account_generation, key.key, "5")
    assert not ctrl.desktop_actions()


def test_detection_diagnostics_clear_old_player_and_reject_account_race(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    monkeypatch.setattr(ctrl, "_resolve_anime", lambda detection: (None, 0.0))
    ctrl._tick_extension([("tab-1", _payload())])
    report = ctrl.detection_diagnostics()
    assert "no AniList match" in report["title"]
    assert report["rows"]["Episode"] == "5"
    assert "demon slayer" in report["rows"]["Detected title"].casefold()
    ctrl._tick_extension([("tab-1", _payload({"hasVideo": False}))])
    report = ctrl.detection_diagnostics()
    assert report["title"] == "No readable video"
    assert report["rows"]["Detected title"] == "—"
    old = ctrl._account_generation
    ctrl.switch_anilist_account("Bob")
    ctrl._tick_extension([("tab-1", _payload())], old)
    assert ctrl.detection_diagnostics()["rows"]["Detected title"] == "—"
    assert ctrl._current is None


def test_diagnostics_distinguish_browser_offline_paused_and_lookup_error(tmp_path, app, monkeypatch):
    from src.anime.anilist import AniListError
    ctrl = make_controller(tmp_path)
    monkeypatch.setattr(ctrl, "_ensure_chrome", lambda: False)
    ctrl._tick()
    assert ctrl.detection_diagnostics()["title"] == "Browser not connected"
    ctrl.cfg.set(detection_enabled=False)
    monkeypatch.setattr(ctrl.chrome, "is_available", lambda: False)
    ctrl._tick()
    assert "paused" in ctrl.detection_diagnostics()["title"]
    ctrl.cfg.set(detection_enabled=True)
    def failed(*args, **kwargs):
        raise AniListError("private server response")
    monkeypatch.setattr(ctrl.anilist, "search_media", failed)
    ctrl._tick_extension([("tab", _payload())])
    assert "AniList unavailable" in ctrl.detection_diagnostics()["title"]
    assert "private server response" not in str(ctrl.detection_diagnostics())
    ctrl._tick_extension([("tab", _payload())])
    assert "AniList unavailable" in ctrl.detection_diagnostics()["title"]  # retry cooldown


def test_library_refresh_coalesces_requests_and_marks_freshness(tmp_path, app, monkeypatch):
    from types import SimpleNamespace
    ctrl = make_controller(tmp_path)
    ctrl.switch_anilist_account("Alice")
    jobs, payloads = [], []
    class QueuedThread:
        def __init__(self, target, **kwargs):
            self.target = target
        def start(self):
            jobs.append(self.target)
    monkeypatch.setattr("src.core.controller.threading.Thread", QueuedThread)
    monkeypatch.setattr("src.core.controller.AniListClient", lambda **kwargs: SimpleNamespace(
        fetch_user_list=lambda name: [], _session=SimpleNamespace(close=lambda: None)))
    ctrl.bridge.library_loaded.connect(payloads.append)
    ctrl.refresh_library(); ctrl.refresh_library()
    assert len(jobs) == 1
    jobs.pop()()
    assert payloads[-1]["fetched_at"] > 0
    assert payloads[-1]["generation"] == ctrl._account_generation
    ctrl.refresh_library()
    assert len(jobs) == 1
    ctrl.switch_anilist_account("Bob")
    jobs.pop()()
    assert len(payloads) == 1
    assert not ctrl._library_fetches


def test_episode_completion_requires_ninety_percent():
    from src.browser.detectors import VideoState

    assert not Controller._episode_complete(
        VideoState(has_video=True, current_time=899, duration=1000)
    )
    assert Controller._episode_complete(
        VideoState(has_video=True, current_time=900, duration=1000)
    )
    assert not Controller._episode_complete(
        VideoState(has_video=True, current_time=10, duration=1000, ended=True)
    )


def test_anilist_sync_threshold_deduplication_and_token_change(tmp_path, app, monkeypatch):
    from types import SimpleNamespace
    from src.anime.anilist import Media
    from src.browser.detectors import Detection
    from src.core.controller import CurrentSession

    ctrl = make_controller(tmp_path)
    ctrl.switch_anilist_account("Alice")
    ctrl.cfg.set(anilist_sync_enabled=True, anilist_access_token="first", anilist_sync_account="Alice")
    calls = []

    class ImmediateThread:
        def __init__(self, target, **kwargs):
            self.target = target

        def start(self):
            self.target()

    def client(access_token):
        return SimpleNamespace(
            sync_progress=lambda *args, **kwargs: calls.append((access_token, args)),
            _session=SimpleNamespace(close=lambda: None),
        )

    monkeypatch.setattr("src.core.controller.threading.Thread", ImmediateThread)
    monkeypatch.setattr("src.core.controller.AniListClient", client)
    video = VideoState(has_video=True, current_time=899, duration=1000)
    session = CurrentSession(Detection("site", "url", episode=1, video=video),
                             Media(id=42, episodes=12), 100, 0, "episode")
    ctrl._maybe_sync_anilist(session, video)
    assert not calls
    video.current_time = 900
    ctrl._maybe_sync_anilist(session, video)
    assert not calls  # Seeking to the end alone is not measured completion.
    from src.core.timeline import Timeline
    from src.core.private_store import PrivateStore
    from src.core.media import MediaKey
    timeline = Timeline(PrivateStore(tmp_path / "private.sqlite3", "Alice"))
    for start in range(0, 900, 20):
        timeline.record(MediaKey("ANIME", 42), "1", 1000, (start, start+20, 20))
    ctrl._maybe_sync_anilist(session, video)
    ctrl._maybe_sync_anilist(session, video)
    assert calls == [("first", (42, 1, 12))]
    ctrl.cfg.set(anilist_access_token="second", anilist_sync_enabled=False)
    ctrl._maybe_sync_anilist(session, video)
    assert len(calls) == 1
    ctrl.cfg.set(anilist_sync_enabled=True)
    ctrl._maybe_sync_anilist(session, video)
    assert len(calls) == 1  # a refreshed token for the same owner must not duplicate progress


def test_complete_rewatch_neither_enqueues_nor_completes_first_viewing(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media
    from src.browser.detectors import Detection
    from src.core.controller import CurrentSession
    from src.core.media import MediaKey
    from src.core.private_store import PrivateStore
    from src.core.timeline import Timeline, coverage

    ctrl = make_controller(tmp_path)
    ctrl.switch_anilist_account("Alice")
    ctrl.cfg.set(anilist_sync_enabled=True, anilist_access_token="test", anilist_sync_account="Alice")
    timeline = Timeline(PrivateStore(ctrl.private_path, "Alice"))
    key = MediaKey("ANIME", 42)
    video = VideoState(has_video=True, current_time=95, duration=100)
    session = CurrentSession(Detection("site", "url", episode=2, video=video),
                             Media(id=42, episodes=12), 100, 0, "episode")
    monkeypatch.setattr(ctrl, "_retry_pending_episodes", lambda: pytest.fail("Unexpected AniList sync"))
    timeline.record(key, "2", 100, (0, 10, 10))
    cycle = timeline.start_cycle(key)
    for start in range(0, 100, 20):
        timeline.record(key, "2", 100, (start, start+20, 20))
    ctrl._maybe_sync_anilist(session, video)
    timeline.select_cycle(key, "first")
    ctrl._maybe_sync_anilist(session, video)
    assert coverage(timeline.episode(key, "2", cycle)) == 1
    assert coverage(timeline.episode(key, "2")) == .1
    assert not ctrl.sync_status()["pending"]


def test_failed_episode_can_retry_after_leaving_tab(tmp_path, app, monkeypatch):
    from types import SimpleNamespace
    from src.anime.anilist import Media
    from src.browser.detectors import Detection
    from src.core.controller import CurrentSession

    ctrl = make_controller(tmp_path)
    ctrl.switch_anilist_account("Alice")
    ctrl.cfg.set(anilist_access_token='token', anilist_sync_enabled=True, anilist_sync_account='Alice')
    calls = []
    class ImmediateThread:
        def __init__(self, target, **kw): self.target = target
        def start(self): self.target()
    def update(*args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            raise RuntimeError('offline')
        return True
    monkeypatch.setattr('src.core.controller.threading.Thread', ImmediateThread)
    monkeypatch.setattr('src.core.controller.AniListClient', lambda **kw: SimpleNamespace(
        sync_progress=update, _session=SimpleNamespace(close=lambda: None)))
    video = VideoState(has_video=True, duration=1000, current_time=950)
    session = CurrentSession(Detection('site', 'url', episode=5, video=video),
                             Media(id=20, title_romaji='Naruto', episodes=220), 100, 0, 'key')
    from src.core.timeline import Timeline
    from src.core.private_store import PrivateStore
    from src.core.media import MediaKey
    timeline = Timeline(PrivateStore(tmp_path / "private.sqlite3", "Alice"))
    for start in range(0, 900, 20):
        timeline.record(MediaKey("ANIME", 20), "5", 1000, (start, start+20, 20))
    ctrl._maybe_sync_anilist(session, video)
    assert ctrl.sync_status()['pending'] == ['Naruto · Episode 5']
    assert ctrl.sync_status()['error'] == 'AniList unavailable; retry queued.'
    ctrl._current = None
    ctrl._retry_pending_episodes()  # cooldown still applies
    assert len(calls) == 1
    ctrl.switch_anilist_account("Bob")
    ctrl.cfg.set(anilist_access_token='other', anilist_sync_account="Bob")
    ctrl._retry_pending_episodes(force=True)
    assert len(calls) == 1  # never send another account's pending episode
    ctrl.switch_anilist_account("Alice")
    ctrl.cfg.set(anilist_access_token='token', anilist_sync_account="Alice")
    ctrl._retry_pending_episodes(force=True)
    assert len(calls) == 2
    assert not ctrl.sync_status()['pending']
    assert not ctrl.sync_status()['error']
    assert ctrl.sync_status()['last_success'] > 0


def test_presence_options_and_pause_with_label_hidden(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media
    from src.browser.detectors import Detection
    from src.core.controller import CurrentSession
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(rpc_enabled=True, discord_application_id='123', presence_episode_names=False,
                 presence_cover_art=False, presence_airing_dates=False, presence_paused_label=False)
    video = VideoState(has_video=True, current_time=60, duration=0, paused=False)
    detection = Detection('ani.pm', 'url', episode=3, video=video, episode_title='Episode name')
    media = Media(id=1, title_romaji='Anime', episodes=12, cover_large='https://example.com/cover.jpg',
                  next_airing_at=int(time.time())+3600, next_airing_episode=4)
    ctrl._current = CurrentSession(detection, media, 100, time.time(), 'key')
    sent = []
    monkeypatch.setattr(ctrl, '_send_rpc', lambda *args: sent.append(args))
    ctrl._sync_presence()
    assert sent[-1][1] == 'Episode 3 of 12'
    assert sent[-1][2] is None
    video.paused = True
    ctrl._sync_presence()
    assert len(sent) == 2  # identical text still clears the timer immediately
    assert sent[-1][4] is None and sent[-1][5] is None
    ctrl.cfg.set(presence_episode_names=True, presence_cover_art=True)
    ctrl._sync_presence()
    assert 'Episode name' in sent[-1][1]
    assert sent[-1][2] == media.cover_large


@pytest.mark.parametrize("paused", [True, False])
def test_anipm_episode_reaches_discord_and_updates_on_navigation(tmp_path, app, monkeypatch, paused):
    from src.anime.anilist import Media
    import src.core.controller as controller_module

    monkeypatch.setattr(controller_module, "APP_DIR", tmp_path)
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(rpc_enabled=True, rpc_broadcast="discord", discord_application_id="123")
    monkeypatch.setattr(ctrl, "_resolve_anime", lambda detection: (
        Media(id=20, title_romaji="NARUTO", episodes=220), 100,
    ))
    sent = []
    monkeypatch.setattr(ctrl, "_send_rpc", lambda *args: sent.append(args))
    payload = {
        "url": "https://ani.pm/anime/naruto-123?ep=e1.opaque",
        "title": "Watch NARUTO · ani.pm", "episode": 5,
        "episodeTitle": "A named episode",
        "video": {"hasVideo": True, "currentTime": 557, "duration": 1361, "paused": paused},
    }
    ctrl._tick_extension([("ani-tab", payload)])
    assert ctrl._current.detection.episode == 5
    assert "Episode 5" in sent[-1][1]
    assert "Episode 5 of 220 · A named episode" in sent[-1][1]
    if paused:
        assert "Paused" in sent[-1][1]
    payload.update(episode=6, episodeTitle="Next episode name", url="https://ani.pm/anime/naruto-123?ep=e1.next")
    ctrl._tick_extension([("ani-tab", payload)])
    assert ctrl._current.detection.episode == 6
    assert "Episode 6" in sent[-1][1]
    assert "Next episode name" in sent[-1][1]
    assert "A named episode" not in sent[-1][1]
    payload.update(episodeTitle="")
    ctrl._tick_extension([("ani-tab", payload)])
    assert "Next episode name" not in sent[-1][1]


def test_anipm_browser_metadata_readers():
    import shutil
    import subprocess
    from pathlib import Path
    from src.core.controller import PAGE_INFO_JS

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js required for extension JavaScript regression checks")
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [node, str(root / "tests" / "extension_metadata.cjs")],
        input=PAGE_INFO_JS, encoding="utf-8", capture_output=True, cwd=root, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_netflix_report_to_presence_and_ambiguous_season(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(rpc_enabled=True, discord_application_id="12345678901234567")
    searches, sent = [], []
    def search(term, per_page):
        searches.append(term)
        return [Media(16498, title_english="Attack on Titan", episodes=25, cover_large="https://example.org/art")]
    monkeypatch.setattr(ctrl.anilist, "search_media", search)
    monkeypatch.setattr(ctrl, "_update_rpc", lambda *args: sent.append(args[-1]))
    tab = dict(_payload(), tab="1", url="https://www.netflix.com/watch/100", title="Netflix")
    corrections = []
    ctrl.bridge.match_pending.connect(corrections.append)
    ctrl._tick_extension([("1",tab)])
    assert not searches and ctrl._current is None
    assert corrections and corrections[0]["url"] == tab["url"]
    assert "Missing player labels" in ctrl.detection_diagnostics()["rows"]["Netflix"]
    tab["netflix"] = {"method":"player","title":"Attack on Titan","label":"S1:E2 A new day"}
    ctrl.extension.report({"tabs":[tab,dict(tab,tab="2",sampleAgeMs=14000),
        dict(tab,tab="3",focused=False,visibility="hidden",title="Other",netflix={})]})
    assert len(ctrl.extension.live_tabs())==2
    ctrl._tick_extension(ctrl.extension.live_tabs())
    assert ctrl._current.media.id==16498 and ctrl._current.detection.episode==2
    assert ctrl._current.detection.episode_title=="A new day"
    assert sent and sent[0]["end"] and ctrl._ui_payload()["cover_url"].endswith("/art")
    assert ctrl.recent.items()[0]["episode"]==2
    assert not ctrl.sync_status()["pending"]
    tab["netflix"]["label"]="S2:E1"
    ctrl._tick_extension([("1",tab)])
    assert ctrl._current is None and len(sent)==1
    assert ctrl._diagnostic["stage"]=="ambiguous"
    tab["netflix"]["title"]="Live action news"
    ctrl._tick_extension([("1",tab)])
    assert ctrl._current is None and len(sent)==1
    movie = Media(42,title_english="Example Movie",format="MOVIE",episodes=1)
    monkeypatch.setattr(ctrl.anilist, "search_media", lambda *a,**kw:[movie])
    tab["netflix"]={"title":"Example Movie","method":"movie"}
    ctrl._tick_extension([("1",tab)])
    assert ctrl._current.media.id==42 and ctrl._current.detection.episode==1
    tab.update(url="https://www.netflix.com/watch/103", netflix={})
    ctrl.set_manual_override(tab["url"], "Example Movie", 1)
    ctrl._tick_extension([("1",tab)])
    assert ctrl._current.detection.corrected and ctrl._current.media.id == 42
    tab["url"] = "https://www.netflix.com/watch/104"
    ctrl._tick_extension([("1",tab)])
    assert ctrl._current is None


def test_controller_skips_navigation_page(tmp_path, app, monkeypatch):
    """A site home page autoplays a trailer <video>, so it looks like a real
    tab - but it must not produce a session (no anime is being identified)."""
    ctrl = make_controller(tmp_path)
    calls = {"n": 0}

    def fragile(detection):
        calls["n"] += 1
        raise AssertionError("must not resolve on a home page")

    monkeypatch.setattr(ctrl, "_resolve_anime", fragile)

    home_payload = {
        "url": "https://miruro.example/",
        "title": "Miruro · Watch Free Anime Online · Stream Subbed & Dubbed Anime in HD",
        "visibility": "visible",
        "focused": True,
        "video": {"hasVideo": True, "paused": False},
    }
    ctrl._tick_extension([("tab-home", home_payload)])

    assert ctrl._current is None
    assert calls["n"] == 0


def test_negative_anilist_cache_skips_repeat_search(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media

    ctrl = make_controller(tmp_path)
    searches = {"n": 0}

    class FakeAniListSearch:
        def search_media(self, term, per_page=5):
            searches["n"] += 1
            return []

    fake = FakeAniListSearch()
    ctrl.anilist = fake

    class FakeDetection:
        anilist_id = None
        cleaned_title = "Totally Imaginary Anime Series XYZ"
        raw_title = ""

    first = ctrl._resolve_anime(FakeDetection())
    assert first == (None, 0.0)
    n_after_first = searches["n"]
    assert n_after_first >= 1

    second = ctrl._resolve_anime(FakeDetection())
    assert second == (None, 0.0)
    assert searches["n"] == n_after_first  # cached miss - no repeat API call


def test_negative_anilist_cache_expires(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)

    class FakeAniListSearch:
        def search_media(self, term, per_page=5):
            searches["n"] += 1
            return []

    searches = {"n": 0}
    ctrl.anilist = FakeAniListSearch()

    class FakeDetection:
        anilist_id = None
        cleaned_title = "Another Unmatchable Title Here"
        raw_title = ""

    ctrl._resolve_anime(FakeDetection())
    n_after_first = searches["n"]
    assert n_after_first >= 1
    key = "another unmatchable title here"
    assert key in ctrl._anilist_miss

    # Force the miss to expire, then the next query hits the API again.
    ctrl._anilist_miss[key] = time.time() - 1000.0
    ctrl._resolve_anime(FakeDetection())
    assert searches["n"] > n_after_first


def test_sync_presence_timestamps_anchor_to_position(tmp_path, app, monkeypatch):
    """Seeking must not shrink the episode: end - start always equals the real
    duration because both timestamps are anchored to the video position, not to
    the wall-clock moment the session started."""
    from src.browser.detectors import Detection
    from src.core.controller import CurrentSession

    ctrl = make_controller(tmp_path)
    cfg = ctrl.cfg.data
    cfg.rpc_enabled = True
    cfg.rpc_broadcast = "discord"
    cfg.discord_application_id = "1111111111"

    sent = {}

    def fake_send(details, state, cover, title, start, end, buttons):
        sent.update(details=details, state=state, start=start, end=end)

    monkeypatch.setattr(ctrl, "_send_rpc", fake_send)
    monkeypatch.setattr(ctrl, "_set_discord_status", lambda *a, **k: None)

    def make_session(position):
        detection = Detection(
            website="GoGoAnime",
            url="https://gogoanime.example/watch/demon-slayer-episode-5",
            raw_title="Demon Slayer - Watch Episode 5",
            cleaned_title="Demon Slayer",
            episode=5,
            video=VideoState(has_video=True, current_time=position, duration=1440.0, paused=False),
        )
        return CurrentSession(detection, None, 100.0, time.time() - 120.0, "key")

    ctrl._current = make_session(0.0)
    ctrl._last_sent = None
    ctrl._sync_presence()
    start0, end0 = sent["start"], sent["end"]
    assert end0 - start0 == 1440  # full 24-minute episode

    # Jump to the halfway mark (12:00) - the reported glitch.
    ctrl._current = make_session(720.0)
    sent.clear()
    ctrl._sync_presence()
    start1, end1 = sent["start"], sent["end"]
    assert end1 - start1 == 1440  # still the full 24 minutes
    assert abs((int(time.time()) - start1) - 720) < 3  # elapsed tracks the position


@pytest.mark.parametrize("duration", [1200, 0])
def test_pause_clears_timestamps_and_resume_restores_playhead(tmp_path, app, monkeypatch, duration):
    from types import SimpleNamespace
    from src.browser.detectors import Detection
    from src.core.controller import CurrentSession

    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(rpc_enabled=True, rpc_broadcast="both", discord_application_id="123")
    rpc, vencord = [], []
    ctrl.discord = SimpleNamespace(is_connected=True, update=lambda **kw: rpc.append(kw))
    ctrl.vencord = SimpleNamespace(send=lambda activity, signature, current: current() and (vencord.append(activity) or True))
    clock = [2000]
    monkeypatch.setattr("src.core.controller.time.time", lambda: clock[0])
    video = VideoState(has_video=True, current_time=300, duration=duration, paused=False)
    detection = Detection("ani.pm", "https://ani.pm/anime/naruto?ep=opaque",
                          cleaned_title="Naruto", episode=5, video=video)
    ctrl._current = CurrentSession(detection, None, 100, 1500, "naruto-5")

    ctrl._sync_presence()
    assert "start" in rpc[-1]
    assert "start" in vencord[-1]["timestamps"]

    video.paused = True
    clock[0] += 1
    ctrl._sync_presence()
    assert len(rpc) == len(vencord) == 2  # pause bypasses the normal throttle
    assert "start" not in rpc[-1] and "end" not in rpc[-1]
    assert "timestamps" not in vencord[-1]
    assert rpc[-1]["state"] == "Paused · Episode 5"

    clock[0] += 60
    ctrl._sync_presence()
    assert "start" not in rpc[-1] and "timestamps" not in vencord[-1]

    video.paused = False
    clock[0] += 1
    ctrl._sync_presence()
    assert rpc[-1]["state"] == "Episode 5"
    if duration:
        assert clock[0] - rpc[-1]["start"] == 300
        assert rpc[-1]["end"] - rpc[-1]["start"] == duration
        assert vencord[-1]["timestamps"] == {"start": rpc[-1]["start"], "end": rpc[-1]["end"]}
    else:
        assert rpc[-1]["start"] == 1500
        assert "end" not in rpc[-1]


def test_library_sections_group_by_status(tmp_path, app):
    from src.anime.anilist import Media

    ctrl = make_controller(tmp_path)
    media = Media(id=1, title_romaji="Show A", episodes=12, cover_large="https://c/a.jpg")
    entries = [
        {"media": media, "status": "CURRENT", "progress": 5},
        {"media": media, "status": "PLANNING", "progress": 0},
        {"media": media, "status": "COMPLETED", "progress": 12},
        {"media": media, "status": "PAUSED", "progress": 3},
        {"media": media, "status": "DROPPED", "progress": 1},
    ]
    sections = ctrl._build_library_sections(entries)
    assert sections["Watching"][0]["progress"] == 5
    assert sections["Planning"][0]["progress"] == 0
    assert sections["Completed"][0]["progress"] == 12
    assert sections["Paused"][0]["progress"] == 3
    assert sections["Dropped"][0]["progress"] == 1
    assert sections["Watching"][0]["anilist_id"] == 1
    assert sections["Watching"][0]["title"] == "Show A"


def test_refresh_library_emits_sections(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media

    ctrl = make_controller(tmp_path)
    ctrl._active_account = "someone"

    class FakeAniList:
        def __init__(self, **kwargs):
            self._session = type("Session", (), {"close": lambda self: None})()
        def fetch_user_list(self, username):
            media = Media(id=7, title_romaji="Show B", episodes=24)
            return [{"media": media, "status": "CURRENT", "progress": 9}]

    monkeypatch.setattr("src.core.controller.AniListClient", FakeAniList)

    class Capture:
        def __init__(self):
            self.calls = []

        def emit(self, *args):
            self.calls.append(args)

    cap = Capture()
    monkeypatch.setattr(ctrl.bridge, "library_loaded", cap)
    ctrl.refresh_library()

    deadline = time.time() + 5
    while not cap.calls and time.time() < deadline:
        time.sleep(0.05)
    assert cap.calls, "library_loaded never emitted"
    payload = cap.calls[0][0]
    assert payload["username"] == "someone"
    watching = payload["sections"]["Watching"]
    assert watching and watching[0]["title"] == "Show B"
    assert watching[0]["progress"] == 9


def test_library_edit_stays_with_original_account_and_preserves_history(tmp_path, app, monkeypatch):
    ctrl=make_controller(tmp_path)
    ctrl.switch_anilist_account("Alice")
    ctrl.cfg.set(anilist_access_token="token")
    old_log=ctrl.watchlog
    old_log.add("Example",3,"site","","",120,media_id=42)
    old_log.set_anilist_sections({"Planning":[{"title":"Example","anilist_id":42,"progress":3}]})
    results=[]
    ctrl.bridge.library_changed.connect(results.append)
    class Client:
        def __init__(self,**kwargs):
            self._session=type("Session",(),{"close":lambda self:None})()
        def change_list_status(self,identity,status,account):
            assert (identity,status,account)==(42,"REPEATING","Alice")
            ctrl.switch_anilist_account("Bob")
            return {"status":"REPEATING","progress":3}
    class Thread:
        def __init__(self,target,**kwargs):self.target=target
        def start(self):self.target()
    monkeypatch.setattr("src.core.controller.AniListClient",Client)
    monkeypatch.setattr("src.core.controller.threading.Thread",Thread)
    ctrl.change_library_status({"anilist_id":42,"title":"Example"},"REPEATING")
    assert results[-1]["account"]=="Alice" and "refresh AniList" in results[-1]["error"]
    assert old_log.anilist_sections()["Planning"][0]["progress"]==3
    assert not ctrl.watchlog.anilist_sections()
    assert sum(old_log.days().values())==120


def test_episode_edit_persists_only_after_confirmation_and_supports_undo(tmp_path,app,monkeypatch):
    ctrl=make_controller(tmp_path)
    ctrl.switch_anilist_account("Alice");ctrl.cfg.set(anilist_access_token="token")
    entry={"anilist_id":42,"title":"Example","progress":8,"status":"CURRENT"}
    ctrl.watchlog.set_anilist_sections({"Watching":[entry]})
    ctrl.watchlog.add("Example",8,"site","","",120,media_id=42)
    results=[];ctrl.bridge.library_changed.connect(results.append)
    class Client:
        fail=False
        def __init__(self,**kwargs):self._session=type("Session",(),{"close":lambda _:None})()
        def change_episode_progress(self,identity,episode,watched,account,restore):
            if self.fail:raise RuntimeError("Offline")
            assert (identity,episode,watched,account)==(42,6,False,"Alice")
            return {"progress":8 if restore else 5,"status":"CURRENT",
                    "previous":{"progress":8,"status":"CURRENT","exists":True}}
    class Thread:
        def __init__(self,target,**kwargs):self.target=target
        def start(self):self.target()
    monkeypatch.setattr("src.core.controller.AniListClient",Client)
    monkeypatch.setattr("src.core.controller.threading.Thread",Thread)
    Client.fail=True;ctrl.change_episode_progress(entry,6,False)
    assert results[-1]["error"]=="Offline" and not ctrl.watchlog.progress_edit(42)
    assert ctrl.watchlog.anilist_sections()["Watching"][0]["progress"]==8
    Client.fail=False;ctrl.change_episode_progress(entry,6,False)
    assert ctrl.watchlog.anilist_sections()["Watching"][0]["progress"]==5
    assert ctrl.watchlog.progress_edit(42)["progress"]==5
    ctrl.change_episode_progress(entry,6,False,results[-1]["undo"])
    assert ctrl.watchlog.anilist_sections()["Watching"][0]["progress"]==8
    assert ctrl.watchlog.progress_edit(42) is None
    assert sum(ctrl.watchlog.days().values())==120


def test_sync_anilist_prefers_token_and_emits(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media

    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(anilist_access_token="tok", anilist_username="someone")
    ctrl._active_account = "someone"

    seen = {}

    class FakeAniList:
        def __init__(self, access_token=""):
            seen["token"] = access_token
            self._session = type("S", (), {"close": lambda self: None})()

        def fetch_viewer_list(self):
            seen["method"] = "viewer"
            media = Media(id=5, title_romaji="Pull Show", episodes=12)
            return ([{"media": media, "status": "CURRENT", "progress": 3}], "Alice")

        def fetch_user_list(self, username):
            seen["method"] = "public"
            return []

    monkeypatch.setattr("src.core.controller.AniListClient", FakeAniList)

    class Capture:
        def __init__(self):
            self.calls = []

        def emit(self, *args):
            self.calls.append(args)

    synced, library = Capture(), Capture()
    monkeypatch.setattr(ctrl.bridge, "anilist_synced", synced)
    monkeypatch.setattr(ctrl.bridge, "library_loaded", library)

    ctrl.sync_anilist()

    deadline = time.time() + 5
    while not synced.calls and time.time() < deadline:
        time.sleep(0.05)
    assert synced.calls, "anilist_synced never emitted"
    assert seen["token"] == "tok"
    assert seen["method"] == "viewer"  # token path, not the public username
    assert synced.calls[0][0]["account"] == "Alice"
    assert synced.calls[0][0]["titles"] == 1
    # The pull also refreshes the Library tab from the same fetch.
    assert library.calls, "library_loaded never emitted"
    assert library.calls[0][0]["sections"]["Watching"][0]["progress"] == 3


def test_sync_anilist_without_account_reports(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    ctrl.cfg.set(anilist_access_token="", anilist_username="")
    ctrl._active_account = ""

    class Capture:
        def __init__(self):
            self.calls = []

        def emit(self, *args):
            self.calls.append(args)

    synced = Capture()
    monkeypatch.setattr(ctrl.bridge, "anilist_synced", synced)
    ctrl.sync_anilist()
    assert synced.calls
    assert "No AniList account" in synced.calls[0][0]["message"]


def test_activity_refresh_preserves_cache_on_failure_and_throttles(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    ctrl.switch_anilist_account("Alice")
    ctrl.watchlog.set_activity({"items": [], "fetched_at": 1})
    attempts = []
    class Client:
        def __init__(self, **kwargs):
            self._session = type("Session", (), {"close": lambda self: None})()
        def fetch_user_activity(self, account, **kwargs):
            attempts.append(account)
            raise RuntimeError("offline")
    class Thread:
        def __init__(self, target, **kwargs): self.target = target
        def start(self): self.target()
    monkeypatch.setattr("src.core.controller.AniListClient", Client)
    monkeypatch.setattr("src.core.controller.threading.Thread", Thread)
    ctrl.refresh_activity_stats()
    ctrl.refresh_activity_stats()
    assert attempts == ["Alice"]
    assert ctrl.watchlog.activity() == {"items": [], "fetched_at": 1}
    ctrl.refresh_activity_stats(force=True)
    assert attempts == ["Alice", "Alice"]


def test_activity_refresh_ignores_result_after_profile_switch(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    ctrl.switch_anilist_account("Alice")
    old_log = ctrl.watchlog
    pending = []
    class Client:
        def __init__(self, **kwargs):
            self._session = type("Session", (), {"close": lambda self: None})()
        def fetch_user_activity(self, account, **kwargs):
            return {"items": [], "account": account, "fetched_at": time.time()}
    class Thread:
        def __init__(self, target, **kwargs): pending.append(target)
        def start(self): pass
    monkeypatch.setattr("src.core.controller.AniListClient", Client)
    monkeypatch.setattr("src.core.controller.threading.Thread", Thread)
    ctrl.refresh_activity_stats()
    ctrl.switch_anilist_account("Bob")
    pending[0]()
    assert ctrl.watchlog.activity() == {}
    assert old_log.activity() == {}


def test_remove_history_aliases_and_clear_feed_are_persistent(tmp_path, app):
    from test_history import snapshot
    from src.core.watchlog import WatchLog
    ctrl = make_controller(tmp_path)
    ctrl.watchlog.set_activity(snapshot())
    ctrl.recent.add({"title": "naruto", "episode": 1, "website": "A"})
    ctrl.recent.add({"title": " NARUTO ", "episode": 1, "website": "B"})
    combined = ctrl.watchlog.history(ctrl.recent.items())
    ctrl.remove_recent_entry(next(e for e in combined if e["episode"] == 1))
    assert ctrl.recent.items() == []
    assert {e["episode"] for e in ctrl.watchlog.history([])} == {2, 3}
    ctrl.clear_recent()
    assert WatchLog(ctrl.watchlog._path).history([]) == []
    assert len(ctrl.watchlog.analytics()["episodes"]) == 3


def test_current_season_mapping():
    from datetime import date

    from src.core.controller import Controller

    assert Controller._current_season(date(2026, 1, 15)) == ("WINTER", 2026)
    assert Controller._current_season(date(2026, 5, 1)) == ("SPRING", 2026)
    assert Controller._current_season(date(2026, 8, 16)) == ("SUMMER", 2026)
    assert Controller._current_season(date(2026, 12, 1)) == ("FALL", 2026)


def test_build_calendar_entries_marks_library(tmp_path, app):
    from src.anime.anilist import Media

    ctrl = make_controller(tmp_path)
    seasonal = [
        Media(id=1, title_romaji="Airs Soon", next_airing_at=100, next_airing_episode=2),
        Media(id=2, title_romaji="No Date", next_airing_at=None),
    ]
    library = [{"media": Media(id=1, title_romaji="Airs Soon"), "status": "CURRENT", "progress": 1}]
    entries = ctrl._build_calendar_entries(seasonal, library)
    assert entries[0]["anilist_id"] == 1  # soonest-to-air first
    assert entries[0]["in_library"] is True
    assert entries[0]["library_status"] == "CURRENT"
    assert entries[1]["anilist_id"] == 2
    assert entries[1]["in_library"] is False


def test_refresh_calendar_emits_entries(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media

    ctrl = make_controller(tmp_path)
    ctrl._active_account = "someone"

    class FakeAniList:
        def fetch_seasonal(self, season, year):
            return [Media(id=3, title_romaji="Seasonal Hit", next_airing_at=500, next_airing_episode=1)]

        def fetch_user_list(self, username):
            return []

    ctrl.anilist = FakeAniList()

    class Capture:
        def __init__(self):
            self.calls = []

        def emit(self, *args):
            self.calls.append(args)

    cap = Capture()
    monkeypatch.setattr(ctrl.bridge, "calendar_loaded", cap)
    ctrl.refresh_calendar()

    deadline = time.time() + 5
    while not cap.calls and time.time() < deadline:
        time.sleep(0.05)
    assert cap.calls, "calendar_loaded never emitted"
    payload = cap.calls[0][0]
    from src.core.controller import Controller

    season, year = Controller._current_season()
    assert payload["season"] == f"{season} {year}"
    assert payload["entries"][0]["title"] == "Seasonal Hit"


def test_now_playing_snapshot_flow(tmp_path, app, monkeypatch):
    """A live session yields an active snapshot; privacy/adult rules apply."""
    from src.anime.anilist import Media
    from src.browser.detectors import Detection

    ctrl = make_controller(tmp_path)
    detection = Detection(
        website="gogoanime",
        url="https://gogoanime.example/watch/demon-slayer-episode-5",
        raw_title="Demon Slayer - Watch Episode 5",
        cleaned_title="Demon Slayer",
        episode=5,
        video=VideoState(has_video=True, current_time=45.0, duration=1200.0, paused=False),
    )
    media = Media(id=9, title_romaji="Demon Slayer", episodes=26,
                  cover_extra_large="https://cdn.example/c.jpg", site_url="https://anilist.co/anime/9")
    ctrl._current = type("S", (), {"detection": detection, "media": media})()

    snap = ctrl.now_playing()
    assert snap["active"] is True
    assert snap["title"] == "Demon Slayer"
    assert snap["status"] == "playing"
    assert snap["position"] == 45.0
    assert snap["duration"] == 1200.0
    assert snap["cover"] == "https://cdn.example/c.jpg"
    assert snap["episode"] == 5
    assert snap["version"] == __version__

    # Privacy mode -> fully idle.
    ctrl.cfg.set(privacy_mode=True)
    assert ctrl.now_playing()["active"] is False
    ctrl.cfg.set(privacy_mode=False)

    # hide_adult_content + adult media -> playback visible, identity withheld.
    adult = Media(id=10, title_romaji="Ecchi Show", is_adult=True,
                  cover_extra_large="https://cdn.example/a.jpg")
    ctrl._current = type("S", (), {"detection": detection, "media": adult})()
    ctrl.cfg.set(hide_adult_content=True)
    snap = ctrl.now_playing()
    assert snap["active"] is True
    assert snap["title"] == ""
    assert snap["cover"] == ""
    assert snap["hidden"] is True

    # No session -> idle.
    ctrl._current = None
    assert ctrl.now_playing()["active"] is False


def test_now_http_endpoints(tmp_path, app, monkeypatch):
    """GET /now.json and /now work over the real bridge server (no token)."""
    ctrl = make_controller(tmp_path)
    ctrl.extension.start()
    assert ctrl.extension.running

    def fake_snapshot():
        return {"active": True, "title": "Demon Slayer", "status": "playing"}

    ctrl.extension.now_provider = fake_snapshot

    try:
        port = ctrl.extension.bound_port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET", "/now.json")
            resp = conn.getresponse()
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
            assert body["title"] == "Demon Slayer"

            conn.request("GET", "/now")
            resp = conn.getresponse()
            assert resp.status == 200
            page = resp.read().decode("utf-8")
            assert "Now Playing" in page
            assert "/now.json" in page

            conn.request("GET", "/nope")
            assert conn.getresponse().status == 404
        finally:
            conn.close()
    finally:
        ctrl.extension.stop()


def test_vencord_presence_name_is_anime(tmp_path, app, monkeypatch):
    """The Discord activity must read "Watching Anime", not "Watching AniPresence"."""
    from src.browser.detectors import Detection
    from src.core.controller import CurrentSession

    ctrl = make_controller(tmp_path)
    cfg = ctrl.cfg.data
    cfg.rpc_enabled = True
    cfg.rpc_broadcast = "vencord"

    sent = {}

    def fake_send(activity, sig, current):
        assert current()
        sent.update(activity)
        return True

    monkeypatch.setattr(ctrl.vencord, "send", fake_send)
    monkeypatch.setattr(ctrl, "_set_discord_status", lambda *a, **k: None)

    detection = Detection(
        website="GoGoAnime",
        url="https://gogoanime.example/watch/demon-slayer-episode-5",
        raw_title="Demon Slayer - Watch Episode 5",
        cleaned_title="Demon Slayer",
        episode=5,
        video=VideoState(has_video=True, current_time=100.0, duration=1440.0, paused=False),
    )
    ctrl._current = CurrentSession(detection, None, 100.0, time.time() - 100.0, "key")
    ctrl._last_sent = None
    ctrl._sync_presence()
    assert sent.get("name") == "Anime"
    assert sent.get("details") == "Demon Slayer"  # no "Watching: " prefix


def test_prompt_match_emits_and_throttles(tmp_path, app, monkeypatch):
    from src.anime.anilist import Media
    from src.browser.detectors import Detection

    ctrl = make_controller(tmp_path)

    class Capture:
        def __init__(self):
            self.calls = []

        def emit(self, *args):
            self.calls.append(args)

    cap = Capture()
    monkeypatch.setattr(ctrl.bridge, "match_pending", cap)

    detection = Detection(
        website="gogoanime",
        url="https://gogoanime.example/watch/x",
        raw_title="X",
        cleaned_title="X",
        video=VideoState(),
    )
    results = [
        Media(id=1, title_romaji="One Piece", cover_large="https://c/op.jpg",
              site_url="https://anilist.co/anime/1"),
    ]
    ctrl._prompt_match(detection, results, "X", results[0], 55.0)
    assert len(cap.calls) == 1
    payload = cap.calls[0][0]
    assert payload["url"] == detection.url
    assert payload["confidence"] == 55
    assert payload["candidates"][0]["title"] == "One Piece"
    assert payload["candidates"][0]["is_current"] is True
    assert payload["candidates"][0]["cover"] == "https://c/op.jpg"

    ctrl._prompt_match(detection, results, "X", results[0], 55.0)
    assert len(cap.calls) == 1  # throttled to once per minute


def test_build_library_sections_includes_keywords(tmp_path, app):
    from src.anime.anilist import Media

    ctrl = make_controller(tmp_path)
    media = Media(id=1, title_romaji="Show A", episodes=12,
                  genres=["Action", "Drama"], mean_score=80)
    sections = ctrl._build_library_sections(
        [{"media": media, "status": "CURRENT", "progress": 5}]
    )
    entry = sections["Watching"][0]
    assert "show a" in entry["keywords"]
    assert "action" in entry["keywords"]
    assert "80" in entry["keywords"]


def test_full_http_roundtrip(tmp_path, app, monkeypatch):
    ctrl = make_controller(tmp_path)
    monkeypatch.setattr(ctrl, "_resolve_anime", lambda detection: (None, 0.0))
    ctrl.extension.start()
    assert ctrl.extension.running
    port = ctrl.extension.bound_port
    token = ctrl.extension.token
    assert token  # auto-generated and persisted

    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "POST",
            "/report",
            body=json.dumps({"tabs": [{"tab": "tab-9", **dict(_payload())}]}),
            headers={"Content-Type": "application/json", "X-AniPresence-Token": token},
        )
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 200

        tabs = ctrl.extension.live_tabs()
        assert len(tabs) == 1
        ctrl._tick_extension(tabs)
        assert ctrl._current is not None
        assert ctrl._current.detection.episode == 5
    finally:
        ctrl.extension.stop()
