"""Real Qt page, local registry and Bridge snapshots; no live site requests."""
import threading
from contextlib import contextmanager

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

from src.browser.detectors import PageContext
from src.core.integrations import IntegrationManager
from src.ui.extension_catalogue import HEALTH, INSTALLED, UPDATES
from src.ui.extension_health import guidance, health_state, observe, timeline
from src.ui.marketplace import ExtensionsPage
from test_ui_effects import make_window


def wait(page):
    loop = QEventLoop()
    page.task.completed.connect(loop.quit)
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(15000)
    while page.task.running and timer.isActive():
        loop.exec()
    page.task.completed.disconnect(loop.quit)
    assert not page.task.running


def test_live_activity_takes_precedence_and_private_mode_drops_episode_checks():
    row = {"package": {"id": "example"}, "installed": {"enabled": True}, "health": "Enabled",
           "episode_check": {"state": "Healthy", "time": 10, "reason": "Sample matched"}}
    observe(row, {"attempts": {"example": 5}})
    assert "Sample matched" in guidance(row)
    observe(row, {"attempts": {"example": 15}, "matches": {"example": 15}})
    assert health_state(row) == "Healthy" and "Sample matched" not in guidance(row)
    assert "Sample matched" in timeline(row)
    row["episode_check"] = {"state": "Skipped", "time": 20, "reason": "Unavailable"}
    assert health_state(row) == "Healthy" and "Unavailable" in timeline(row)
    observe(row, {})
    assert health_state(row) == "Private" and "episode_check" not in row


def test_protocol_opens_installed_version_across_stale_and_inflight_refresh(make_window):
    app, owner = make_window(anilist_username="Alice", smooth_animations=False)
    owner._open_extensions()
    page = owner._extensions
    page.open_identity("official-hidive")
    wait(page)
    assert page.details.row["package"]["id"] == "official-hidive"
    page.back()
    page.search.setText("hidive")
    page.tabs.setCurrentIndex(UPDATES)
    release = threading.Event()
    old = page.snapshot()

    def delayed():
        assert release.wait(10)
        return old

    page.submit(delayed)
    identity = "retrocrush-episodes"
    manager = page.manager()
    IntegrationManager(owner.controller.private_path, "Alice", app_version="3.6.2").install(identity, "1.0.0")
    page.open_identity(identity)
    release.set()
    wait(page)
    assert page.tab == INSTALLED and not page.search.text()
    assert page.selected()["package"]["id"] == identity
    assert page.details.row["package"]["version"] == "1.0.0"
    assert page.details.row["update_target"] == "1.2.0"
    manager.action(identity, "uninstall")
    page.open_identity(identity)
    wait(page)
    assert not page.details and "not installed" in page.notice.text()
    manager.install(identity)
    page.open_identity(identity)
    wait(page)
    assert page.details.row["package"]["version"] == "1.2.0"


def test_restore_bundled_reviews_only_removed_items(make_window, monkeypatch):
    app, owner = make_window(anilist_username="Alice", smooth_animations=False)
    manager = IntegrationManager(owner.controller.private_path, "Alice")
    manager.action("official-hulu", "disable")
    manager.action("official-netflix", "uninstall")
    owner.show()
    owner._open_extensions()
    page = owner._extensions
    wait(page)
    page.restore_button.click()
    menu = next(m for m in page.findChildren(QMenu) if m.isVisible())
    assert [action.text() for action in menu.actions()] == ["Netflix"]
    menu.actions()[0].trigger()
    menu.close()
    assert page.details.row["package"]["id"] == "official-netflix"
    assert not page.details.row["is_installed"]
    page.details.perform("install")
    wait(page)
    assert manager.installed()["official-netflix"]["body"]["enabled"]
    assert not manager.installed()["official-hulu"]["body"]["enabled"]
    page.search.setText("Netflix")
    page.open_details()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    page.details.perform("reset")
    wait(page)
    assert not manager.installed()["official-netflix"]["body"]["enabled"]


