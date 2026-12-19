"""Profile-scoped uninstall and cleanup of snapshots left by older releases."""
import json

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QMenu, QMessageBox, QPushButton

from anipresence_sdk.packages import build, read_folder
from anipresence_sdk.templates import create
from src.core import marketplace
from src.core.extension_registry import RegistryStore
from src.core.integrations import IntegrationManager
from src.core.private_store import PrivateStore
from src.ui.extension_catalogue import DEVELOPER, HEALTH, INSTALLED, status
from test_extension_studio import wait
from test_marketplace_install import Feed, sample
from test_ui_effects import make_window


def artwork_count(manager, identity):
    with manager.store.connect() as db:
        return db.execute("SELECT COUNT(*) FROM development_artwork WHERE owner=? AND identity=?",
                          (manager.store.owner, identity)).fetchone()[0]


def test_uninstall_clears_only_own_snapshot_and_rollback_without_touching_project(tmp_path):
    project = tmp_path / "project"
    identity = "shared-project"
    create(project, "html5", identity)
    path = tmp_path / "private.sqlite3"
    alice, bob = (IntegrationManager(path, user) for user in ("Alice", "Bob"))
    for manager in (alice, bob):
        manager.import_development(project)
        manager.developer_mode(True)
        manager.action(identity, "enable")
        manager.prefer("anime.example.com", identity)
        manager.priority(identity, 25)
    alice.priority("official-netflix", 5)
    manifest = project / "manifest.json"
    manifest.write_text(json.dumps(dict(json.loads(manifest.read_text()), name="New name")))
    alice.import_development(project, reload=True)
    assert artwork_count(alice, identity) == 2
    original = read_folder(project)
    before = alice.installed()[identity]
    with pytest.raises(ValueError, match="changed"):
        alice.action(identity, "uninstall", expected_revision=before["revision"]-1)
    assert alice.installed()[identity] == before
    assert artwork_count(alice, identity) == 2
    alice.action(identity, "uninstall", expected_revision=before["revision"])
    assert read_folder(project) == original
    assert artwork_count(alice, identity) == 0
    assert alice.store.get("extension_development", identity) is None
    for manager in (alice, IntegrationManager(path, "Alice")):
        assert identity not in manager.installed()
        assert not any(r["package"]["id"] == identity for r in manager.available())
        assert manager.preferences() == {"developer": True, "preferred": {}, "priorities": {"official-netflix": 5}}
    assert artwork_count(bob, identity) == 1
    assert bob.preferences()["preferred"]["anime.example.com"] == identity
    assert bob.preferences()["priorities"][identity] == 25
    assert any(p["id"] == identity for p in bob.active())


@pytest.mark.parametrize("legacy", [False, True])
def test_signed_install_after_development_removal_is_reviewed_and_profile_bound(tmp_path, legacy):
    feed = Feed(tmp_path)
    identity = "fixture-site"
    path = tmp_path / "local.apext"
    path.write_bytes(sample())
    feed.publish(identity, path.read_bytes())
    manager = feed.manager
    manager.import_development(path)
    other = PrivateStore(feed.store.path, "Bob")
    remote = RegistryStore(other, clock=lambda: feed.now)
    remote.sources = feed.remote.sources
    bob = IntegrationManager(other.path, "Bob", registry_store=remote)
    bob.import_development(path)
    bob.developer_mode(True)
    bob.action(identity, "enable")
    if legacy:
        manager.store.delete("integrations", identity, 1)
    row = next(row for row in manager.available() if row.get("development"))
    with pytest.raises(ValueError, match="Developer"):
        marketplace.resolve(manager, "extension", identity)
    manager.action(identity, "uninstall", expected_revision=row["revision"],
                   development_revision=row["development_revision"])
    assert artwork_count(manager, identity) == 0
    assert path.read_bytes() == sample()
    review = marketplace.resolve(manager, "extension", identity)
    assert not review.installed and review.revision == 0
    assert marketplace.activate_extension(manager, review) == "Installed"
    with pytest.raises(ValueError, match="changed"):
        manager.action(identity, "uninstall", expected_revision=row["revision"],
                       development_revision=row["development_revision"])
    assert manager.installed()[identity]["body"]["origin"] == "registry"
    assert any(p["id"] == identity for p in manager.active())
    # A shared signed download must not hide or disable Bob's development copy.
    bob = IntegrationManager(other.path, "Bob", registry_store=remote)
    assert bob.installed()[identity]["body"]["origin"] == "development"
    assert any(p["id"] == identity for p in bob.active())
    bob.action(identity, "uninstall")
    assert any(p["id"] == identity for p in manager.active())


def test_legacy_snapshot_removal_from_developer_and_popup_clipping(make_window, tmp_path, monkeypatch):
    app, owner = make_window(ui_layout="cinema", anilist_username="Alice", smooth_animations=False)
    manager = IntegrationManager(owner.controller.private_path, "Alice")
    project, package = tmp_path / "example", tmp_path / "example.apext"
    identity = "orphan-example"
    create(project, "html5", identity)
    package.write_bytes(build(read_folder(project)))
    manager.import_development(package)
    manager.store.delete("integrations", identity, 1)
    owner.resize(1260, 830)
    owner.show()
    owner._open_extensions()
    page = owner._extensions
    wait(page.task)
    table = page.list
    for tab in (INSTALLED, HEALTH, DEVELOPER):
        page.tabs.setCurrentIndex(tab)
        app.processEvents()
        assert table.mask().contains(table.rect().center())
        assert not any(table.mask().contains(corner) for corner in
                       (table.rect().topLeft(), table.rect().topRight(),
                        table.rect().bottomLeft(), table.rect().bottomRight()))
    assert status(page.selected()) == "Not installed"
    action = table.model().index(0, 5)
    assert action.data() == "Remove snapshot"
    page.context(page.selected(), QPoint(50, 50))
    menu = next(m for m in page.findChildren(QMenu) if m.isVisible())
    assert "Remove snapshot" in [item.text() for item in menu.actions()]
    assert menu.testAttribute(Qt.WA_TranslucentBackground)
    assert menu.grab().toImage().pixelColor(0, 0).alpha() == 0
    menu.close()
    page.filter.showPopup()
    popup = page.filter.view().window()
    assert popup.testAttribute(Qt.WA_TranslucentBackground)
    assert popup.grab().toImage().pixelColor(0, 0).alpha() == 0
    page.filter.hidePopup()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.No)
    table.activate(action)
    assert manager.store.get("extension_development", identity)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    page.open_details()
    next(b for b in page.details.findChildren(QPushButton) if b.text() == "Remove snapshot").click()
    wait(page.task)
    assert not page.details and not table.model().rowCount()
    assert manager.store.get("extension_development", identity) is None
    assert artwork_count(manager, identity) == 0
    assert package.read_bytes() == build(read_folder(project))
    manager.import_development(project)
    page.refresh()
    wait(page.task)
    assert page.selected()["is_installed"]
    page.context(page.selected(), QPoint(50, 50))
    menu = next(m for m in page.findChildren(QMenu) if m.isVisible())
    next(item for item in menu.actions() if item.text() == "Uninstall").trigger()
    menu.close()
    wait(page.task)
    assert not table.model().rowCount()
    assert identity not in manager.installed()
    assert manager.store.get("extension_development", identity) is None
    assert package.read_bytes() == build(read_folder(project))
