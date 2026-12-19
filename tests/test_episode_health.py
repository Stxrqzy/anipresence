"""Public episode checks, offline. No fixtures can supply a browser destination."""
import json
from contextlib import contextmanager
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from anipresence_sdk.runtime import Runtime
from anipresence_sdk.templates import template
from src.browser import episode_health as tabs
from src.browser.detectors import PageContext
from src.core import episode_health as checks
from src.core.integrations import IntegrationManager, IntegrationRuntime, sdk_package


@pytest.mark.parametrize("body", [
    "Just a moment...", "Verify you are human", "Access denied", "Subscription required",
    "Sign in to watch", "This anime is currently unavailable.", "Not available in your region", "",
])
def test_no_url_only_success(body):
    sample = tabs.SAMPLES["animex"]
    with pytest.raises(tabs.Skipped):
        tabs._context(sample, dict(url=sample.url, title=sample.series+" Episode 1", body=body,
                                   episode=None, data={}, ready=True))


def test_request_guard_blocks_redirects_frames_and_external_scripts():
    socket = Mock()
    client = tabs._Browser(socket, lambda: False)
    client.dynamic = True
    client.sample = tabs.SAMPLES["animex"]
    client.requested = False

    def request(url, kind="Document", **extra):
        client._request(dict(requestId="x", request=dict(url=url, method="GET"), resourceType=kind, **extra))
        return json.loads(socket.send.call_args.args[0])["method"]

    assert request("https://example.com/") == "Fetch.failRequest"
    assert request("https://animex.one/login") == "Fetch.failRequest"
    assert request(client.sample.url, redirectedRequestId="old") == "Fetch.failRequest"
    assert request("https://animex.one.evil.site/_app/immutable/entry/app.js", "Script") == "Fetch.failRequest"
    assert request("https://animex.one/_app/immutable/entry/app.js", "Script") == "Fetch.continueRequest"
    assert request(client.sample.url) == "Fetch.continueRequest"
    for status in (302, 401, 403, 404, 500):
        with pytest.raises(tabs.Skipped):
            request(client.sample.url, responseStatusCode=status)


@pytest.mark.parametrize("failure", [None, tabs.Cancelled, tabs.Skipped, OSError])
def test_only_created_tab_closed_even_on_failure(monkeypatch, failure):
    client = tabs._Browser(Mock(), lambda: False)
    sample = tabs.SAMPLES["official-watchcartoononline"]
    calls = []

    def call(method, **args):
        calls.append((method, args))
        if method == "Target.createTarget":
            return {"targetId": "ours"}
        if method == "Target.attachToTarget":
            assert args["targetId"] == "ours"
            return {"sessionId": "owned-session"}
        if method == "Page.navigate":
            assert args["url"] == sample.url
            if failure:
                raise failure
            client.accepted = True
            return {"frameId": "frame"}
        if method == "Page.createIsolatedWorld":
            return {"executionContextId": 1}
        if method == "Runtime.evaluate":
            return {"result": {"value": dict(url=sample.url, title=sample.series, episode=1, body="Episode 1",
                                              ready=True, data={})}}

    monkeypatch.setattr(client, "_call", call)
    monkeypatch.setattr(client, "_close", call)
    if failure:
        with pytest.raises(failure):
            client.read("official-watchcartoononline", [])
    else:
        assert client.read("official-watchcartoononline", []).episode == 1
    assert [pair for pair in calls if pair[0].startswith("Target.")] == [
        ("Target.createTarget", {"url": "about:blank", "background": True}),
        ("Target.attachToTarget", {"targetId": "ours", "flatten": True}),
        ("Target.closeTarget", {"targetId": "ours"}),
    ]


def test_check_uses_enabled_trusted_installations_only(tmp_path, monkeypatch):
    manager = IntegrationManager(tmp_path / "db", "Alice")
    manager.action("official-wcofun", "disable")
    manager.action("official-anipm", "uninstall")
    rows = manager.available()
    manager.action("official-miruro", "disable")  # Installation changed during the run.
    called = []

    @contextmanager
    def browser(*_):
        def read(identity, plans):
            called.append(identity)
            if identity == "official-bilibili":
                raise tabs.Skipped("Region restricted.")
            return PageContext(tabs.SAMPLES[identity].url, "Attack on Titan", episode=2)

        yield Mock(read=read)

    monkeypatch.setattr(checks, "browser", browser)
    progress = []
    summary = checks.check_episodes(manager, rows, lambda: False, progress.append, 9222)
    assert called == ["official-watchcartoononline", "official-bilibili"]
    assert "0 matched" in summary and "1 no match" in summary and progress
    states = {r["package"]["id"]: r["episode_check"] for r in rows if r["is_installed"]}
    assert states["official-watchcartoononline"]["state"] == "No match"
    assert states["official-netflix"]["state"] == "Skipped"
    assert "changed" in states["official-miruro"]["reason"]
    assert "Attack on Titan" not in str(states) and "https://" not in str(states)


@pytest.mark.parametrize("identity", ["animex", "reanime"])
def test_real_sdk_extraction_requires_receipt_and_permissions(tmp_path, identity):
    sample = tabs.SAMPLES[identity]
    files = template("minimal")
    manifest = json.loads(files["manifest.json"])
    manifest["id"] = identity
    manifest["permissions"]["domains"] = [urlsplit(sample.url).hostname]
    rules = json.loads(files["rules.json"])
    if identity == "reanime":
        manifest["permissions"]["capabilities"].append("metadata.read")
        rules["title"] = [{"source": "metadata", "key": "partOfSeries.name"}]
    package = sdk_package(manifest, rules)
    body = {"package": package, "enabled": True}
    row = dict(package=package, installed=body, health="Enabled", revision=1, source="community-stable")
    manager = Mock(app_version="4.2.0", extension_version="2.1.0")
    manager.store.path = tmp_path / "db"
    manager.store.account = "Alice"
    manager.store.get.return_value = {"revision": 1, "body": body}
    manager.trusted.return_value = package

    def read(key, plans):
        assert key == identity and plans[0]["plan"] == Runtime(manifest, rules).plan_id
        return PageContext(sample.url, sample.series+" Episode 1", extension_data={
            identity: dict(plan=plans[0]["plan"], scope=plans[0]["scope"], metadata={
                "partOfSeries": {"name": sample.series}, "episodeNumber": "1"})})

    client = Mock(read=Mock(side_effect=read))
    assert checks._skip(dict(row, development=True))
    assert checks._skip(dict(row, source="other"))
    assert checks._check(client, manager, row, lambda: False)[0] == "Healthy"
    manager.remote.authorize.assert_called_once_with(package, "community-stable", require_receipt=True)
    manager.remote.authorize.side_effect = ValueError("private receipt")
    assert checks._check(client, manager, row, lambda: False)[0] == "Skipped"
    assert client.read.call_count == 1


def test_cancel_before_launch_or_extraction(tmp_path, monkeypatch):
    manager = IntegrationManager(tmp_path / "db", "Alice")
    rows = manager.available()
    launch = Mock()
    monkeypatch.setattr(checks, "browser", launch)
    with pytest.raises(tabs.Cancelled):
        checks.check_episodes(manager, rows, lambda: True, lambda *_: None, 9222)
    launch.assert_not_called()
    detect = Mock()
    monkeypatch.setattr(IntegrationRuntime, "anime", detect)
    row = next(r for r in rows if r["package"]["id"] == "official-anipm")
    with pytest.raises(tabs.Cancelled):
        checks._check(Mock(), manager, row, lambda: True)
    detect.assert_not_called()
