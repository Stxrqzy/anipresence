import copy
import pytest
from src.core.integrations import IntegrationManager, IntegrationRuntime, registry, validate, digest
from src.browser.detectors import PageContext, DetectorRegistry


def manager(tmp_path, **kwargs):
    kwargs.setdefault("bootstrap", False)  # These unit cases isolate the legacy package lifecycle.
    kwargs.setdefault("app_version", "3.6.2")
    return IntegrationManager(tmp_path / "private.sqlite3", "Alice", **kwargs)


def test_install_update_rollback_disable_reinstall_reset_uninstall(tmp_path):
    m = manager(tmp_path); identity = "retrocrush-episodes"
    m.install(identity, "1.0.0"); m.install(identity)
    assert m.active()[0]["version"] == "1.1.0"
    m.action(identity, "rollback")
    assert m.active()[0]["version"] == "1.0.0"
    m.action(identity, "disable"); assert not m.active()
    m.action(identity, "enable"); assert len(m.active()) == 1
    m.action(identity, "reinstall"); assert len(m.active()) == 1
    m.action(identity, "reset"); assert not m.active()
    assert not IntegrationManager(m.store.path, "Bob", bootstrap=False).installed()
    m.action(identity, "uninstall"); assert not m.installed()
    m.install(identity); assert m.active()[0]["version"] == "1.1.0"


def test_failed_update_keeps_previous_version(tmp_path, monkeypatch):
    m = manager(tmp_path); m.install("retrocrush-episodes", "1.0.0")
    before = m.installed()
    def fail(*a, **k): raise OSError("disk unavailable")
    monkeypatch.setattr(m.store, "put", fail)
    with pytest.raises(OSError): m.install("retrocrush-episodes")
    assert m.installed() == before


def test_tampered_revoked_and_incompatible_packages_fail_closed(tmp_path):
    m = manager(tmp_path); m.install("retrocrush-episodes")
    record = m.store.get("integrations", "retrocrush-episodes")
    record["body"]["package"]["hosts"] = ["evil.example"]
    m.store.put("integrations", "retrocrush-episodes", record["body"])
    assert not m.active()
    m.action("retrocrush-episodes", "reinstall")
    catalog = copy.deepcopy(registry())
    catalog[("retrocrush-episodes", "1.1.0")].update(revoked=True, reason="Test revocation")
    revoked = manager(tmp_path, catalogue=catalog)
    assert not revoked.active()
    with pytest.raises(ValueError): revoked.install("retrocrush-episodes")
    with pytest.raises(ValueError): manager(tmp_path, app_version="9.0.0").install("retrocrush-episodes")
    with pytest.raises(ValueError): manager(tmp_path, app_version="3.5.1").install("retrocrush-episodes")
    with pytest.raises(ValueError): manager(tmp_path, extension_version="1.0.0").install("retrocrush-episodes")


@pytest.mark.parametrize("bad", [
    {"script": "import os"}, {"hosts": ["*.example.com"]}, {"hosts": ["localhost"]},
    {"hosts": ["127.0.0.1"]}, {"hosts": ["a.local"]}, {"id": "../escape"},
    {"rules": {"regex": "(a+)+$"}}, {"version": "1.0.0/../../bad"},
])
def test_developer_rules_cannot_escape_schema(bad):
    package = copy.deepcopy(next(iter(registry().values()))["package"]); package.update(bad)
    with pytest.raises(ValueError): validate(package)


def test_installed_detectors_are_live_and_exact_host_scoped(tmp_path):
    m = IntegrationManager(tmp_path / "private.sqlite3", "Alice")
    assert m.installed()["retrocrush-episodes"]["body"]["package"]["version"] == "1.2.0"
    runtime = IntegrationRuntime(m.store.path); runtime.refresh("Alice")
    detectors = DetectorRegistry(); detectors.integration_runtime = runtime
    result = detectors.detect(PageContext("https://retrocrush.tv/watch/123", "Example Episode 5 | RetroCrush"))
    assert result and result.cleaned_title == "Example" and result.episode == 5
    for url in ("https://retrocrush.tv.evil.test/watch/123", "https://retrocrush.tv@evil.test/watch/123",
                "http://retrocrush.tv/watch/123", "https://retrocrush.tv/browse/123"):
        assert runtime.anime(PageContext(url, "Example Episode 5")) is None
    runtime.checked = 0; runtime.refresh("Bob")
    assert runtime.anime(PageContext("https://retrocrush.tv/watch/123", "Example Episode 5")) is not None
    IntegrationManager(m.store.path, "Bob").action("retrocrush-episodes", "disable")
    runtime.checked = 0; runtime.refresh("Bob")
    assert runtime.anime(PageContext("https://retrocrush.tv/watch/123", "Example Episode 5")) is None


def test_legacy_reading_extension_is_recoverable_but_not_an_active_capability(tmp_path):
    import json
    from pathlib import Path
    from src.core.migrations.documents_v1 import validate_integration
    package = json.loads((Path(__file__).parent / "fixtures/legacy_extensions/webtoon-1.0.0.json").read_text())
    assert validate_integration(package) == package
    with pytest.raises(ValueError, match="Unsupported capability"):
        validate(package)
    m = manager(tmp_path)
    assert not any(identity == package["id"] for identity, _ in registry())
    with pytest.raises(ValueError, match="Unknown integration"):
        m.install(package["id"])
    m.store.put("integrations", package["id"], {"package": package, "enabled": True})
    original = m.installed()[package["id"]]
    assert not m.active()
    runtime = IntegrationRuntime(m.store.path); runtime.refresh("Alice")
    assert not hasattr(runtime, "reading")
    assert package["id"] not in {row["id"] for row in runtime.packages}
    assert m.installed()[package["id"]] == original  # The profile migration owns archival.


@pytest.mark.parametrize("body", [{}, {"package": None, "enabled": True},
                                  {"package": {}, "enabled": "false"}])
def test_malformed_installed_state_is_blocked_and_recoverable(tmp_path, body):
    m = manager(tmp_path)
    m.store.put("integrations", "retrocrush-episodes", body)
    assert not m.active()
    row = next(r for r in m.available() if r["package"]["id"] == "retrocrush-episodes")
    assert row["is_installed"] and row["health"].startswith("Blocked")
    assert row["installed_version"] == "Invalid" and not row["update_available"]
    m.install("retrocrush-episodes")
    assert m.active()[0]["id"] == "retrocrush-episodes"
