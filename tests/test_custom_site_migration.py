"""Recovery, trust and lifecycle boundaries of legacy domain imports."""
import json

import pytest

from src.browser.detectors import PageContext
from src.browser.official import packages
from src.config import ConfigManager
from src.core.integrations import IntegrationManager, IntegrationRuntime
from src.core.migrations.custom_sites import LEGACY_ID, MAX_SITES, migrate_sites, site_package
from src.core.migrations.native_v400 import historical
from src.core.notifications import NotificationCenter
from src.core.private_store import PrivateStore


def legacy_adapter(version):
    package = dict(packages()["official-hidive"], id=LEGACY_ID, version=version,
                   name="Your custom anime sites", hosts=["User-configured domains"],
                   rules={"adapter": LEGACY_ID},
                   description="Uses your existing custom site names and escaped domain matchers. "
                               "Manual match corrections remain in Settings. Trusted built-in adapter; "
                               "implementation updates require a desktop update.")
    assert historical(package)
    return package


def local_rows(manager):
    return {key: row for key, row in manager.installed().items()
            if row["body"].get("origin") == "local-migration"}


@pytest.mark.parametrize("version", ["1.0.0", "1.0.1"])
def test_import_retains_disabled_uninstall_and_preference_per_profile(tmp_path, version):
    db = tmp_path / "private.sqlite3"
    cfg = ConfigManager(tmp_path / "config.json")
    cfg.set(custom_sites=[{"name": "Mine", "host": "mine.example"}],
            anilist_accounts=["Alice", "Bob"], anilist_username="Alice")
    alice, bob = PrivateStore(db, "Alice"), PrivateStore(db, "Bob")
    for store in (alice, bob):
        store.put("workspace", "official_extensions_v1", {"schema": 1})
    old = {"package": legacy_adapter(version), "enabled": False, "settings": {"retain": 1}}
    alice.put("integrations", LEGACY_ID, old)
    alice.put("workspace", "extension_preferences", {"preferred": {"mine.example": LEGACY_ID},
              "priorities": {LEGACY_ID: -1}, "developer": False})
    migrate_sites(cfg, db)
    manager = IntegrationManager(db, "Alice")
    assert LEGACY_ID not in manager.installed() and LEGACY_ID not in packages()
    assert alice.get("legacy_sites", "adapter")["body"] == old
    identity, = local_rows(manager)
    assert manager.active() == []
    assert manager.preferences() == {"preferred": {"mine.example": identity},
                                     "priorities": {identity: -1}, "developer": False}
    manager.action(identity, "enable")
    assert [p["id"] for p in manager.active()] == [identity]
    assert not local_rows(IntegrationManager(db, "Bob"))  # previously uninstalled
    assert not local_rows(IntegrationManager(db, "New account"))


def test_controller_migrates_once_and_uses_only_pinned_exact_host_rules(tmp_path, monkeypatch):
    from src.core.controller import Controller
    from src.ui.bridge import UiBridge
    monkeypatch.setattr("src.core.controller.APP_DIR", tmp_path)
    path = tmp_path / "config.json"
    sites = [{"host": " HTTPS://MiNe.Example/watch/path ", "name": "Mine"},
             {"host": "mine.example", "name": "Duplicate"}, {"host": "localhost"},
             {"host": "1.2.3.4"}, {"host": "foo.internal"}, {"host": "user:pass@site.example"},
             {"host": "*.example.com"}, {"host": "abc.com:8080"}, {"host": "abc.com", "name": "<img>"},
             {"host": ["not", "a", "string"]}, None]
    path.write_text(json.dumps({"custom_sites": sites, "ui_layout": "classic", "theme": "light",
                                "overrides": {"existing": 1}, "chrome_auto_launch": False}))
    ctrl = Controller(ConfigManager(path), UiBridge())
    saved = json.loads(path.read_bytes())
    assert saved["custom_sites"] == [] and saved["ui_layout"] == "cinema"
    assert saved["theme"] == "light" and saved["overrides"] == {"existing": 1}
    assert json.loads((tmp_path / "legacy/custom-sites-v1.json").read_bytes()) == sites
    manager = IntegrationManager(ctrl.private_path, "")
    identity, = local_rows(manager)
    assert identity.startswith("local-site-")
    record = next(r for r in manager.available() if r["package"]["id"] == identity)
    assert record["local"] and not record["official"] and not manager.preferences()["developer"]
    assert record["package"]["hosts"] == ["mine.example"] and record["package"]["kind"] == "anime-title"
    notes = NotificationCenter(manager.store).records(category="extension")
    assert len(notes) == 1 and "10 skipped" in notes[0]["body"]["message"]
    assert "mine.example" not in str(notes).lower()
    ctx = PageContext("https://mine.example/watch/123", "Test Series Episode 4 | Site")
    found = ctrl.registry.detect(ctx)
    assert (found.website, found.episode, found.extension_id) == ("Mine", 4, identity)
    for prefix in ("http://mine.example", "https://sub.mine.example", "https://mine.example.invalid",
                   "https://user@mine.example", "https://@mine.example", "https://mine.example:8080"):
        assert ctrl.registry.detect(PageContext(prefix + "/watch/123", ctx.document_title)) is None
    assert ctrl.registry.detect(PageContext(ctx.url, "No episode metadata")) is None
    assert ctrl.registry.detect(PageContext("https://mine.example/search/show", ctx.document_title)) is None
    row = manager.store.get("integrations", identity)
    row["body"]["package"]["rules"]["require_episode"] = False
    manager.store.put("integrations", identity, row["body"])
    assert identity not in {p["id"] for p in IntegrationManager(ctrl.private_path, "").active()}
    manager.action(identity, "uninstall")
    ctrl.cfg.set(custom_sites=sites)
    migrate_sites(ConfigManager(path), ctrl.private_path)
    assert identity not in IntegrationManager(ctrl.private_path, "").installed()
    assert len(NotificationCenter(manager.store).records(category="extension")) == 1


