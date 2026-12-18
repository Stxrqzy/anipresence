"""Qt integration checks for actual manager/SDK actions; no live website claims."""
import json

from PySide6.QtCore import QEventLoop, QTimer

from test_ui_effects import make_window
from src.core.integrations import IntegrationManager
from src.ui.extension_studio import CreateExtensionDialog, ExtensionStudioDialog
from src.ui.marketplace import ExtensionsPage
from src.ui.extension_catalogue import HEALTH, INSTALLED, UPDATES
from src.ui.extension_details import ExtensionDetails


def wait(task):
    if task.running:
        loop = QEventLoop(); task.completed.connect(loop.quit)
        QTimer.singleShot(10000, loop.quit); loop.exec()
        task.completed.disconnect(loop.quit)
    assert not task.running


def test_wizard_editor_import_and_account_boundary_share_sdk(make_window, tmp_path):
    app, owner = make_window(anilist_username="Alice", anilist_accounts=["Alice", "Bob"], smooth_animations=False)
    owner.controller.integrations.app_version = "4.0.0"
    wizard = CreateExtensionDialog(owner)
    wizard.directory.setText(str(tmp_path))
    wizard.identity.setText("studio-anime")
    wizard.template.setCurrentText("html5")
    wizard.generate(); wait(wizard.task)
    assert wizard.project == tmp_path / "studio-anime"
    studio = ExtensionStudioDialog(owner, wizard.project); wait(studio.task)
    assert json.loads(studio.results.toPlainText())["tests"]["passed"]
    studio.file_choice.setCurrentText("manifest.json")
    manifest = json.loads(studio.editor.toPlainText())
    manifest["name"] = "Studio anime example"
    studio.editor.setPlainText(json.dumps(manifest))
    studio.save(); wait(studio.task)
    assert json.loads((wizard.project / "manifest.json").read_text())["name"] == "Studio anime example"
    studio.development.setChecked(True)
    studio.import_project(); wait(studio.task)
    manager = IntegrationManager(owner.controller.private_path, "Alice", app_version="4.0.0")
    assert manager.preferences()["developer"]
    assert manager.installed()["studio-anime"]["body"]["enabled"] is False
    manager.action("studio-anime", "enable")
    assert "studio-anime" in {p["id"] for p in manager.active()}
    owner.controller.switch_anilist_account("Bob"); app.processEvents()
    assert studio.cancel.is_set() and not studio.timer.isActive()
    assert "studio-anime" not in IntegrationManager(owner.controller.private_path, "Bob").installed()
    wizard.deleteLater(); studio.deleteLater()


def test_marketplace_details_navigation_filters_and_no_registry(make_window, monkeypatch):
    monkeypatch.setattr("src.core.extension_registry.sources", lambda: {})
    app, owner = make_window(ui_layout="cinema", smooth_animations=False)
    owner.show()
    owner._extensions_button.click()
    market = owner._extensions
    wait(market.task)
    assert owner.stack.currentWidget() is owner._extensions_host and owner._extensions_button.isChecked()
    assert owner._sidebar_layout.indexOf(owner._extensions_button) < owner._sidebar_layout.indexOf(owner._nav_buttons[owner._settings_tab_index])
    assert not owner._extensions_button.icon().isNull()
    market.search.setText("HIDIVE")
    assert market.list.model().rowCount() == 1
    market.open_details()
    details = market.details
    assert isinstance(details, ExtensionDetails)
    details.perform("disable"); wait(market.task)
    market.tabs.setCurrentIndex(HEALTH)
    market.filter.setCurrentText("Disabled")
    assert market.list.model().rowCount() == 1 and not market.search.text()
    market.tabs.setCurrentIndex(INSTALLED)
    assert market.search.text() == "HIDIVE"
    market.tabs.setCurrentIndex(UPDATES); market.check_registries(); wait(market.task)
    assert "No signed registry" in market.notice.text()
    market.automatic.setChecked(True)
    market.channel.setCurrentText("preview")
    from PySide6.QtTest import QSignalSpy
    assert QSignalSpy(market.task.completed).wait(10000)
    assert market.manager().update_preferences() == {"channel": "preview", "automatic": True, "defer_playback": True}


