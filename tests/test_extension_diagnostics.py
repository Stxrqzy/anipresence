import json
from pathlib import Path

from src.browser.extension import ExtensionBridge


def test_scoped_tab_and_command_routing_over_loopback():
    import http.client
    bridge = ExtensionBridge(0, "test-token")
    bridge.start()

    def send(family, tab, token=bridge.token):
        client = http.client.HTTPConnection("127.0.0.1", bridge.bound_port, timeout=3)
        try:
            client.request("POST", "/report", json.dumps({"tab": tab, "sampleAgeMs": 0}),
                           {"X-AniPresence-Token": token, "X-AniPresence-Browser": family})
            response = client.getresponse()
            if token != bridge.token:
                assert response.status == 403
                return
            return json.loads(response.read())
        finally:
            client.close()

    try:
        bridge.overlay_provider = lambda tabs: {key: {} for key, _ in tabs}
        bridge.desktop_actions_provider = bridge.developer_actions_provider = lambda: [
            {"tab": "Chrome:7"}, {"tab": "Edge:7"}]
        send("Brave", "Brave:7", "bad")
        assert not bridge.connected
        for family in ("Chrome", "Edge"):
            key = family + ":7"
            assert send(family, key) == {"overlays": {key: {}}, "desktopActions": [{"tab": key}],
                                         "developerActions": [{"tab": key}]}
        assert not send("Edge", "Chrome:7")["overlays"]
        assert {tab: item["browser"] for tab, item in bridge.live_tabs()} == {"Chrome:7": "Chrome", "Edge:7": "Edge"}
        send("Unrecognized Browser", "2")
        assert bridge.diagnostics()["browsers"] == ["Chrome", "Edge"]
        assert "Unrecognized" not in str(bridge.live_tabs())
    finally:
        bridge.stop()


def test_connection_clock_and_playback_clock_are_independent(monkeypatch):
    from src.config import Config
    from src.core.diagnostics import browser_connection
    now = [1000]
    monkeypatch.setattr("src.browser.extension.time.time", lambda: now[0])
    bridge = ExtensionBridge()
    def status():
        return browser_connection(Config(), bridge.diagnostics(), {}, started=990)["state"]
    bridge.report({"tab": "Edge:1", "sampleAgeMs": 0, "video": {"hasVideo": True}}, "Edge")
    assert status() == "Connected"
    now[0] += 13
    bridge.note_activity("Edge")
    assert status() == "Waiting for video" and not bridge.live_tabs()
    now[0] += 51
    assert status() == "Reconnecting"
    now[0] += 40
    assert status() == "Disconnected"
    bridge.note_activity("Edge")
    assert status() == "Waiting for video"


def test_idle_ping_does_not_prompt_for_an_update():
    from src.ui.extension_health import bridge_health
    bridge = ExtensionBridge()
    bridge.note_activity()
    assert "Connected. Open an episode" in bridge_health(bridge.diagnostics())


def test_netflix_sanitized_metadata():
    from src.browser.detectors import NetflixDetector, PageContext
    for title, labels, expected in json.loads((Path(__file__).parent/"fixtures/netflix.json").read_bytes()):
        result = NetflixDetector().detect(PageContext("https://www.netflix.com/watch/100",title,netflix=labels))
        assert ([result.cleaned_title,result.season,result.episode,result.episode_title] if result else None)==expected


def test_bridge_diagnostics_detects_stale_reader_and_worker(monkeypatch):
    clock = [1000]
    monkeypatch.setattr('src.browser.extension.time.time', lambda: clock[0])
    bridge = ExtensionBridge(token='do-not-expose')
    bridge.report({'extensionVersion': '2.2.3', 'tabs': [
        {'tab': '1', 'url': 'https://ani.pm/anime/private', 'readerVersion': '1.6.2'}]})
    d = bridge.diagnostics()
    assert d['connected']
    assert d['version'] == d['expected'] == '2.2.3'
    assert d['readers'] == ['1.6.2']
    assert 'do-not-expose' not in str(d) and 'private' not in str(d)
    bridge.report({'tabs': [{'tab': '1', 'url': 'url'}]})
    assert bridge.diagnostics()['version'] == ''
    assert bridge.diagnostics()['readers'] == ['unknown']
    clock[0] += 100
    assert not bridge.diagnostics()['connected']
    assert bridge.diagnostics()['readers'] == []


def test_expected_extension_version_matches_bundle():
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root/'browser-extension/manifest.json').read_text())
    assert ExtensionBridge().diagnostics()['expected'] == manifest['version']
    assert f'READER_VERSION = "{manifest["version"]}"' in (root/'browser-extension/content.js').read_text()