def test_archive_failure_then_interrupted_config_write_replays_without_overwrite(tmp_path, monkeypatch):
    cfg = ConfigManager(tmp_path / "config.json")
    db = tmp_path / "private.sqlite3"
    sites = [{"host": "one.example", "name": "One"}]
    cfg.set(custom_sites=sites)

    def fail(*args, **kwargs):
        raise OSError("Simulated write failure")

    with monkeypatch.context() as scope:
        scope.setattr("src.core.migrations.custom_sites.atomic_write", fail)
        migrate_sites(cfg, db)
    assert ConfigManager(cfg.path).data.custom_sites == sites
    assert not local_rows(IntegrationManager(db, ""))
    with monkeypatch.context() as scope:
        scope.setattr(cfg, "save", fail)
        migrate_sites(cfg, db)
    assert ConfigManager(cfg.path).data.custom_sites == sites
    manager = IntegrationManager(db, "")
    identity, = local_rows(manager)
    manager.action(identity, "disable")
    before = manager.installed()
    migrate_sites(cfg, db)
    assert not ConfigManager(cfg.path).data.custom_sites and manager.installed() == before
    cfg.set(custom_sites=[{"host": "two.example"}])
    migrate_sites(cfg, db)
    assert json.loads((tmp_path / "legacy/custom-sites-v1.json").read_bytes()) == sites
    assert len(local_rows(manager)) == 2


def test_interrupted_second_account_rolls_back_pins_and_preserves_collisions(tmp_path):
    cfg = ConfigManager(tmp_path / "config.json")
    db = tmp_path / "private.sqlite3"
    sites = [{"host": "first.example"}, {"host": "second.example"}]
    cfg.set(anilist_username="Alice", anilist_accounts=["Alice", "Bob"], custom_sites=sites)
    first, second = (site_package(site)["id"] for site in sites)
    bob = PrivateStore(db, "Bob")
    bob.put("integrations", first, {"enabled": False, "settings": {"keep": True}})
    existing = bob.get("integrations", first)
    with bob.connect() as connection:
        connection.execute(f"""CREATE TRIGGER interrupt BEFORE INSERT ON documents
             WHEN NEW.owner='{bob.owner}' AND NEW.collection='integrations' AND NEW.identity='{second}'
             BEGIN SELECT RAISE(ABORT, 'write interrupted'); END""")
    migrate_sites(cfg, db)
    assert ConfigManager(cfg.path).data.custom_sites == sites
    assert not bob.list("local_sites") and not bob.list("legacy_sites")
    alice = IntegrationManager(db, "Alice")
    assert set(local_rows(alice)) == {first, second}
    alice.action(second, "disable")
    with bob.connect() as connection:
        connection.execute("DROP TRIGGER interrupt")
    migrate_sites(ConfigManager(cfg.path), db)
    assert ConfigManager(cfg.path).data.custom_sites == []
    assert not alice.installed()[second]["body"]["enabled"]
    assert len(NotificationCenter(alice.store).records(category="extension")) == 1
    assert bob.get("integrations", first) == existing and not bob.get("local_sites", first)
    assert set(local_rows(IntegrationManager(db, "Bob"))) == {second}


def test_import_bounds_and_backup_cannot_self_authorize(tmp_path):
    cfg = ConfigManager(tmp_path / "config.json")
    sites = [{"host": f"site{i}.example"} for i in range(MAX_SITES+5)]
    cfg.set(custom_sites=sites)
    db = tmp_path / "private.sqlite3"
    migrate_sites(cfg, db)
    manager = IntegrationManager(db, "")
    rows = local_rows(manager)
    assert len(rows) == MAX_SITES
    assert json.loads((tmp_path / "legacy/custom-sites-v1.json").read_bytes()) == sites
    identity, row = next(iter(rows.items()))
    PrivateStore(db, "Other").put("integrations", identity, row["body"])
    runtime = IntegrationRuntime(db)
    runtime.refresh("Other")
    assert identity not in {p["id"] for p in runtime.packages}