def test_installer_refresh_and_signed_reinstall_preserve_disabled_state(make_window, monkeypatch):
    from test_extension_registry import Ecosystem

    app, owner = make_window(anilist_username="Alice", smooth_animations=False)
    env = Ecosystem(owner.controller.private_path)
    item = env.package()
    env.publish()
    env.repo.refresh("test-registry")
    monkeypatch.setattr(ExtensionsPage, "manager", lambda _: env.manager())
    owner._open_extensions()
    page = owner._extensions
    wait(page)
    page.filter.setCurrentText("Community")
    assert not page.selected()
    manager = env.install(item)
    manager.action(item["id"], "disable")
    owner.marketplace.finished.emit()
    wait(page)
    page.open_details()
    assert page.details.row["package_sha256"] == item["sha256"]
    env.now += 20
    page.details.perform("reinstall")
    wait(page)
    installed = manager.installed()[item["id"]]["body"]
    assert installed["installed_at"] == env.now and not installed["enabled"]


def test_health_live_recovery_isolated_probe_and_redacted_report(make_window, monkeypatch):
    from src.browser.detectors import CrunchyrollDetector

    app, owner = make_window(anilist_username="Alice", smooth_animations=False, detection_enabled=True)
    ctrl = owner.controller
    identity = "official-crunchyroll"
    ctrl.extension.report({"extensionVersion": "token=secret", "tabs": [{
        "tab": "1", "url": "https://crunchyroll.com/watch/private", "readerVersion": "secret",
        "title": "Secret series Episode 4", "video": {"hasVideo": True}}]})
    context = PageContext("https://crunchyroll.com/watch/private", "Secret series Episode 4")
    owner.show()
    owner._open_extensions()
    page = owner._extensions
    wait(page)
    page.tabs.setCurrentIndex(HEALTH)
    page.search.setText(identity)
    assert health_state(page.selected()) == "Waiting"
    assert "unknown" in page.bridge_status.text() and "secret" not in page.bridge_status.text()
    page.open_details()
    page.details.test.click()
    wait(page)
    assert "Matched" in page.notice.text()
    assert not ctrl.integrations.attempts and ctrl._current is None
    with monkeypatch.context() as patch:
        def broken(*_):
            raise ValueError("secret")
        patch.setattr(CrunchyrollDetector, "detect", broken)
        assert ctrl.integrations.anime(context) is None
    page.refresh_health()
    assert "Malfunctioning" in page.details.diagnostic_text.text()
    assert ctrl.integrations.anime(context).extension_id == identity
    page.refresh_health()
    assert "Healthy" in page.details.diagnostic_text.text()
    assert "Secret series" in page.details.diagnostic_text.text() and "Episode 4" in page.details.diagnostic_text.text()
    assert page.selected()["last_error"] and not page.selected()["error"]
    page.details.copy.click()
    report = QApplication.clipboard().text()
    assert identity in report and "Healthy" in report
    assert not any(key in report.casefold() for key in ("alice", "private", "secret", "https:", "token"))
    path = ctrl.private_path.parent / "health.txt"
    monkeypatch.setattr("src.ui.marketplace.QFileDialog.getSaveFileName", lambda *_: (str(path), ""))
    page.details.export.click()
    assert path.read_text(encoding="utf-8") == report
    scope = ctrl.integrations.scope
    page.details.restart.click()
    ctrl.integrations.refresh("Alice")
    assert ctrl.integrations.scope != scope and not ctrl.integrations.extracted("Alice", identity)
    assert ctrl.integrations.anime(context).extension_id == identity
    page.back()
    checked = []

    @contextmanager
    def isolated(stopped, tracking_port):
        from src.browser.episode_health import SAMPLES, Skipped

        class Browser:
            def read(self, key, plans):
                checked.append(key)
                if key != "official-watchcartoononline":
                    raise Skipped("Episode unavailable.")
                return PageContext(SAMPLES[key].url, "Watch Cartoon Online - Attack on Titan", episode=1)

        yield Browser()

    monkeypatch.setattr("src.core.episode_health.browser", isolated)
    before = ctrl.integrations.session_health("Alice")
    page.refresh_health()
    assert not checked
    page.check_health.click()
    wait(page)
    assert "1 matched" in page.notice.text() and identity not in checked
    assert health_state(page.selected()) == "Healthy"
    assert ctrl.integrations.session_health("Alice") == before and ctrl._current is None
    page.search.setText("official-watchcartoononline")
    assert health_state(page.selected()) == "Healthy"
    page.open_details()
    assert "public page" in page.details.diagnostic_text.text()
    assert page.details.diagnostic_text.text().count("Episode check:") == 1
    assert "No live playback" in page.details.diagnostic_text.text()
    assert "Attack on Titan" not in page.details.diagnostic_text.text()
    page.back()
    page.search.setText("official-anipm")
    assert health_state(page.selected()) == "Skipped"
    page.open_details()
    assert "Episode unavailable" in page.details.diagnostic_text.text()