def test_installed_does_not_browse_registry_and_external_actions_are_explicit(make_window, monkeypatch):
    from test_extension_registry import Ecosystem
    from anipresence_sdk.community import LINKS

    app, owner = make_window(anilist_username="Alice", smooth_animations=False)
    env = Ecosystem(owner.controller.private_path)
    env.publish()
    monkeypatch.setattr(ExtensionsPage, "manager", lambda _: env.manager())
    opened = []
    monkeypatch.setattr("src.ui.community.QDesktopServices.openUrl", lambda url: opened.append(url.toString()) or True)
    owner.show()
    owner._open_extensions()
    page = owner._extensions
    wait(page.task)
    page.filter.setCurrentText("Community")
    assert not env.calls and not opened
    assert page.empty_title.text() == "No community extensions installed"
    assert page.list.model().rowCount() == 0 and not page.retry.isVisible()
    page.reload_button.click()
    wait(page.task)
    assert not env.calls
    page.marketplace_button.click()
    assert opened.pop() == "https://anipresence-marketplace.tnahexy.workers.dev/#/extensions"
    imports = []
    monkeypatch.setattr(owner.marketplace, "import_file", lambda: imports.append(True))
    page.install_local.click()
    assert imports == [True]
    page.tabs.setCurrentIndex(UPDATES)
    page.check_updates.click()
    wait(page.task)
    assert len(env.calls) == 1
    env.now = 2000
    page.refresh()
    wait(page.task)
    assert "Catalogue expired" in page.checked.text()
    page.tabs.setCurrentIndex(INSTALLED)
    page.filter.setCurrentText("Official")
    assert page.list.model().rowCount() == len(env.manager().installed())
    for action in page.help_button.menu().actions():
        if not action.isSeparator():
            action.trigger()
    assert opened == list(LINKS.values())


def test_signed_marketplace_details_permission_review_and_incompatible_update(make_window, monkeypatch):
    from test_extension_registry import Ecosystem
    from PySide6.QtWidgets import QMessageBox
    app, owner = make_window(ui_layout="cinema", anilist_username="Alice", smooth_animations=False)
    env = Ecosystem(owner.controller.private_path)
    first = env.package(); env.publish(); env.repo.refresh("test-registry")
    env.install(first)
    update = env.package("1.1.0", new_domain=True)
    env.publish(2); env.repo.refresh("test-registry")
    monkeypatch.setattr(ExtensionsPage, "manager", lambda _: env.manager())
    owner.show()
    owner._open_extensions()
    market = owner._extensions
    wait(market.task)
    owner.resize(880, 650)
    market.filter.setCurrentText("Community")
    assert market.list.model().rowCount() == 1 and market.selected()["package"]["version"] == "1.0.0"
    market.tabs.setCurrentIndex(UPDATES)
    assert market.list.model().rowCount() == 1 and market.selected()["remote_only"]
    market.open_details(); wait(market.task)
    details = market.details
    assert details.row["package_sha256"] == update["sha256"] and details.row["is_installed"]
    from anipresence_sdk.packages import read_package
    files = read_package(env.files[update["url"]])["files"]
    assert details.row["icon"] == files["icon.png"] and details.row["changelog"] == files["CHANGELOG.md"].decode()
    reviews = []
    def approve(parent, title, text):
        reviews.append(text)
        return QMessageBox.Yes
    monkeypatch.setattr(QMessageBox, "question", approve)
    from PySide6.QtTest import QSignalSpy
    completed = QSignalSpy(market.task.completed)
    details.perform("install")
    assert completed.wait(10000)  # Review schedules the approved install.
    assert update["sha256"] in reviews[0] and "added.example.com" in reviews[0]
    wait(market.task)
    assert first["id"] in {row["id"] for row in env.manager().active()}
    env.package("2.0.0", minimum="9.0.0"); env.publish(3)
    market.check_registries(); wait(market.task)
    assert market.list.model().rowCount() == 1
    market.open_details(); wait(market.task)
    details = market.details
    assert details.row["unavailable"] and "incompatible" in details.notice.text()
    assert market.list.model().rowCount() == 0 and not market.task.running
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == "1.1.0"


