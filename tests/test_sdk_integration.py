import json
from pathlib import Path
import shutil
import subprocess

import pytest

from anipresence_sdk.runtime import collect_fixture
from anipresence_sdk.templates import create
from src.browser.detectors import DetectorRegistry, PageContext
from src.core.integrations import IntegrationManager, IntegrationRuntime


def folder(tmp_path, name="html5", identity="my-anime-extension"):
    target = tmp_path / identity
    create(target, name, identity)
    return target


def manager(tmp_path):
    return IntegrationManager(tmp_path / "private.sqlite3", "Alice", app_version="4.0.0", extension_version="2.0.0")


def test_development_import_is_disabled_until_account_explicitly_enables_it(tmp_path):
    extension = folder(tmp_path)
    current = manager(tmp_path)
    result = current.import_development(extension)
    identity = result["id"]
    assert not result["enabled"] and result["fixtures"] == 2
    with pytest.raises(ValueError, match="Development"):
        current.action(identity, "enable")
    current.developer_mode(True)
    current.action(identity, "enable")
    assert identity in {row["id"] for row in current.active()}
    # The same manager reconstructs its trust source from explicitly imported local data.
    assert identity in {row["id"] for row in manager(tmp_path).active()}
    bob = IntegrationManager(current.store.path, "Bob", app_version="4.0.0", extension_version="2.0.0")
    assert identity not in bob.installed()
    current.developer_mode(False)
    assert identity not in {row["id"] for row in current.active()}


def test_sdk_snapshot_flows_through_existing_registry_and_uses_selected_player(tmp_path):
    extension = folder(tmp_path)
    current = manager(tmp_path)
    identity = current.import_development(extension)["id"]
    current.developer_mode(True); current.action(identity, "enable")
    runtime = IntegrationRuntime(current.store.path, "4.0.0", "2.0.0"); runtime.refresh("Alice")
    detector = DetectorRegistry(); detector.integration_runtime = runtime
    url = "https://anime.example.com/watch/one"
    context = collect_fixture(runtime.sdk[identity], url,
                              '<title>Wrong stale title</title><h1>Correct title</h1><div data-episode-number="12.50"></div>',
                              players=[{"id": "main", "position": 45, "duration": 1400, "paused": False,
                                        "seek_generation": 3, "sampled_at": 12.75, "ready_state": 2}])
    context["plan"] = runtime.sdk[identity].plan_id
    context["scope"] = runtime.scope
    snapshot = PageContext(url, "Wrong stale title", extension_data={identity: context})
    result = detector.detect(snapshot)
    assert result.cleaned_title == "Correct title" and result.episode == "12.50"
    assert result.extension_id == identity and result.extraction_confidence == .85
    assert result.video.has_video and result.video.current_time == 45
    assert (result.video.player_id, result.video.seek_generation, result.video.sampled_at, result.video.ready_state) == (
        "main", 3, 12.75, 2)
    assert runtime.collection_plans()[0]["id"] == identity
    runtime.invalidate_snapshots()
    assert detector.detect(snapshot) is None
    context["scope"] = runtime.scope
    assert detector.detect(snapshot).episode == "12.50"
    context["plan"] = "0"*64
    assert detector.detect(snapshot) is None
    current.action(identity, "disable")
    runtime.checked = 0; runtime.refresh("Alice")
    assert not runtime.collection_plans() and detector.detect(snapshot) is None


def test_sdk_does_not_trust_supplied_top_url_or_extra_permissions(tmp_path):
    extension = folder(tmp_path)
    current = manager(tmp_path)
    identity = current.import_development(extension)["id"]
    current.developer_mode(True); current.action(identity, "enable")
    runtime = IntegrationRuntime(current.store.path, "4.0.0", "2.0.0"); runtime.refresh("Alice")
    detector = DetectorRegistry(); detector.integration_runtime = runtime
    forged = {"url": "https://anime.example.com/watch/1", "title": "Fake Episode 1",
              "selectors": {"h1": [{"text": "Fake"}]}, "plan": runtime.sdk[identity].plan_id}
    assert detector.detect(PageContext("https://evil.example.com/watch/1", "Fake Episode 1",
                                       extension_data={identity: forged})) is None
    row = current.store.get("integrations", identity)
    row["body"]["package"]["rules"]["manifest"]["permissions"]["domains"].append("evil.example.com")
    current.store.put("integrations", identity, row["body"])
    runtime.checked = 0; runtime.refresh("Alice")
    assert identity not in runtime.sdk


def test_local_import_cannot_replace_official_identity_and_failure_keeps_state(tmp_path):
    current = manager(tmp_path)
    before = current.installed()
    target = folder(tmp_path, identity="official-crunchyroll")
    with pytest.raises(ValueError, match="cannot replace"):
        current.import_development(target)
    assert current.installed() == before
    target = folder(tmp_path)
    fixture = target / "fixtures/example.json"
    body = json.loads(fixture.read_text())
    body["expected"]["title"] = "Mismatch"
    fixture.write_text(json.dumps(body))
    with pytest.raises(ValueError, match="passing fixtures"):
        current.import_development(target)
    assert current.installed() == before