def test_episode_check_cancel_and_privacy_interrupt(make_window, monkeypatch):
    app, owner = make_window(anilist_username="Alice", smooth_animations=False, detection_enabled=True)
    owner.show()
    owner._open_extensions()
    page = owner._extensions
    wait(page)
    page.tabs.setCurrentIndex(HEALTH)
    started, closed = threading.Event(), threading.Event()

    @contextmanager
    def isolated(stopped, tracking_port):
        from src.browser.episode_health import Cancelled

        class Browser:
            def read(self, *_):
                started.set()
                while not stopped():
                    page.cancel.wait(.01)
                raise Cancelled

        try:
            yield Browser()
        finally:
            closed.set()

    monkeypatch.setattr("src.core.episode_health.browser", isolated)
    for private in (False, True):
        started.clear()
        closed.clear()
        page.check_health.click()
        assert started.wait(5) and page.cancel_button.isVisible()
        if private:
            owner.controller.set_incognito(True)
            app.processEvents()
        else:
            page.cancel_button.click()
        wait(page)
        assert closed.is_set() and not any("episode_check" in row for row in page.installed_rows())
        if private:
            assert not page.check_health.isEnabled()
        else:
            assert "cancelled" in page.notice.text()


def test_private_modes_drop_session_observations_and_block_export(make_window):
    from src.core.privacy import DEFAULTS

    app, owner = make_window(anilist_username="Alice", smooth_animations=False)
    ctrl = owner.controller
    owner.show()
    owner._open_extensions()
    page = owner._extensions
    wait(page)
    page.tabs.setCurrentIndex(HEALTH)
    context = PageContext("https://crunchyroll.com/watch/private", "Secret series Episode 4")
    assert ctrl.integrations.anime(context)
    page.refresh_health()
    page.search.setText("official-crunchyroll")
    page.open_details()
    assert page.details.row["matched"]
    ctrl.set_incognito(True, rules=dict(DEFAULTS, history=False))
    app.processEvents()
    wait(page)
    assert not page.details and not page.copy_health.isEnabled() and not page.check_health.isEnabled()
    assert ctrl.integrations.anime(context) and not ctrl.integrations.attempts
    assert not ctrl.integrations.session_health("Alice")
    assert not any(row.get("matched") or row.get("attempted") or row.get("conflict") for row in page.rows)
    page.open_details()
    assert not page.details.test.isEnabled() and not page.details.copy.isEnabled()
    assert "hidden" in page.details.diagnostic_text.text()
    ctrl.set_incognito(False)
    app.processEvents()
    wait(page)
    assert health_state(page.selected()) == "Waiting"
    owner.privacy_check.setChecked(True)
    wait(page)
    assert not page.copy_health.isEnabled()
    assert ctrl.integrations.anime(context) and not ctrl.integrations.attempts
    assert not ctrl.integrations.session_health("Bob")