def test_extensions_input_artwork_and_view_state(make_window):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QMenu

    app, owner = make_window(ui_layout="cinema", smooth_animations=False, touch_mode="always")
    owner.resize(1290, 830)
    owner.show()
    owner._open_extensions()
    page = owner._extensions
    assert "Loading" in page.empty_title.text()
    wait(page.task)
    app.processEvents()
    assert page.list in owner._touch.areas
    assert page.marketplace_button.isVisible() and page.install_local.isVisible()
    images = [row["art"].pixmap(48, 48).toImage() for row in page.rows]
    assert len(images) == 16 and all(not image.isNull() for image in images)
    assert all(image != other for i, image in enumerate(images) for other in images[:i])
    page.search.setText("animepahe.su")
    assert page.list.model().rowCount() == 1
    page.tabs.setCurrentIndex(HEALTH)
    page.sort.setCurrentText("Status")
    page.list.verticalScrollBar().setValue(250)
    page.tabs.setCurrentIndex(INSTALLED)
    assert page.search.text() == "animepahe.su" and page.sort.currentText() == "Name"
    page.tabs.setCurrentIndex(HEALTH)
    owner._navigate(0)
    owner._open_extensions()
    wait(page.task)
    assert page.list.verticalScrollBar().value() == 250 and page.sort.currentText() == "Status"
    index = page.list.indexAt(page.list.viewport().rect().center())
    page.list.setCurrentIndex(index)
    QTest.keyClick(page.list, Qt.Key_Return)
    assert isinstance(page.details, ExtensionDetails)
    page.back()
    QTest.keyClick(page.list, Qt.Key_F10, Qt.ShiftModifier)
    menu = page.findChild(QMenu)
    assert menu and "Test Detection" in [action.text() for action in menu.actions()]
    menu.close()
    app.processEvents()
    QTest.mouseClick(page.list.viewport(), Qt.LeftButton, pos=page.list.visualRect(index).center())
    assert isinstance(page.details, ExtensionDetails)


def test_extensions_developer_import_reload_and_failed_validation(make_window, tmp_path, monkeypatch):
    from anipresence_sdk.templates import create

    app, owner = make_window(ui_layout="modern", anilist_username="Alice", smooth_animations=False)
    project = tmp_path / "my-site"
    create(project, "html5", "site-project")
    monkeypatch.setattr("src.ui.marketplace.QFileDialog.getExistingDirectory", lambda *_: str(project))
    owner.show()
    owner._open_extensions()
    page = owner._extensions
    wait(page.task)
    page.manager().developer_mode(True)
    page.choose_project(True)
    wait(page.task)
    row = page.selected()
    assert page.tab == 3 and not row["installed"]["enabled"]
    assert row["icon"] == (project / "icon.png").read_bytes()
    assert row["changelog"] == (project / "CHANGELOG.md").read_text(encoding="utf-8")
    manifest = project / "manifest.json"
    manifest.write_text(json.dumps(dict(json.loads(manifest.read_text()), name="Changed project")))
    page.validate_project(row, True)
    wait(page.task)
    assert page.selected()["package"]["name"] == "Changed project"
    manifest.write_text("broken")
    page.validate_project(page.selected())
    wait(page.task)
    assert "Validation failed" in page.selected()["validation"]
    page.run("rollback", page.selected())
    wait(page.task)
    assert page.selected()["package"]["name"] == row["package"]["name"]
    owner.controller.switch_anilist_account("Bob")
    app.processEvents()
    assert page.closed and owner._extensions is not page
    wait(owner._extensions.task)
    assert not any(r.get("development") for r in owner._extensions.rows)


def test_extensions_registry_offline_retry_update_all_and_rollback(make_window, monkeypatch):
    from test_extension_registry import Ecosystem

    app, owner = make_window(anilist_username="Alice", smooth_animations=False)
    env = Ecosystem(owner.controller.private_path)
    first = env.package()
    env.publish()
    env.repo.refresh("test-registry")
    env.install(first)
    env.package("1.1.0")
    env.publish(2)
    monkeypatch.setattr(ExtensionsPage, "manager", lambda _: env.manager())
    owner.show()
    owner._open_extensions()
    page = owner._extensions
    wait(page.task)
    page.tabs.setCurrentIndex(UPDATES)
    with monkeypatch.context() as patch:
        def offline(*_):
            raise OSError("Offline")
        patch.setattr(env.repo, "transport", offline)
        page.check_updates.click()
        wait(page.task)
        assert "unreachable" in page.notice.text() and "Never" in page.checked.text()
    page.retry.click()
    wait(page.task)
    assert "Never" not in page.checked.text() and page.update_all_button.isEnabled()
    page.update_all_button.click()
    wait(page.task)
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == "1.1.0"
    page.open_identity(first["id"])
    wait(page.task)
    assert page.tab == INSTALLED and page.details.row["package"]["version"] == "1.1.0"
    page.details.perform("rollback")
    wait(page.task)
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == "1.0.0"