def test_real_bridge_version_gates_sdk_activation(tmp_path):
    current = manager(tmp_path)
    identity = current.import_development(folder(tmp_path))["id"]
    current.developer_mode(True); current.action(identity, "enable")
    runtime = IntegrationRuntime(current.store.path, "4.0.0", "1.9.0"); runtime.refresh("Alice")
    assert not runtime.collection_plans()
    runtime.extension_version = "2.0.0"; runtime.checked = 0; runtime.refresh("Alice")
    assert runtime.collection_plans()[0]["id"] == identity


def test_browser_sdk_collector_uses_data_only_domain_scoped_plans():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is unavailable; browser collector validation not performed")
    script = Path(__file__).parent / "extension_sdk.cjs"
    result = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout+result.stderr


def test_hot_reload_preserves_enable_and_last_good_snapshot_on_failure(tmp_path):
    extension = folder(tmp_path)
    current = manager(tmp_path)
    identity = current.import_development(extension)["id"]
    current.developer_mode(True); current.action(identity, "enable")
    manifest_path = extension / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["name"] = "Reloaded local project"
    manifest_path.write_text(json.dumps(manifest))
    assert current.import_development(extension, reload=True)["enabled"]
    last_good = current.installed()[identity]
    assert last_good["body"]["package"]["name"] == "Reloaded local project"
    manifest["permissions"]["domains"].append("new.example.com")
    manifest_path.write_text(json.dumps(manifest))
    from src.core.extension_registry import PermissionReview
    with pytest.raises(PermissionReview):
        current.import_development(extension, reload=True)
    assert current.installed()[identity] == last_good
    manifest_path.write_text("{")
    with pytest.raises(ValueError):
        current.import_development(extension, reload=True)
    assert current.installed()[identity] == last_good


def test_extension_settings_validate_before_persistence(tmp_path):
    current = manager(tmp_path)
    identity = current.import_development(folder(tmp_path, "advanced"))["id"]
    current.developer_mode(True)
    current.configure_settings(identity, {"title_suffix": "Custom anime title"})
    before = current.installed()[identity]
    with pytest.raises(ValueError, match="setting"):
        current.configure_settings(identity, {"title_suffix": False})
    assert current.installed()[identity] == before


def test_development_rollback_restores_same_version_rules_and_settings(tmp_path):
    extension = folder(tmp_path, "advanced")
    current = manager(tmp_path)
    identity = current.import_development(extension)["id"]
    current.developer_mode(True); current.action(identity, "enable")
    current.configure_settings(identity, {"title_suffix": "Original setting"})
    original = current.installed()[identity]["body"]["package"]
    manifest_path = extension / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["name"] = "Same version edited"
    manifest_path.write_text(json.dumps(manifest))
    current.import_development(extension, reload=True)
    current.configure_settings(identity, {"title_suffix": "New setting"})
    current.import_development(extension, reload=True)  # No-op reload retains rollback.
    current = manager(tmp_path)
    current.action(identity, "rollback")
    restored = current.installed()[identity]["body"]
    assert restored["enabled"] and restored["package"] == original
    assert restored["settings"]["title_suffix"] == "Original setting"
    assert identity in {row["id"] for row in manager(tmp_path).active()}
    # Rollback changes the installed snapshot, never the author's project files.
    assert json.loads(manifest_path.read_text())["name"] == "Same version edited"
    current.action(identity, "rollback")
    assert current.installed()[identity]["body"]["package"]["name"] == "Same version edited"
    assert current.installed()[identity]["body"]["settings"]["title_suffix"] == "New setting"


def test_development_rollback_rejects_stale_state_and_damaged_snapshot(tmp_path):
    extension = folder(tmp_path)
    current = manager(tmp_path)
    identity = current.import_development(extension)["id"]
    current.developer_mode(True); current.action(identity, "enable")
    manifest_path = extension / "manifest.json"
    manifest = json.loads(manifest_path.read_text()); manifest["name"] = "Next edit"
    manifest_path.write_text(json.dumps(manifest))
    current.import_development(extension, reload=True)
    stale = current.installed()[identity]
    current.action(identity, "disable")
    before = current.installed()[identity]
    with pytest.raises(ValueError, match="changed"):
        current.rollback_development(identity, stale)
    assert current.installed()[identity] == before
    development = current.store.get("extension_development", identity)
    development["body"]["previous"]["package"]["name"] = "Tampered"
    development["body"]["previous"]["package"]["rules"]["manifest"]["name"] = "Tampered"
    current.store.put("extension_development", identity, development["body"])
    with pytest.raises(ValueError, match="integrity"):
        current.action(identity, "rollback")
    assert current.installed()[identity] == before


def test_unchanged_runtime_snapshot_is_reused_but_setting_changes_reload(tmp_path, monkeypatch):
    current = manager(tmp_path)
    identity = current.import_development(folder(tmp_path, "advanced"))["id"]
    current.developer_mode(True); current.action(identity, "enable")
    runtime = IntegrationRuntime(current.store.path, "4.0.0", "2.0.0"); runtime.refresh("Alice")
    original, scope = runtime.sdk[identity], runtime.scope
    runtime.checked = 0; runtime.refresh("Alice")
    assert runtime.sdk[identity] is original and runtime.scope == scope
    current.configure_settings(identity, {"title_suffix": "Changed title"})
    runtime.checked = 0; runtime.refresh("Alice")
    assert runtime.sdk[identity] is not original and runtime.scope != scope
    assert runtime.sdk[identity].settings["title_suffix"] == "Changed title"
