"""Qt integration checks for actual manager/SDK actions; no live website claims."""
import json

from PySide6.QtCore import QEventLoop, QTimer

from test_ui_effects import make_window
from src.core.integrations import IntegrationManager
from src.ui.extension_studio import CreateExtensionDialog, ExtensionStudioDialog
from src.ui.marketplace import ExtensionDetailsDialog, MarketplaceDialog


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


def test_marketplace_details_navigation_filters_and_no_registry(make_window):
    app, owner = make_window(ui_layout="cinema", smooth_animations=False)
    market = MarketplaceDialog(owner); wait(market.task)
    assert owner._sidebar_layout.indexOf(owner._extensions_button) < owner._sidebar_layout.indexOf(owner._nav_buttons[5])
    assert not owner._extensions_button.icon().isNull()
    market.search.setText("HiAnime")
    assert market.list.rowCount() == 1
    market.open_details()
    assert len(market.children_dialogs) == 1
    details = market.children_dialogs[0]
    assert isinstance(details, ExtensionDetailsDialog)
    details.perform("disable"); wait(market.task)
    market.tabs.setCurrentIndex(1)
    market.filter.setCurrentText("Disabled")
    assert market.list.rowCount() == 1
    market.tabs.setCurrentIndex(2); market.check_registries(); wait(market.task)
    assert "No signed registry" in market.notice.text()
    market.automatic.setChecked(True)
    market.channel.setCurrentText("preview")
    market.save_update_preferences(); wait(market.task)
    assert market.manager().update_preferences() == {"channel": "preview", "automatic": True, "defer_playback": True}
    market.reject(); market.deleteLater()


def test_signed_marketplace_details_permission_review_and_incompatible_update(make_window, monkeypatch):
    from test_extension_registry import Ecosystem
    from PySide6.QtWidgets import QMessageBox
    app, owner = make_window(ui_layout="cinema", anilist_username="Alice", smooth_animations=False)
    env = Ecosystem(owner.controller.private_path)
    first = env.package(); env.publish(); env.repo.refresh("test-registry")
    monkeypatch.setattr(MarketplaceDialog, "manager", lambda _: env.manager())
    market = MarketplaceDialog(owner)
    market.show(); wait(market.task)
    market.resize(720, 560)
    market.filter.setCurrentText("Community")
    assert market.list.rowCount() == 1 and market.selected()["remote_only"]
    market.open_details(); wait(market.task)
    details = market.children_dialogs[0]
    assert details.row["package_sha256"] == first["sha256"] and not details.row["is_installed"]
    reviews = []
    def approve(parent, title, text):
        reviews.append(text)
        return QMessageBox.Yes
    monkeypatch.setattr(QMessageBox, "question", approve)
    from PySide6.QtTest import QSignalSpy
    completed = QSignalSpy(market.task.completed)
    details.perform("install")
    assert completed.wait(10000)  # Review schedules the approved install.
    assert first["sha256"] in reviews[0]
    wait(market.task)
    assert first["id"] in {row["id"] for row in env.manager().active()}
    env.package("2.0.0", minimum="9.0.0"); env.publish(2)
    market.tabs.setCurrentIndex(2); market.check_registries(); wait(market.task)
    assert market.list.rowCount() == 1
    market.open_details(); wait(market.task)
    details = market.children_dialogs[0]
    assert details.row["unavailable"] and "incompatible" in details.notice.text()
    assert market.list.rowCount() == 0 and not market.task.running
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == "1.0.0"
    market.reject(); market.deleteLater()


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