def test_privacy_discards_inflight_diagnostics_and_keeps_account_preferences(make_window):
    import threading
    from PySide6.QtTest import QSignalSpy

    app, owner = make_window(anilist_username="Alice", anilist_accounts=["Alice", "Bob"], smooth_animations=False)
    owner.show()
    owner._open_extensions()
    page = owner._extensions
    wait(page.task)
    release = threading.Event()

    def delayed():
        assert release.wait(10)
        return {"message": "Earlier diagnostic result"}

    page.submit(delayed)
    owner.controller.set_incognito(True)
    app.processEvents()
    completed = QSignalSpy(page.task.completed)
    release.set()
    assert completed.wait(10000)
    wait(page.task)
    assert "Earlier diagnostic" not in page.notice.text() and not page.logs
    assert page.rows and all(not row.get("attempted") for row in page.rows)
    page.tabs.setCurrentIndex(UPDATES)
    page.channel.setCurrentText("preview")
    owner.controller.switch_anilist_account("Bob")
    app.processEvents()
    wait(owner._extensions.task)
    assert owner._extensions.channel.currentText() == "stable"
    assert IntegrationManager(owner.controller.private_path, "Alice").update_preferences()["channel"] == "preview"


def test_studio_live_capture_fixture_picker_and_privacy_boundary(make_window, tmp_path, monkeypatch):
    from anipresence_sdk.templates import create
    from anipresence_sdk.runtime import collect_fixture
    from anipresence_sdk.packages import read_folder
    from anipresence_sdk.testing import run
    app, owner = make_window(anilist_username="Alice", anilist_accounts=["Alice"], smooth_animations=False)
    ctrl = owner.controller
    ctrl.integrations.app_version = "4.0.0"
    project = tmp_path / "live-project"; create(project, "html5", "studio-live")
    manager = IntegrationManager(ctrl.private_path, "Alice", app_version="4.0.0")
    manager.import_development(project); manager.developer_mode(True); manager.action("studio-live", "enable")
    ctrl.integrations.checked = 0; ctrl.integrations.refresh("Alice")
    runtime = ctrl.integrations.sdk["studio-live"]
    url = "https://anime.example.com/watch/one?token=not-exported"
    data = collect_fixture(runtime, url, "<h1>Example Anime</h1><div data-episode-number='12.50'></div>")
    data.update(plan=runtime.plan_id, scope=ctrl.integrations.scope)
    ctrl.extension.report({"tabs": [{"tab": "7", "documentID": "live-document", "url": url,
        "title": "Example Anime Episode 12.50", "extensionData": {"studio-live": data}}]})
    studio = ExtensionStudioDialog(owner, project); wait(studio.task)
    studio.find_targets(); wait(studio.task)
    assert studio.targets.count() == 1 and studio.targets.currentData() == "7"
    studio.capture_snapshot(); wait(studio.task)
    assert studio.live_capture and "not-exported" not in studio.live_preview.toPlainText()
    output = project / "fixtures/live-capture.json"
    monkeypatch.setattr("src.ui.extension_studio.QFileDialog.getSaveFileName", lambda *args: (str(output), ""))
    studio.save_fixture(); wait(studio.task)
    assert output.is_file() and run(read_folder(project))["passed"]
    studio.pick_element(); wait(studio.task)
    identity = studio.picker_id
    assert identity
    ctrl.extension_developer.accept({"id": identity, "tab": "7", "document": "live-document", "url": url,
        "status": "picked", "selector": "h1", "text": "Example Anime", "matches": 1})
    studio.watch_tick()
    assert studio.picked["selector"] == "h1"
    studio.apply_pick()
    assert studio.file_choice.currentText() == "rules.json" and studio.editor.document().isModified()
    assert json.loads(studio.editor.toPlainText())["title"][0] == {"source": "selector", "key": "h1"}
    ctrl.set_incognito(True)
    studio.watch_tick()
    assert not studio.picked and not studio.live_capture and not studio.live_preview.toPlainText()
    studio.reject(); studio.deleteLater()
