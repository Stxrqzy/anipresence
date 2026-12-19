import json
from pathlib import Path

from src.browser.extension import ExtensionBridge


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
    bridge.report({'extensionVersion': '2.2.2', 'tabs': [
        {'tab': '1', 'url': 'https://ani.pm/anime/private', 'readerVersion': '1.6.2'}]})
    d = bridge.diagnostics()
    assert d['connected']
    assert d['version'] == d['expected'] == '2.2.2'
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
