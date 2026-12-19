"""Startup update delivery and interruptible UI animation lifecycles."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QAbstractAnimation, QEvent, QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from src.config import ConfigManager
from src.core.controller import Controller
from src.fonts import register_fonts
from src.ui.app import MainWindow
from src.ui.bridge import UiBridge


@pytest.fixture
def make_window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    register_fonts()
    monkeypatch.setattr("src.core.controller.APP_DIR", tmp_path)
    monkeypatch.setattr("src.ui.app.APP_DIR", tmp_path)
    for method in ("_build_tray", "_install_resize_filter", "_apply_native_window_styles", "_apply_backdrop"):
        monkeypatch.setattr(MainWindow, method, lambda *args: None)
    for method in ("refresh_library", "refresh_calendar", "fetch_account_avatar", "refresh_activity_stats"):
        monkeypatch.setattr(Controller, method, lambda *args, **kwargs: None)
    monkeypatch.setattr("src.ui.browse.catalogue", lambda *args: {"entries": [], "hasNextPage": False})
    monkeypatch.setattr("src.ui.details.load_details", lambda *args: {})
    monkeypatch.setattr("src.anime.anilist.AniListClient.fetch_user_profile", lambda *args: "")
    windows = []

    def create(**settings):
        cfg = ConfigManager(tmp_path / f"config-{len(windows)}.json")
        cfg.set(auto_check_updates=False, chrome_auto_launch=False, onboarding_complete=True)
        cfg.set(**settings)
        bridge = UiBridge()
        window = MainWindow(cfg, bridge, Controller(cfg, bridge))
        windows.append(window)
        return app, window

    yield create
    for window in windows:
        window._quitting = True
        window.close()
        window.deleteLater()
    # processEvents() by itself does not deliver DeferredDelete without an
    # outer event loop. Destroy old window trees on the GUI thread before the
    # next fixture constructs another profile or starts worker threads.
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def test_tray_flyout_tracks_owner_and_disposes_timers(make_window, monkeypatch):
    from src.ui.tray_panel import TrayPanel, position
    from PySide6.QtCore import QPoint, QRect, QSize, Qt
    from PySide6.QtTest import QTest
    app, window = make_window(smooth_animations=False, anilist_accounts=["Alice", "Bob"], anilist_username="Alice")
    monkeypatch.setattr(window.controller, "sync_anilist", lambda: None)
    tray = TrayPanel(window)
    for area in (QRect(-1920,0,1920,1040), QRect(0,-600,800,600)):
        for corner in (area.topLeft(), area.bottomRight()):
            size = QSize(360,430)
            assert area.contains(QRect(position(area,size,corner),size))
    tray.present(QPoint(20,20))
    assert tray.timer.isActive() and tray.title.text()=="Waiting for playback"
    for key, field in (("tracking","detection_enabled"),("rpc","rpc_enabled"),("sync","anilist_sync_enabled")):
        value = getattr(window.cfg.data, field)
        tray.buttons[key].click()
        assert getattr(window.cfg.data, field) != value
        tray.buttons[key].click()
    window._current_payload = {"title":"Example","episode":2,"episodes_total":12,"duration":60,
                               "current_time":15,"website":"Netflix","episode_title":"Beginning"}
    tray.refresh()
    assert tray.progress.value()==250 and "Beginning" in tray.detail.text() and tray.buttons["player"].isHidden()
    tray.buttons["private"].click()
    assert tray.title.text()=="Incognito"
    tray.buttons["private"].click()
    window._switch_account_menu("Bob")
    tray.refresh()
    assert not tray.isVisible() and not tray.timer.isActive()
    tray.present()
    QTest.keyClick(tray, Qt.Key_Escape)
    assert not tray.timer.isActive()


def test_ai_profile_switch_hides_key_and_clears_suggestions(make_window):
    app, window = make_window(anilist_username="Alice", anilist_accounts=["Alice","Bob"])
    panel = window.ai_settings
    panel.key.setText("test-only-gemini-key")
    panel.enabled.setChecked(True)
    panel.tags.setText("Gore, Violence")
    panel.weights["themes"].setValue(135)
    panel.save()
    assert "test-only-gemini-key" not in window.cfg.path.read_text()
    assert "gemini" not in str(window._companion.local_preferences())
    window._switch_account_menu("Bob")
    assert not panel.key.text() and not panel.enabled.isChecked() and not panel.tags.text()
    window._switch_account_menu("Alice")
    assert panel.weights["themes"].value()==135 and panel.key.text()=="test-only-gemini-key"
    panel.clear_key()
    assert not window.cfg.data.gemini_keys


def test_organization_queue_collection_and_editor_modes(make_window, tmp_path):
    from PySide6.QtCore import Qt
    from src.ui.organization import OrganizationDialog, CollectionEditor
    from src.ui.library_editor import LibraryEditorDialog
    app, window = make_window(anilist_username="Alice", ui_layout="cinema", smooth_animations=False)
    window._library_modern.set_sections({"Watching": [
        {"anilist_id": 1, "title": "A title", "status": "CURRENT", "progress": 2, "episodes": 12, "duration": 24}]})
    def wait(task):
        if task.running:
            loop = QEventLoop(); task.completed.connect(loop.quit); QTimer.singleShot(4000, loop.quit); loop.exec()
            task.completed.disconnect(loop.quit)
        assert not task.running
    dialog = OrganizationDialog(window)
    wait(dialog.task)
    assert dialog.results.count() == 1
    assert dialog.selected()["unit"] == "3"
    editor = LibraryEditorDialog(window)
    wait(editor.task)
    assert editor.model.rowCount() == 1
    for mode in ("Poster grid", "Compact grid", "Landscape cards", "Detailed list", "Table"):
        editor.mode.setCurrentText(mode)
        editor.show(); app.processEvents()
        editor.views.currentWidget().selectAll()
        assert len(editor.selected()) == 1
    collection = CollectionEditor(dialog)
    collection.name.setText("Current")
    collection.add_rule({"field": "status", "op": "eq", "value": "CURRENT"})
    collection.validate()
    assert collection.result() == collection.DialogCode.Accepted
    from src.ui.smart_search import SmartSearchDialog
    decision = SmartSearchDialog(window)
    decision.budget.setValue(30)
    decision.pick()
    wait(decision.task)
    assert decision.list.count() == 1
    assert "24 min" in decision.list.item(0).data(Qt.UserRole)["search_source"]
    decision.deleteLater()
    collection.deleteLater(); editor.deleteLater(); dialog.deleteLater()


def test_v36_privacy_marketplace_and_account_surfaces(make_window, tmp_path):
    from src.ui.incognito import IncognitoDialog
    from src.ui.mini_companion import MiniCompanion
    from src.core.integrations import IntegrationManager
    app, window = make_window(anilist_username="Alice", anilist_accounts=["Alice", "Bob"], smooth_animations=False)
    def wait(task):
        if task.running:
            loop = QEventLoop(); task.completed.connect(loop.quit); QTimer.singleShot(4000, loop.quit); loop.exec()
            task.completed.disconnect(loop.quit)
        assert not task.running
    privacy = IncognitoDialog(window)
    privacy.enabled.setChecked(True); privacy.save(); app.processEvents()
    assert window.controller.privacy.active() and "On" in window.incognito_button.text()
    window._open_extensions()
    market = window._extensions
    wait(market.task)
    assert [market.tabs.tabText(i) for i in range(market.tabs.count())] == ["Installed", "Updates", "Health", "Developer"]
    assert market.list.model().rowCount() == 16
    market.search.setText("Crunchyroll"); assert market.list.model().rowCount() == 1
    market.run("reinstall"); wait(market.task)
    assert len(IntegrationManager(tmp_path / "private.sqlite3", "Alice").active()) == 16
    market.run("disable"); wait(market.task)
    assert len(IntegrationManager(tmp_path / "private.sqlite3", "Alice").active()) == 15
    window.controller.switch_anilist_account("Bob"); app.processEvents()
    assert not window.controller.privacy.active()
    assert market.closed and window._extensions.account == "Bob" and not window._extensions.search.text()
    wait(window._extensions.task)
    assert len(IntegrationManager(tmp_path / "private.sqlite3", "Bob").installed()) == 16
    privacy.deleteLater()


def test_arc_navigation_with_legacy_preferences(make_window, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from test_arcs import fixture_data, client_for
    from src.anime.tmdb_arcs import TMDBArcProvider
    app, window = make_window(anilist_username="Alice", ui_layout="cinema", smooth_animations=False, spoiler_protection=True)
    entry, show, responses = fixture_data()
    entry.update(progress=0, episode=1)
    document = TMDBArcProvider().fetch(client_for(responses, monkeypatch), show, entry)
    service = window.controller.arcs
    window._artwork._store(service.key(11061),
        {"signature": service.signature(entry), "entry": entry, "document": document},
        window._artwork.generation, ttl=86400)
    window._library_modern.set_sections({"Watching": [entry]})
    window.show(); app.processEvents()
    def wait(task):
        if task.running:
            loop = QEventLoop(); task.completed.connect(loop.quit); QTimer.singleShot(4000, loop.quit); loop.exec()
            task.completed.disconnect(loop.quit)
        assert not task.running
    page = window._details
    page.open(entry); wait(page.task)
    nav = page.arc_navigator; nav.mode.setCurrentIndex(1)
    root = nav.tree.topLevelItem(0); arc = root.child(0)
    assert root.isExpanded() and arc.isExpanded()
    assert arc.text(0) == document["arcs"][0]["name"]
    assert "Episode 1/1" in arc.child(0).text(0)
    assert [card[0] for card in page.cards] == [1, 3, 4]
    assert len(page.cards) <= 12
    nav.tree.setCurrentItem(root.child(1)); app.processEvents()
    assert [card[0] for card in page.cards] == [2, 5, 6]
    assert not hasattr(page, "spoiler_reveal")
    assert nav.tree.topLevelItem(0).child(1).text(0) == "Second Arc"
    assert not nav.art.isHidden() and "Episode still" in nav.art.toolTip()
    assert not nav.description.isHidden()
    nav.previous.click()
    assert nav.selected_id == document["arcs"][0]["id"]
    nav.mode.setCurrentIndex(0)
    assert page._arc_numbers is None
    page.open({"anilist_id": 999, "title": "No arc mapping", "episodes": 12}); wait(page.task)
    assert nav.isHidden() and len(page.cards) == 12
    assert not nav.document
    assert not window.cfg.data.episode_views == {}


def test_details_cached_tag_objects_load_episodes_and_arcs(make_window, monkeypatch):
    from src.core.private_store import account_key
    app, window = make_window(anilist_username="Alice", ui_layout="cinema", compact=True,
                              smooth_animations=False, spoiler_protection=False,
                              episode_views={account_key("Alice"): "grouped"})
    entries = [
        {"media_id": 11061, "title": "Hunter x Hunter (2011)", "episodes": 148,
         "progress": 2, "episode": 3, "media_status": "FINISHED"},
        {"media_id": 21, "title": "ONE PIECE", "episodes": None,
         "progress": 1162, "episode": 1163, "next_airing_episode": 1181,
         "media_status": "RELEASING"},
    ]
    for entry in entries:
        entry.update(status="CURRENT", tags=[{"name": "Adventure", "isAdult": False},
                                            "Ensemble Cast", {"name": None}, None])
    window._library_modern.set_sections({"Watching": entries})
    requested = []
    def details(entry, *_):
        requested.append(entry["media_id"])
        if entry["media_id"] == 21:
            raise OSError("Offline test")
        return {"description": "Loaded synopsis.", "tags": ["Adventure", "Ensemble Cast"]}
    monkeypatch.setattr("src.ui.details.load_details", details)
    def wait(task):
        if task.running:
            loop = QEventLoop(); task.completed.connect(loop.quit)
            QTimer.singleShot(4000, loop.quit); loop.exec()
            task.completed.disconnect(loop.quit)
        assert not task.running
    page = window._details
    for entry in entries:
        page.open(entry)
        assert page.cards  # Cached rendering must not prevent either worker starting.
        wait(page.task)
        assert page.arc_navigator.document is None
        assert 0 < len(page.cards) <= 12
        assert page.arc_navigator.isHidden()
        assert page.notice.text() != "Loading anime details…"
        if entry["media_id"] == 21:
            assert page.episode_count == 1180
            assert 1163 in [card[0] for card in page.cards]
            assert page._arc_numbers is None
            assert page.notice.text() == "Offline test" and not page.retry.isHidden()
        else:
            assert page.synopsis.text() == "Loaded synopsis."
    # Re-rendering must keep the selected ongoing episode without arc coverage.
    page.render()
    assert 1163 in [card[0] for card in page.cards]
    assert requested == [11061, 21]


def test_cinema_episode_cards_stay_compact_with_loaded_metadata(make_window, monkeypatch, tmp_path):
    app, window = make_window(ui_layout="cinema", compact=True, smooth_animations=False)
    entry = {"anilist_id": 21, "title": "ONE PIECE", "episodes": 1154,
             "episode": 1153, "progress": 1152, "media_status": "RELEASING"}
    window._library_modern.set_sections({"Watching": [entry]})
    def enrich(row, **kwargs):
        return dict(row, episode_title="A very long episode title with a dramatic subtitle " * 4,
                    episode_description="Episode description text " * 30)
    monkeypatch.setattr(window._artwork, "enrich", enrich)
    window._open_anime(entry)
    page = window._details
    if page.task.running:
        loop = QEventLoop(); page.task.completed.connect(loop.quit)
        QTimer.singleShot(4000, loop.quit); loop.exec()
        page.task.completed.disconnect(loop.quit)
    for theme in ("dark", "light", "oled"):
        window.cfg.set(theme=theme); window._apply_stylesheet()
        for width, height in ((1500, 1000), (950, 850)):
            window.resize(width, height); window.show(); app.processEvents()
            page.reflow(); app.processEvents()
            assert [c[0] for c in page.cards] == [1153, 1154]
            for _, art, _, _, card in page.cards:
                assert card.height() == 116 and art.height() == 100
                assert 130 <= art.width() <= 178
                assert card.title.x() > art.geometry().right()
                assert card.description.isVisible() and card.description.height() >= 24
                assert card.rect().contains(card.description.geometry())
                assert art.episode_toggle.isVisible()
            assert page.ranges.width() >= page.ranges.minimumSizeHint().width()
        page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())
        app.processEvents()
        page.grab().save(str(tmp_path / f"compact-episodes-{theme}.png"))


def test_v36_activity_explorer_bounded_history_themes_and_navigation(make_window, tmp_path):
    from datetime import date, timedelta
    from src.ui.insights import InsightsDialog
    from src.core.insights import build_insights
    app, window = make_window(anilist_username="Alice", smooth_animations=False)
    days = {(date.today()-timedelta(days=i)).isoformat(): 60 for i in range(5000)}
    anime = {"days": days, "titles": [{"title": f"Title {i}", "media_id": i+1,
             "seconds": 60, "days": {date.today().isoformat(): 60}, "genres": ["Adventure"]} for i in range(10000)]}
    result = build_insights(anime, date(1970, 1, 1), date.today(), all_time=True)
    dialog = InsightsDialog(window)
    if dialog.task.running:
        loop = QEventLoop(); dialog.task.completed.connect(loop.quit); QTimer.singleShot(4000, loop.quit); loop.exec()
        dialog.task.completed.disconnect(loop.quit)
    dialog.receive(dialog.generation, result)
    dialog.resize(1120, 800); dialog.show(); app.processEvents()
    dialog.grab().save(str(tmp_path / "activity-v36-wide.png")); dialog.hide()
    assert dialog.days.count() == 60 and dialog.titles.count() == 40
    dialog.title_search.setText("Title 9999"); dialog.filter_titles()
    assert dialog.titles.count() == 1
    for name in ("Activity", "Titles", "Genres", "Rewind", "Overview"):
        dialog.navigate(name); assert dialog.nav[name].isChecked()
    for theme in ("dark", "light", "oled"):
        window.cfg.set(theme=theme); window._apply_stylesheet()
        dialog.resize(600, 740); dialog.show(); app.processEvents()
        assert dialog.width() <= 600
        dialog.grab().save(str(tmp_path / f"activity-v36-{theme}.png"))
        dialog.hide()
    dialog.resize(500, 700); dialog.show(); app.processEvents()
    assert dialog.compact_nav.isVisible()
    dialog.compact_nav.setCurrentText("Rewind"); assert dialog.rewind_panel.isVisible()
    dialog.close(); dialog.deleteLater()
    # Deliver the dialog's deferred delete while its Python wrapper and parent
    # are both alive, before the fixture tears down the main window.
    app.sendPostedEvents(dialog, QEvent.DeferredDelete)


def test_organization_small_window_themes(make_window, tmp_path):
    from src.ui.organization import OrganizationDialog
    from src.ui.library_editor import LibraryEditorDialog
    app, window = make_window(anilist_username="Alice", ui_layout="cinema", smooth_animations=False)
    for theme in ("dark", "light", "oled"):
        window.cfg.set(theme=theme)
        window._apply_stylesheet()
        for cls in (OrganizationDialog, LibraryEditorDialog):
            dialog = cls(window)
            if dialog.task.running:
                loop = QEventLoop(); dialog.task.completed.connect(loop.quit)
                QTimer.singleShot(4000, loop.quit); loop.exec()
                dialog.task.completed.disconnect(loop.quit)
            dialog.resize(600, 700); dialog.show(); app.processEvents()
            assert dialog.width() <= 600, (cls.__name__, theme, dialog.minimumSizeHint().width())
            dialog.grab().save(str(tmp_path / f"{cls.__name__}-{theme}.png"))
            dialog.close(); dialog.deleteLater(); app.processEvents()


def test_workspace_home_hidden_work_and_account_switch(make_window, monkeypatch, tmp_path):
    from src.core.dashboard import preset, save_layout
    from src.core.private_store import PrivateStore
    from src.core.organization import Organization
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice",
                              ui_layout="cinema", smooth_animations=False)
    home = window._cinema_overview
    Organization(PrivateStore(window.controller.private_path, "Alice")).add(
        {"anilist_id": 3, "title": "Queued anime", "media_type": "ANIME"}, "3")
    remote_calls = []
    monkeypatch.setattr("src.anime.browse.catalogue", lambda *args: remote_calls.append(args) or {"entries": []})
    monkeypatch.setattr("src.anime.browse.recommendations", lambda *args: remote_calls.append(args) or {"entries": []})
    profile = preset("minimal")
    save_layout(window.cfg, "Alice", profile)
    window.show(); app.processEvents(); home.refresh()
    def wait(task):
        for _ in range(3):
            if not task.running:
                break
            loop = QEventLoop(); task.completed.connect(loop.quit); QTimer.singleShot(4000, loop.quit); loop.exec()
            task.completed.disconnect(loop.quit)
        assert not task.running
    wait(home.workspace.task)
    assert home.workspace.sections["queue"].results.count() == 1
    assert not remote_calls
    assert home.workspace.sections["queue"].results.item(0).text() == "Queued anime"
    # Hidden modules do not enqueue either storage or catalogue work.
    all_hidden = preset("minimal"); all_hidden["hidden"] = list(all_hidden["order"])
    save_layout(window.cfg, "Alice", all_hidden)
    with monkeypatch.context() as hidden:
        hidden.setattr(home.workspace.task, "submit", lambda *_: pytest.fail("Hidden module submitted work"))
        home.refresh()
    assert not remote_calls
    window.controller.switch_anilist_account("Bob")
    home.apply_sections(); home.workspace.refresh()
    assert home.workspace.sections["queue"].results.count() == 0
    assert home.dashboard_profile == preset()
    wait(home.workspace.task)


def test_notification_inbox_and_scoped_palette(make_window, tmp_path):
    from PySide6.QtCore import Qt
    from src.core.notifications import NotificationCenter
    from src.core.private_store import PrivateStore
    from src.core.organization import Organization
    from src.ui.notifications import NotificationDialog
    from src.ui.quick_search import QuickSearch
    app, window = make_window(anilist_username="Alice", smooth_animations=False)
    path = window.controller.private_path
    center = NotificationCenter(PrivateStore(path, "Alice"))
    center.add("queue", "test", "Queue ready", "Private to Alice", action="queue")
    Organization(PrivateStore(path, "Alice")).add({"anilist_id": 7, "title": "Moon anime"}, "3")
    def wait(task):
        for _ in range(3):
            if not task.running:
                break
            loop = QEventLoop(); task.completed.connect(loop.quit); QTimer.singleShot(4000, loop.quit); loop.exec()
            task.completed.disconnect(loop.quit)
        assert not task.running
    dialog = NotificationDialog(window); wait(dialog.task)
    assert dialog.results.count() == 1
    dialog.results.setCurrentRow(0); dialog.change(read=True); wait(dialog.writer); wait(dialog.task)
    assert center.unread_count() == 0
    for theme in ("dark", "light", "oled"):
        window.cfg.set(theme=theme); window._apply_stylesheet()
        themed = NotificationDialog(window); wait(themed.task)
        themed.resize(600, 700); themed.show(); app.processEvents()
        assert themed.width() <= 600
        themed.grab().save(str(tmp_path / f"inbox-{theme}.png"))
        themed.close(); themed.deleteLater()
    palette = QuickSearch(window); palette.present(); wait(palette.workspace_task)
    palette.search.setText("@queue moon")
    assert palette.results.count() == 1
    assert palette.results.item(0).data(Qt.UserRole)["media_type"] == "ANIME"
    assert not palette.timer.isActive()
    palette.search.setText("> notifications")
    assert palette.results.count() == 1
    window.controller._account_generation += 1
    palette.activate(palette.results.item(0))
    assert not palette.isVisible()
    dialog.close(); dialog.deleteLater(); palette.deleteLater()


def test_reference_popups_dashboard_controls_and_airing_cards(make_window, tmp_path):
    import time
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton
    from src.ui.dashboard import DashboardEditor
    from src.ui.notifications import NotificationDialog
    from src.ui.quick_search import QuickSearch
    from src.core.notifications import NotificationCenter
    from src.core.private_store import PrivateStore
    app, window = make_window(ui_layout="cinema", anilist_username="Alice", smooth_animations=False)
    window.resize(1200,900); window.show(); app.processEvents()
    center = NotificationCenter(PrivateStore(window.controller.private_path,"Alice"))
    center.add("extension","fixture","Browser connection lost","Open detection diagnostics to review the current connection.",action="diagnostics")
    center.add("recaps","fixture","Your activity is ready","Explore your recorded anime activity.",action="insights")
    def wait(task):
        if task.running:
            loop = QEventLoop(); task.completed.connect(loop.quit)
            QTimer.singleShot(4000,loop.quit);loop.exec();task.completed.disconnect(loop.quit)
        assert not task.running
    for theme in ("dark","light","oled"):
        window.cfg.set(theme=theme);window._apply_stylesheet()
        for width in (820,560):
            for cls in (NotificationDialog,DashboardEditor,QuickSearch):
                dialog = cls(window)
                if cls is QuickSearch:
                    dialog.present();wait(dialog.workspace_task)
                    dialog.search.setText("> ")
                    dialog.scope_buttons["queue"].click()
                    assert dialog.search.text().startswith("@queue")
                    dialog.search.setText("> ")
                elif cls is NotificationDialog:
                    wait(dialog.task)
                dialog.resize(width,640);dialog.show();app.processEvents()
                assert dialog.width() <= width, (cls.__name__, dialog.minimumSizeHint())
                assert dialog.backdrop is not None and dialog.backdrop.isVisible()
                if cls is DashboardEditor:
                    item = dialog.list.item(0); old = item.checkState()
                    rect = dialog.list.visualItemRect(item)
                    QTest.mouseClick(dialog.list.viewport(),Qt.LeftButton,pos=QPoint(rect.left()+42,rect.center().y()))
                    assert item.checkState() != old
                    QTest.keyClick(dialog.list,Qt.Key_Space)
                    assert item.checkState() == old
                    dialog.move(1)
                    assert dialog.list.item(1) is item
                dialog.grab().save(str(tmp_path/f"{cls.__name__}-{theme}-{width}.png"))
                dialog.reject();app.processEvents()
                assert dialog.backdrop is None
                dialog.deleteLater();app.processEvents()
        panel = window._airing_panel
        window._navigate(window._library_tab_index);window._show_next_airing()
        panel.set_schedule("Alice",[{"anilist_id":1,"title":"An upcoming series",
            "next_airing_episode":10,"next_airing_at":time.time()+3*86400+4567}],
            {"enabled":False,"lead_minutes":15},time.time())
        app.processEvents()
        assert panel.clock.isActive()
        panel.grab().save(str(tmp_path/f"airing-{theme}.png"))
        window._show_library_calendar(False);app.processEvents()
        assert not panel.clock.isActive()
    assert not any("evidence" in button.text().lower() for button in window._details.findChildren(QPushButton))


def test_account_switch_animation_loading_and_reduced_motion(make_window, tmp_path):
    from PySide6.QtTest import QSignalSpy
    app, window = make_window(ui_layout="cinema",anilist_accounts=["Alice","Bob"],anilist_username="Alice",
                              smooth_animations=True)
    window.show();app.processEvents()
    window._show_account_menu();menu = window._account_menu
    assert menu.motion.state() == QAbstractAnimation.Running
    assert QSignalSpy(menu.motion.finished).wait(3000)
    assert menu.windowOpacity() > .99
    next(row for row in menu.rows if row.account=="Bob").click()
    assert menu._closing and window.controller.active_anilist_account == "Alice"
    assert QSignalSpy(menu.motion.finished).wait(3000)
    assert window.controller.active_anilist_account == "Bob"
    assert window._account_transition.isVisible()
    window._account_transition.grab().save(str(tmp_path/"switching.png"))
    assert QSignalSpy(window._account_transition.fade.finished).wait(3000)
    assert not window._account_transition.isVisible() and not window._account_transition.clock.isActive()
    window.cfg.set(smooth_animations=False)
    window._show_account_menu();menu = window._account_menu
    assert menu.motion is None
    next(row for row in menu.rows if row.account=="Alice").click()
    app.processEvents()
    assert window.controller.active_anilist_account == "Alice"
    assert not window._account_transition.isVisible()
    window.cfg.set(smooth_animations=True,performance_profile="low")
    window._switch_account_menu("Bob")
    assert not window._account_transition.clock.isActive()
    app.processEvents()
    assert not window._account_transition.isVisible()


def test_oauth_client_secret_reused_across_accounts_and_disconnect(make_window, monkeypatch):
    captured = []
    class Login:
        def __init__(self, client_id, complete, client_secret=""):
            captured.append((client_id,client_secret)); self.launch_url="https://example.org/login"
        def start(self): pass
        def cancel(self): pass
    monkeypatch.setattr("src.anime.oauth.OAuthLogin",Login)
    monkeypatch.setattr("src.ui.app.webbrowser.open",lambda *_: True)
    app, window = make_window(anilist_client_id="123",anilist_accounts=["Alice","Bob"],anilist_username="Alice",
                              smooth_animations=False)
    window.anilist_secret_edit.setText("shared-private-client-secret")
    window._on_anilist_login()
    assert captured[-1] == ("123","shared-private-client-secret")
    window._on_anilist_login()  # Cancel this attempt, not the saved application credential.
    window._switch_account_menu("Bob")
    window._on_anilist_disconnect()
    window._on_anilist_login()
    assert captured == [("123","shared-private-client-secret")]*2
    assert ConfigManager(window.cfg.path).data.anilist_client_secret == "shared-private-client-secret"
    window._on_anilist_login()


def test_all_anime_home_modules_load(make_window, monkeypatch, tmp_path):
    from src.core.dashboard import preset, save_layout
    from src.core.journal import Journal
    from src.core.media import MediaKey
    app, window = make_window(anilist_username="Alice", ui_layout="cinema", smooth_animations=False)
    path = window.controller.private_path
    Journal(path, "Alice").save(MediaKey("ANIME", 7), "12.50", "Private note", [])
    monkeypatch.setattr("src.anime.browse.catalogue", lambda *args: {"entries": [{"anilist_id": 1, "title": "Trending"}]})
    monkeypatch.setattr("src.anime.browse.recommendations", lambda *args: {"entries": [{"anilist_id": 2, "title": "Suggestion"}]})
    layout = preset(); layout["hidden"] = []
    save_layout(window.cfg, "Alice", layout)
    window.show(); app.processEvents()
    home = window._cinema_overview; home.refresh()
    for task in (home.workspace.task, home.workspace.remote):
        for _ in range(3):
            if not task.running:
                break
            loop = QEventLoop(); task.completed.connect(loop.quit); QTimer.singleShot(4000, loop.quit); loop.exec()
            task.completed.disconnect(loop.quit)
        assert not task.running
    sections = home.workspace.sections
    assert sections["statistics"].results.count() == 1, sections["statistics"].notice.text()
    assert not {"journals", "bookmarks"} & sections.keys()
    assert Journal(path, "Alice").get(MediaKey("ANIME", 7), "12.50")["body"]["note"] == "Private note"
    assert sections["recommendations"].results.count() == 1
    assert sections["trending"].results.count() == 1
    assert "chapters" not in sections and "reading" not in home.sections
    for theme in ("dark", "light", "oled"):
        window.cfg.set(theme=theme); window._apply_stylesheet()
        window.resize(600, 850); app.processEvents()
        assert home.widget().width() <= home.viewport().width()
        window.grab().save(str(tmp_path / f"home-{theme}.png"))


def test_mini_account_boundary_and_retired_bookmarks(make_window, monkeypatch, tmp_path):
    from src.core.bookmarks import Bookmarks
    from src.core.private_store import PrivateStore
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice", smooth_animations=False)
    service = Bookmarks(PrivateStore(window.controller.private_path, "Alice"))
    row = service.save({"media": "anilist:ANIME:1", "title": "Saved scene", "unit": "3", "timestamp": 42,
                        "note": "Secret scene", "url": "https://show.example/3", "spoiler": True})
    assert not hasattr(window, "_bookmark_current")
    assert not hasattr(window, "_open_bookmarks")
    generation = window.controller._account_generation
    monkeypatch.setattr(window.controller, "playback_snapshot", lambda: {
        "generation": generation, "account": "Alice", "body": row["body"]}
        if window.controller._account_generation == generation else None)
    window._open_mini_companion()
    mini = window._mini_companion
    assert not hasattr(mini, "bookmark")
    assert mini.title.text() == "Saved scene" and mini.timer.isActive()
    for theme in ("dark", "light", "oled"):
        window.cfg.set(theme=theme); window._apply_stylesheet(); mini.refresh()
        mini.resize(380, 340); app.processEvents()
        assert mini.width() <= 380
        mini.grab().save(str(tmp_path / f"mini-{theme}.png"))
    window.controller.switch_anilist_account("Bob"); app.processEvents(); mini.refresh()
    assert "Saved scene" not in mini.title.text()
    assert not mini.open.isEnabled()
    assert service.records()[0]["body"]["note"] == "Secret scene"
    mini.hide(); assert not mini.timer.isActive()
    assert window.cfg.data.mini_companion["geometry"]


def test_rewind_resolution_provenance_and_backup_restore_ui(make_window, tmp_path):
    from src.ui.rewind import RewindDialog, rewind_image
    from src.ui.backup import BackupDialog
    from src.core.private_store import PrivateStore, account_key
    app, window = make_window(anilist_username="Alice", smooth_animations=False)
    rewind = RewindDialog(window)
    def wait(task):
        if task.running:
            loop = QEventLoop(); task.completed.connect(loop.quit); QTimer.singleShot(6000, loop.quit); loop.exec()
            task.completed.disconnect(loop.quit)
        assert not task.running
    wait(rewind.task)
    assert len(rewind.canvas.slides) == 6
    assert "measured" in rewind.canvas.slides[0]["caption"]
    rewind.move(1); assert rewind.canvas.index == 1 and rewind.effect.opacity() == 1
    image = rewind_image(rewind.canvas.slides[1], 1, 6, 3840, 2160)
    assert image.width() == 3840 and image.height() == 2160 and not image.isNull()
    for theme in ("dark", "light", "oled"):
        window.cfg.set(theme=theme); window._apply_stylesheet()
        themed = RewindDialog(window, rewind.snapshot)
        themed.resize(600, 700); themed.show(); app.processEvents()
        assert themed.width() <= 600
        themed.grab().save(str(tmp_path / f"rewind-{theme}.png"))
        themed.close(); themed.deleteLater()
    backup = BackupDialog(window)
    backup.loaded("inspect", {"manifest": {"schema": 1, "preferences": {}, "accounts": ["Alice"],
        "documents": [{"owner": account_key("Alice"), "collection": "workspace", "identity": "restored-test",
                       "revision": 1, "updated": 0, "body": {"value": "Restored"}}],
        "reading_sessions": [], "histories": {}}})
    assert backup.restore_button.isEnabled()
    generation = window.controller._account_generation
    backup.restore(); wait(backup.task)
    assert window.controller._account_generation == generation+1
    assert "Restored 1" in backup.notice.text()
    assert PrivateStore(window.controller.private_path, "Alice").get("workspace", "restored-test")
    assert not rewind.current_account()
    backup.close(); backup.deleteLater(); rewind.close(); rewind.deleteLater()


def test_pending_sync_review_is_account_bound(make_window, tmp_path):
    from src.core.anime_sync import AnimeSyncQueue
    from src.ui.sync_queue import SyncQueueDialog
    app, window = make_window(anilist_username="Alice", ui_layout="cinema", smooth_animations=False)
    queue = AnimeSyncQueue(tmp_path / "private.sqlite3", "Alice")
    queue.enqueue(42, 3, 12, "Private title", 150, 100)
    dialog = SyncQueueDialog(window)
    assert dialog.rows.count() == 1
    window.controller.switch_anilist_account("Bob")
    dialog.refresh()
    assert "Account changed" in dialog.notice.text()
    assert len(queue.rows()) == 1
    dialog.deleteLater()


def test_reading_navigation_and_controller_removed_preserving_legacy_records(make_window, tmp_path):
    from src.core.private_store import PrivateStore
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice",
                              ui_layout="cinema", smooth_animations=False)
    entry = {"anilist_id": 12, "media_type": "MANGA", "title": "Reading test",
              "chapters": 20, "genres": ["Drama"], "format": "MANGA"}
    store = PrivateStore(window.controller.private_path, "Alice")
    store.put("reading", "anilist:MANGA:12", dict(entry, chapter="3.5", note="Alice private"))
    old = store.get("reading", "anilist:MANGA:12")
    assert not hasattr(window, "_reading")
    assert not hasattr(window.controller, "reading_tracker")
    assert not hasattr(window.controller, "reading_state")
    page = window.stack.currentWidget()
    window._open_anime(entry)
    assert window.stack.currentWidget() is page
    assert window.tabbar.count() == len(window._page_names)
    window.controller.switch_anilist_account("Bob")
    window._populate_anilist_accounts()
    assert store.get("reading", "anilist:MANGA:12") == old
    assert not PrivateStore(store.path, "Bob").list("reading")


def test_removed_guides_migrate_dashboard_and_do_not_surface(make_window, tmp_path):
    from src.core.dashboard import layout_for, SECTIONS
    from src.core.private_store import PrivateStore, account_key
    from src.core.palette import workspace_entries, SCOPES
    from src.core.workspace import build_workspace
    profile = {"order": ["guides", "reading"], "hidden": ["guides"], "pinned": ["guides"],
               "sizes": {"guides": "large"}, "densities": {"guides": "compact"}}
    app, window = make_window(ui_layout="cinema", current_tab=8, sidebar_order=[8,5,6,7,0],
                              dashboard_layouts={account_key(""): profile}, smooth_animations=False)
    window.show(); app.processEvents()
    assert window.tabbar.count() == len(window._page_names) and "Guides" not in window._page_names
    assert "guides" not in SECTIONS and "guides" not in SCOPES
    assert layout_for(window.cfg, "")["order"][0] == "hero"
    store = PrivateStore(tmp_path / "private.sqlite3", "")
    store.put("guides", "archived", {"schema": 1, "title": "Archived guide", "entries": []})
    assert not any(row.get("workspace_kind") == "guides" for row in workspace_entries(store))
    assert "guides" not in build_workspace(store, [])
    assert store.get("guides", "archived")  # Removing a feature never deletes private history.


def test_expansion_insights_dashboard_settings_and_commands(make_window, tmp_path):
    from PySide6.QtCore import Qt
    from src.ui.insights import InsightsDialog
    from src.ui.dashboard import DashboardEditor
    from src.ui.quick_search import QuickSearch
    app, window = make_window(anilist_accounts=["Alice"], anilist_username="Alice",
                              ui_layout="cinema", smooth_animations=False)
    def wait(task):
        if task.running:
            loop = QEventLoop(); task.completed.connect(loop.quit)
            QTimer.singleShot(3000, loop.quit); loop.exec()
            task.completed.disconnect(loop.quit)
        assert not task.running
    window.show(); app.processEvents()
    dashboard = window._cinema_overview
    dashboard.refresh(); wait(dashboard.workspace.task)
    assert "reading" not in dashboard.sections
    editor = DashboardEditor(window)
    editor.list.item(0).setCheckState(Qt.Unchecked)
    moved = editor.list.item(2).data(Qt.UserRole)
    editor.list.setCurrentRow(2); editor.move(-1); editor.save()
    dashboard.apply_sections()
    assert dashboard.hero.isHidden()
    assert window.cfg.data.dashboard_order[1] == moved
    editor.deleteLater()
    window.settings_search.setText("performance")
    visible = [s for s in window._settings_sections if not s.isHidden()]
    assert len(visible) == 1 and "Experience" in visible[0].toggle.text()
    window.settings_search.clear()
    assert all(not s.isHidden() for s in window._settings_sections)
    dialog = InsightsDialog(window); wait(dialog.task)
    assert dialog.snapshot["mode"] == "Anime"
    assert "confirmed_chapters" not in dialog.snapshot
    assert "reading_measured" not in dialog.snapshot["totals"]
    dialog.close(); dialog.deleteLater()
    search = QuickSearch(window); search.present(); search.search.setText("> reading")
    assert search.results.count() == 0
    search.search.setText("> history")
    assert search.results.count() == 1
    search.activate_current()
    assert window.tabbar.currentIndex() == window._history_tab_index
    search.deleteLater()


def test_expansion_narrow_layouts_and_retired_controls(make_window, tmp_path, monkeypatch):
    app, window = make_window(ui_layout="cinema", smooth_animations=False, spoiler_protection=True)
    def wait(task):
        if task.running:
            loop = QEventLoop(); task.completed.connect(loop.quit)
            QTimer.singleShot(3000, loop.quit); loop.exec(); task.completed.disconnect(loop.quit)
        assert not task.running
    window.resize(600, 900); window.show(); app.processEvents()
    for width in (600, 780, 1200):
        window.resize(width, 900)
        window._navigate(window._library_tab_index); app.processEvents()
        assert window.stack.currentWidget().width() <= window.stack.width()
        window._navigate(window._settings_tab_index); window.settings_search.setText("performance")
        app.processEvents()
        assert window._settings_page.widget().width() <= window._settings_page.viewport().width()
        window.settings_search.clear()
    entry = {"anilist_id": 20, "title": "Example", "episodes": 12, "description": "Plot spoiler"}
    monkeypatch.setattr(window._artwork, "enrich", lambda row, **kwargs: dict(
        row, episode_title="Secret reveal", episode_description="Hidden plot", episode_art="https://example.org/episode.jpg"))
    window._open_anime(entry); wait(window._details.task); app.processEvents()
    details = window._details
    assert not any(hasattr(details, name) for name in ("spoiler_reveal", "journal", "timeline", "franchise"))
    assert details.synopsis.text() == "Plot spoiler"
    assert details.cards[0][2].text().endswith("Secret reveal")


def test_sidebar_custom_order_resource_profile_and_controller_actions(make_window):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPushButton
    from src.ui.dashboard import NavigationEditor
    from src.ui.experience import ExperienceSettings
    app, window = make_window(ui_layout="cinema", smooth_animations=False)
    window.resize(1200, 900); window.show(); app.processEvents()
    editor = NavigationEditor(window)
    editor.list.setCurrentRow(5); editor.move(-1)
    editor.list.item(1).setCheckState(Qt.Unchecked); editor.save()
    assert window.cfg.data.sidebar_order[4] == 4
    assert window._nav_buttons[1].isHidden()
    assert window._sidebar_layout.indexOf(window._brand) == 0
    assert not window._nav_buttons[window._settings_tab_index].isHidden()
    editor.deleteLater()
    settings = window.findChild(ExperienceSettings)
    settings.sidebar.setCurrentIndex(settings.sidebar.findData("compact"))
    assert window._sidebar.width() == 80
    window._sync_sidebar()
    assert window._sidebar.width() == 80
    settings.performance.setCurrentIndex(settings.performance.findData("low"))
    assert window._images.budget == 32*1024*1024
    assert window._images.pool.maxThreadCount() == 1
    assert not window.cfg.data.smooth_animations and not window.cfg.data.glass_effects
    target = QPushButton("Controller action", window); target.setCheckable(True); target.show(); target.setFocus()
    app.processEvents()
    window._controller_navigation.send(0x1000, window)
    assert target.isChecked()
    target.deleteLater()


def test_companion_handoff_tracks_live_player_and_rejects_stale_accounts(make_window, monkeypatch):
    from src.ui.companion import PlaybackHandoff
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice")
    panel = window._companion
    panel.save_session("alice", {"url": "https://example.com", "token": "test-session"})
    ctrl = window.controller
    dialog = PlaybackHandoff(panel)
    point = dict(media="anilist:ANIME:1", unit="3", timestamp=42, duration=1080)
    player = dict(point, url="https://example.org/3", title="Show")
    requests, seeks = [], []
    monkeypatch.setattr(ctrl, "playback_snapshot", lambda: dict(body=player, generation=ctrl._account_generation))
    monkeypatch.setattr(ctrl, "handoff_position", lambda *args: point)
    monkeypatch.setattr(ctrl, "request_player_action", lambda *args: seeks.append(args))
    def request(base, path, token, payload):
        assert path == "continuity"
        requests.append(payload)
        return dict(account="Alice", version=len(requests), position=(payload or {}).get("position"))
    monkeypatch.setattr("src.ui.companion.companion_request", request)
    monkeypatch.setattr(dialog.task, "submit", lambda epoch, work: dialog.received(epoch, work()))
    dialog.run("share")
    assert not requests
    dialog.run("load")
    dialog.run("share")
    assert requests == [None, {"version": 1, "position": point}]
    player["unit"] = "4"
    dialog.run("resume")
    assert not seeks
    player["unit"] = "3"
    dialog.run("resume")
    assert seeks == [("seekTo", ctrl._account_generation, player)]
    ctrl.switch_anilist_account("Bob")
    dialog.run("clear")
    assert len(requests) == 2
    dialog.deleteLater()


def test_companion_rejects_old_account_callbacks_and_preserves_inflight_edits(make_window, monkeypatch):
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice")
    panel = window._companion
    window.cfg.set(companion_sessions={"alice": {"token": "a"*64, "url": "https://example.workers.dev"}},
                   taste_profiles={"alice": {"favorite_genres": ["Fantasy"]}})
    old_snapshot = panel.local_preferences()
    window.cfg.set(taste_profiles={"alice": {"favorite_genres": ["Drama"]}})
    monkeypatch.setattr(panel, "sync", lambda: None)
    panel.receive((panel.sequence, "alice", "sync"), {
        "account": "Alice", "version": 2, "preferences": {"favorite_genres": ["Fantasy"]},
        "library": [], "_local_snapshot": old_snapshot,
    })
    assert window.cfg.data.taste_profiles["alice"]["favorite_genres"] == ["Drama"]
    assert window.cfg.data.companion_sessions["alice"]["version"] == 2
    old_sequence = panel.sequence
    panel.link.setText("https://example.workers.dev/#pair=secret")
    window.controller.switch_anilist_account("Bob")
    window._populate_anilist_accounts()
    assert not panel.link.text()
    window.controller.switch_anilist_account("Alice")
    window._populate_anilist_accounts()
    panel.receive((old_sequence, "alice", "pair"), {"url": "https://example.workers.dev/#pair=stale"})
    assert not panel.link.text()


def test_custom_themes_copy_art_persist_and_keep_banner_during_playback(make_window, tmp_path):
    from PySide6.QtGui import QImage, QColor, QPixmap
    from src.ui.theme_editor import ThemeEditor
    from src.ui.theme_art import theme_art, theme_definition
    app, window = make_window(smooth_animations=False)
    source = tmp_path / "original.png"
    image = QImage(300, 60, QImage.Format_RGB32); image.fill(QColor("#e18439")); image.save(str(source))
    editor = ThemeEditor(window)
    editor.name.setText("My sunset")
    editor.paths["top_banner"] = str(source)
    editor.accent = "#e18439"
    editor.save()
    key = window.cfg.data.artwork_theme
    assert key.startswith("custom:")
    source.unlink()
    saved = ConfigManager(window.cfg.path).data
    art = theme_art(key, custom=theme_definition(saved))
    assert not art.isNull()
    assert art.toImage().pixelColor(0, 0).name() == "#e18439"
    assert not theme_art(key, sidebar=True, custom=theme_definition(saved)).isNull()
    window.show(); app.processEvents()
    before = window._page_heading.grab().toImage()
    cover = QPixmap(40, 40); cover.fill(QColor("#00ff00"))
    window._page_heading.art = cover
    window._current_payload = {"title": "Playing"}
    window._page_heading.update(); app.processEvents()
    assert window._page_heading.grab().toImage() == before
    editor.deleteLater()
    edit = ThemeEditor(window); edit.delete()
    assert key not in window.cfg.data.custom_themes
    assert window.cfg.data.artwork_theme == "Midnight Violet"
    edit.deleteLater()


def test_history_notifications_cannot_restore_the_previous_account(make_window):
    app,window=make_window(anilist_accounts=["Alice","Bob"],anilist_username="Alice",smooth_animations=False)
    ctrl=window.controller
    ctrl.recent.add({"title":"Alice only","episode":1})
    old=ctrl.recent.items()
    ctrl.switch_anilist_account("Bob")
    window._populate_anilist_accounts()
    ctrl.bridge.recent.emit(old)
    app.processEvents()
    assert window._last_recent == []
    assert not ctrl.watchlog.history(ctrl.recent.items())
    ctrl.switch_anilist_account("Alice")
    window._populate_anilist_accounts()
    assert window._last_recent[0]["title"] == "Alice only"


def test_airing_dashboard_switches_accounts_rejects_stale_fetch_and_survives_layouts(make_window):
    import time
    from PySide6.QtCore import Qt
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice",
                              smooth_animations=False)
    now = time.time()
    entry = {"anilist_id": 1, "title": "Upcoming episode", "next_airing_at": now + 3600,
             "next_airing_episode": 3, "progress": 2}
    generation = window.controller._account_generation
    window._on_library_loaded({"username": "Alice", "sections": {"Watching": [entry]},
                               "fetched_at": now, "generation": generation})
    panel = window._airing_panel
    assert panel.list.count() == 1
    assert "Episode 3" in panel.list.item(0).text()
    panel.enabled.setChecked(True)
    assert window.cfg.data.airing_preferences["alice"]["enabled"]
    activated = []
    panel.activated.connect(activated.append)
    panel.list.itemActivated.emit(panel.list.item(0))
    assert activated[0]["anilist_id"] == 1
    window.controller.switch_anilist_account("Bob")
    window._populate_anilist_accounts()
    assert panel.list.count() == 0 and not panel.enabled.isChecked()
    window.controller.switch_anilist_account("Alice")
    window._populate_anilist_accounts()
    window._on_library_loaded({"username": "Alice", "sections": {"Watching": [entry]},
                               "fetched_at": now, "generation": generation})
    assert panel.list.count() == 0
    window._on_library_loaded({"username": "Alice", "sections": {"Watching": [entry]}, "fetched_at": now})
    for width in (600, 780, 1200):
        window.tabbar.setCurrentIndex(window._library_tab_index)
        window._show_next_airing(); window.show(); window.resize(width, 850)
        for _ in range(3): app.processEvents()
        assert panel.isVisible()
        assert window._library_page.widget().width() <= window._library_page.viewport().width()
        assert panel.list.item(0).data(Qt.UserRole)["anilist_id"] == 1
        window._library_back.click()
        assert panel.isHidden()


def test_diagnostics_panel_updates_without_probing_network(make_window, monkeypatch):
    from src.ui.diagnostics import DiagnosticsDialog
    app, window = make_window(smooth_animations=False)
    def forbidden():
        raise AssertionError("Diagnostics must not probe the browser on the UI thread")
    monkeypatch.setattr(window.controller.chrome, "is_available", forbidden)
    window.controller._diagnostic = {"stage": "no_video", "source": "Extension",
        "generation": window.controller._account_generation, "tabs": 2}
    window._refresh_extension_diagnostics()
    panel = window._detection_diagnostics
    assert panel.heading.text() == "No readable video"
    assert panel.fields["Detection source"].text() == "Extension · 2 tab(s)"
    window.controller.extension.note_activity()
    window._on_chrome_status("Bridge · Connected", True)
    window._refresh_extension_diagnostics()
    assert window.chrome_chip.text() == "Bridge · Waiting for video"
    assert window.chrome_chip.objectName() == "chipOk"
    assert "Extension: connected" in window.extension_diagnostics.text()
    assert "Reload/update" not in window.extension_diagnostics.text()
    window.cfg.set(detection_enabled=False)
    window._refresh_extension_diagnostics()
    assert "paused" in panel.heading.text()
    window._load_toggles_from_config()
    dialog = DiagnosticsDialog(window); dialog.show(); app.processEvents()
    dialog.resume.click(); dialog.refresh()
    assert window.cfg.data.detection_enabled
    assert not dialog.resume.isEnabled()
    assert not window.port_spin.isEnabled() and not window.auto_chrome_check.isEnabled()
    window.debug_fallback.click()
    assert window.cfg.data.remote_debugging_fallback and window.port_spin.isEnabled()
    dialog.connection.repair.click()
    assert not dialog.connection.repair.isEnabled()
    assert dialog.connection.state.text() == "Reconnecting"
    window.resize(600, 500)
    window._update_header_for_width()
    assert not window.chrome_chip.isHidden() and window.chrome_chip.width() < 50
    assert "Open diagnostics" in window.chrome_chip.accessibleName()
    dialog.close()
    assert not dialog.timer.isActive()
    dialog.deleteLater()


def test_reminder_timer_delivers_once_per_account_and_keeps_schedule_on_error(make_window, monkeypatch):
    import time
    from types import SimpleNamespace
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice")
    from src.core.notifications import preferences
    from src.core.private_store import PrivateStore
    for account in ("Alice", "Bob"):
        PrivateStore(window.controller.private_path, account).put(
            "workspace", "notifications", preferences({"quiet": False}))
    def wait():
        task = window._notifications.task
        for _ in range(5):
            if not task.running:
                break
            loop = QEventLoop(); task.completed.connect(loop.quit); QTimer.singleShot(4000, loop.quit); loop.exec()
            task.completed.disconnect(loop.quit)
        assert not task.running
    sent = []
    monkeypatch.setattr(window, "_notify", lambda title, message: sent.append((title, message)))
    monkeypatch.setattr("src.ui.app.QSystemTrayIcon.supportsMessages", lambda: True)
    window._tray = SimpleNamespace(isVisible=lambda: True)
    now = time.time()
    entry = {"anilist_id": 1, "title": "Airing show", "next_airing_at": now + 100,
             "next_airing_episode": 3, "progress": 2}
    window._on_library_loaded({"username": "Alice", "sections": {"Watching": [entry]}, "fetched_at": now})
    wait()
    assert not sent
    window._airing_panel.enabled.setChecked(True)
    window._airing_tick(); window._airing_tick()
    wait()
    assert len(sent) == 1 and "Episode 3" in sent[0][1]
    window._on_library_loaded({"username": "Alice", "message": "Temporarily offline"})
    assert window._airing_panel.list.count() == 1
    assert "offline" in window._airing_panel.summary.text()
    assert window._airing_reminders.updated_at == now
    window.controller.switch_anilist_account("Bob"); window._populate_anilist_accounts()
    window._on_library_loaded({"username": "Bob", "sections": {"Watching": [entry]}, "fetched_at": now})
    wait()
    assert len(sent) == 1
    window._airing_panel.enabled.setChecked(True)
    wait()
    assert len(sent) == 2
    window._tray = None


def test_presence_designer_save(make_window):
    from src.ui.presence_designer import PresenceDesigner
    from src.core.presence import build_presence
    app,window=make_window(anilist_accounts=["Alice"],anilist_username="Alice",smooth_animations=False)
    designer=PresenceDesigner(window);designer.enabled.setChecked(True)
    assert not hasattr(designer, "spoiler")
    assert designer.mode.findData("spoiler") < 0
    assert designer.presets.findData(":spoiler-free") < 0
    designer.details.setText("{title} · {site}");designer.save()
    assert window.cfg.data.presence_design["enabled"]
    data={"title":"Example","website":"Test","episode":1,"session_start":10}
    assert build_presence(data,window.cfg.data)["details"]=="Example · Test"
    designer.close();designer.deleteLater()


def test_shared_poster_layout_hover_and_topbar_titles(make_window, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    app, window = make_window(navigation_layout="top", smooth_animations=True)
    window.resize(1680, 840)
    window.show()
    browse, library = window._browse, window._library_modern
    monkeypatch.setattr(browse.task, "submit", lambda *args: None)
    rows = [{"title": f"Anime {i}", "anilist_id": i, "status": "CURRENT",
             "episodes": 12, "progress": 2} for i in range(1, 24)]
    window._on_library_loaded({"username": "", "sections": {"Watching": rows}})
    window._navigate(3)
    app.processEvents()
    size = library.grid.gridSize()
    badge = library.grid.badge_rect(library.grid.item(0))
    library_corner = library.grid.viewport().grab(badge.toRect()).toImage()
    window._topbar.nav.buttons[1].click()
    browse.receive(browse.generation, 1, {"entries": rows})
    app.processEvents()
    grid = browse.grid
    assert window._topbar.logo.x() >= 24
    assert window.library_title.font() == browse.heading.font()
    assert window.library_title.foregroundRole() == browse.heading.foregroundRole()
    assert browse.sort.palette().button().color() == browse.controls["genre"].palette().button().color()
    assert size == grid.gridSize()
    item = grid.item(0)
    assert badge == grid.badge_rect(item)
    window._tab_anim_stop()
    assert grid.viewport().grab(badge.toRect()).toImage() == library_corner
    QTest.mouseMove(grid.viewport(), grid.visualItemRect(grid.item(1)).center())
    QTest.mouseMove(grid.viewport(), grid.visualItemRect(item).center())
    QTest.qWait(250)
    assert grid.badge_rect(item).top() == badge.top()-4
    assert not grid.hover_timer.isActive()
    window.animations_check.setChecked(False)
    assert grid.badge_rect(item) == badge and not grid._lifts
    QTest.mouseClick(grid.viewport(), Qt.LeftButton, pos=badge.center().toPoint())
    assert library._status_menu.isVisible()
    library._status_menu.close()


def test_dynamic_backdrop_tracks_current_playback_and_incognito(make_window):
    from PySide6.QtGui import QPixmap, QColor
    app, window = make_window(theme="dark", auto_accent=False, smooth_animations=False)
    window.show()
    window._cover_cache_dir.mkdir(exist_ok=True, parents=True)
    source = QPixmap(450, 260)
    for name, color in (("banner", "#ed6029"), ("cover", "#009dd0")):
        source.fill(QColor(color))
        assert source.save(str(window._cover_cache_path(name)))
    window._on_detection({"title": "One", "banner_url": "banner", "cover_url": "cover"})
    app.processEvents()
    assert window._ambient.isVisible()
    first = window._ambient.pixmap().toImage()
    assert max(first.width(), first.height()) <= 768
    pixel = first.pixelColor(10, 10)
    assert pixel.red() > pixel.blue() and 0 < pixel.alpha() < 100
    window._on_detection({"title": "Two", "cover_url": "cover"})
    pixel = window._ambient.pixmap().toImage().pixelColor(10, 10)
    assert pixel.blue() > pixel.red()
    window.controller.set_incognito(True)
    app.processEvents()
    assert window._ambient.isHidden() and window._ambient.pixmap().isNull()
    window.controller.set_incognito(False)
    window._on_detection({"title": "Three"})
    assert not window._cover_url and window._ambient.isHidden()
    window._on_detection({"title": "One", "cover_url": "cover"})
    assert window._ambient.isVisible()
    window.show_placeholder()
    assert not window._cover_url and window._ambient.isHidden()


def test_settings_pinned_search_matches_and_shortcuts(make_window):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    app, window = make_window(navigation_layout="top", smooth_animations=False)
    window.resize(600, 700)
    window.show()
    window._topbar.nav.buttons[5].click()
    app.processEvents()
    page = window._settings_page
    page.verticalScrollBar().setValue(400)
    assert page.bar.y() == 0 and page.scroll.y() >= page.bar.height()
    assert page.bar.parentWidget() is page and not page.scroll.isAncestorOf(page.search)
    QTest.keyClick(window, Qt.Key_F, Qt.ControlModifier)
    assert page.search.hasFocus()
    page.category.setCurrentText("Interface")
    page.search.setText("top bar")
    QTest.qWait(50)
    assert page.matches[0][1] is window.experience.navigation
    assert page.marker.isVisible() and page.marker.parentWidget() is window.experience.navigation
    window.anilist_secret_edit.setText("NeverIndexThis")
    page.category.setCurrentIndex(0)
    page.search.setText("NeverIndexThis")
    assert page.empty.isVisible() and not page.matches
    page.search.setText("discord")
    assert len(page.matches) > 1
    QTest.keyClick(page.search, Qt.Key_Return)
    assert page.position == 1
    page.category.setCurrentText("Account")
    window._show_discord_settings()
    app.processEvents()
    assert window.discord_card.isVisible() and page.category.currentIndex() == 0
    assert not page.search.text() and not page.marker.isVisible()
    for open_settings, control in ((window._show_account_settings, window.anilist_combo),
                                   (window._show_update_settings, window.update_status_label),
                                   (window._show_discord_settings, window.discord_card)):
        page.search.setText("no matching controls")
        app.processEvents()
        open_settings()
        QTest.qWait(50)
        assert not control.visibleRegion().isEmpty()


def test_dashboard_inline_edits_save_cancel_and_switch_accounts(make_window):
    from src.core.dashboard import layout_for
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice",
                              navigation_layout="top", smooth_animations=False)
    window.show()
    app.processEvents()
    home = window._cinema_overview
    tools = home.tools
    assert tools.parentWidget() is home and not home.scroll.isAncestorOf(tools.edit)
    before = layout_for(window.cfg, "Alice")
    tools.edit.click()
    tools.change("hero", "Hide")
    assert home.hero.isHidden() and tools.add.findData("hero") > 0
    tools.add_section(tools.add.findData("hero"))
    assert not home.hero.isHidden()
    tools.change("watching", "Pin")
    assert home.body.indexOf(home.sections["watching"]) < home.body.indexOf(home.hero)
    assert "Pinned" in tools.tools["watching"].title.text()
    tools.cancel.click()
    assert home.dashboard_profile == before == layout_for(window.cfg, "Alice")
    tools.begin()
    tools.tools["hero"].down.click()
    tools.change("hero", "sizes", "small")
    assert home.hero.minimumHeight() == 240
    assert layout_for(window.cfg, "Alice") == before
    tools.save.click()
    saved = layout_for(window.cfg, "Alice")
    assert saved["order"][1] == "hero" and saved["sizes"]["hero"] == "small"
    tools.begin()
    tools.change("hero", "Hide")
    window.controller.switch_anilist_account("Bob")
    tools.finish(True)
    assert tools.draft is None and not home.hero.isHidden()
    assert layout_for(window.cfg, "Alice") == saved
    assert "hero" not in layout_for(window.cfg, "Bob")["hidden"]


def test_top_navigation_and_catalogue_reflow_without_rebuilding(make_window, monkeypatch):
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    app, window = make_window(smooth_animations=False, rpc_enabled=True, discord_application_id="123")
    window.show()
    panel = window._browse
    monkeypatch.setattr(panel.task, "submit", lambda *args: None)
    window._navigate(1)
    panel.search.setText("Example")
    window.experience.navigation.setCurrentIndex(1)
    app.processEvents()
    nav = window._topbar.nav
    assert ConfigManager(window.cfg.path).data.navigation_layout == "top"
    assert window._sidebar.isHidden() and window._page_heading.isHidden()
    assert nav.isVisible() and nav.active == 1 and window._browse is panel
    for width in (600, 720, 780, 950, 1000, 1120, 1220, 1300, 1360, 1450, 1510, 1640, 1770):
        window.resize(width, 740)
        app.processEvents()
        assert window.title_bar.minimumSizeHint().width() <= width
        widgets = [panel.search, panel.sort, *panel.fields, panel.filters_button]
        for i, widget in enumerate(widgets):
            assert panel.filter_bar.rect().contains(widget.geometry())
            assert all(not widget.geometry().intersects(other.geometry()) for other in widgets[:i])
    panel.controls["genre"].showPopup()
    app.processEvents()
    popup = panel.controls["genre"].view().window()
    assert popup.testAttribute(Qt.WA_TranslucentBackground) and not popup._backdrop.frost.isNull()
    panel.controls["genre"].hidePopup()
    panel.filters_button.click()
    assert panel.filter_box.isVisible()
    panel.discovery_buttons["seasonal"].click()
    assert panel.filter_box.isHidden() and panel.filters()["season"]
    window.cfg.set(smooth_animations=True)
    QTest.mouseMove(nav.buttons[2])
    QTest.mouseMove(nav.buttons[4])
    assert "hover" in nav.lines and nav.active == 1
    nav.buttons[2].click()
    assert nav.active == 2 and window._page_heading.isHidden()
    assert nav.animations["active"].state() == QAbstractAnimation.Running
    window.cfg.set(smooth_animations=False)
    window.discord_chip.click()
    app.processEvents()
    assert window.discord_card.isVisible() and window._page_heading.isHidden()
    window.discord_card.repair.click()
    assert window.controller.discord_connection()["pending"]
    window.experience.navigation.setCurrentIndex(0)
    assert not nav.isVisible() and window._page_heading.isVisible() and window._sidebar.isVisible()


def test_seasonal_browse_and_companion_fit_narrow_window(make_window, monkeypatch):
    app, window = make_window(ui_layout="cinema", smooth_animations=False)
    panel = window._browse
    submitted = []
    monkeypatch.setattr(panel.task, "submit", lambda token, work: submitted.append(token))
    panel.select_discovery("seasonal")
    assert panel.filters()["season"] == panel.season_select.currentText().upper()
    assert panel.filters()["year"] == int(panel.year_select.currentText())
    window.show(); window.resize(600, 850); window._navigate(1); app.processEvents()
    panel.receive(panel.generation, 1, {"entries": [{
        "anilist_id": 5, "title": "A seasonal favorite", "genres": ["Fantasy"],
        "studios": ["Kyoto Animation"], "trailer_url": "https://www.youtube.com/watch?v=test",
    }], "hasNextPage": False})
    panel.discovery_mode = "personal"; panel.spotlight.show_entry(panel.entries[0])
    app.processEvents()
    assert panel.minimumSizeHint().width() <= panel.width()
    assert panel.spotlight.minimumSizeHint().width() <= panel.spotlight.width()
    for button in panel.spotlight.buttons:
        if not button.isHidden():
            assert button.geometry().bottom() <= panel.spotlight.height()
    assert panel.header_scroll.height() <= panel.height()-200
    assert panel.header_scroll.geometry().bottom() < panel.grid.geometry().top()
    panel.open_collection(studio="Kyoto Animation")
    panel.timer.stop()
    assert panel.filters()["studio"] == "Kyoto Animation"


def test_activity_pause_filters_snapshot_and_keeps_selected_event(make_window):
    app, window = make_window(smooth_animations=False)
    panel = window._activity_panel
    window._activity.add("Playback", "Episode started", title="Example", episode=3)
    window._activity.add("Connection", "Discord connected")
    panel.refresh()
    panel.table.selectRow(1)
    before = panel.detail_body.text()
    window._activity.add("System", "New event")
    panel.refresh()
    assert panel.detail_body.text() == before
    panel.pause.click()
    window._activity.add("Playback", "Another episode")
    panel.search.setText("Another episode")
    assert not panel.filtered
    panel.pause.click()
    assert len(panel.filtered) == 1


def test_cached_avatar_arrives_during_startup(make_window, monkeypatch, tmp_path):
    from PySide6.QtGui import QColor, QImage
    from src.core.artwork import ArtworkService
    url = "https://avatar.example/alice.png"
    cache = ArtworkService(tmp_path, lambda: None).image_path(url)
    cache.parent.mkdir(parents=True, exist_ok=True)
    image = QImage(80, 80, QImage.Format_ARGB32)
    image.fill(QColor("#ca37ee")); image.save(str(cache), "PNG")
    monkeypatch.setattr(Controller, "fetch_account_avatar",
                        lambda self, name: self.bridge.account_avatar.emit(name, url))
    app, window = make_window(anilist_accounts=["Alice"], anilist_username="Alice")
    assert window._account_avatar_url == url
    assert not window._sidebar_account.icon().isNull()
    assert window.account_avatar.pixmap().toImage().pixelColor(17, 17).name() == "#ca37ee"


def test_browse_stale_responses_badge_and_confirmed_addition(make_window, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    app, window = make_window(anilist_accounts=["Alice"], anilist_username="Alice", smooth_animations=False)
    panel = window._browse
    assert window._page_names[:3] == ["Overview", "Browse", "History"]
    panel.started = True
    entry = {"anilist_id": 42, "title": "Example", "episodes": 12}
    panel.receive(panel.generation, 1, {"entries": [entry], "hasNextPage": True, "total": 2})
    assert panel.grid.count() == 1
    old = panel.generation
    panel.search.setText("Other"); panel.timer.stop()
    panel.receive(old, 2, {"entries": [{"anilist_id": 99, "title": "Stale"}]})
    assert panel.grid.count() == 1
    window.show(); window.tabbar.setCurrentIndex(window._browse_tab_index); app.processEvents()
    opened = []
    monkeypatch.setattr("src.ui.app.webbrowser.open", opened.append)
    QTest.mouseClick(panel.grid.viewport(), Qt.LeftButton,
                     pos=panel.grid.badge_rect(panel.grid.item(0)).center().toPoint())
    assert not opened
    menu = window._library_modern._status_menu
    assert not any(action.isChecked() for action in menu.actions())
    menu.close()
    window._on_library_changed({"account": "Alice", "media_id": 42, "entry": entry, "status": "PLANNING",
                                "result": {"status": "PLANNING", "progress": 0}})
    assert panel.grid.item(0).data(Qt.UserRole)["status"] == "PLANNING"
    assert window._library_modern.entries[0]["anilist_id"] == 42


def test_detail_navigation_stale_results_pagination_and_watch(make_window, monkeypatch):
    app, window = make_window(smooth_animations=False)
    opened = []
    monkeypatch.setattr("src.ui.app.webbrowser.open", opened.append)
    window.show(); app.processEvents()
    window._open_anime({"title": "First", "anilist_id": 1})
    page = window._details
    old = page.generation
    window._open_anime({"title": "Second", "anilist_id": 2, "episodes": 1200})
    assert not opened
    assert len(page.cards) == 12
    page.receive(old, {"title": "Wrong title"})
    assert page.entry["title"] == "Second"
    page.ranges.setCurrentIndex(99)
    assert page.cards[0][0] == 1189 and page.cards[-1][0] == 1200
    page.watch_episode(1200)
    assert opened == ["https://ani.pm/anime?q=Second"]
    page.go_back()
    assert page.entry["title"] == "First"
    page.go_back()
    assert window.stack.currentIndex() == window.tabbar.currentIndex()
    window._open_anime({"title": "Again"})
    window._navigate(window.tabbar.currentIndex())
    assert window.stack.currentWidget() is not page


def test_account_switch_discards_detail_history_and_stale_results(make_window):
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice", smooth_animations=False)
    window.show()
    window._open_anime({"title": "First", "anilist_id": 1, "episodes": 1})
    window._open_anime({"title": "Second", "anilist_id": 2, "episodes": 1})
    page = window._details
    generation = page.generation
    assert page.history and window._page_heading.isHidden()
    window.controller.switch_anilist_account("Bob")
    app.processEvents()
    page.receive(generation, {"title": "Old account"})
    assert not page.entry and not page.history
    assert window.stack.currentWidget() is window._cinema_overview
    assert window._page_heading.isVisible()


def test_one_cinema_stack_keeps_details_and_playback(make_window):
    app,window=make_window(ui_layout="cinema",smooth_animations=False)
    window.show();app.processEvents()
    assert window.stack.count() == window.tabbar.count() + 1
    assert window.stack.widget(window.tabbar.count()) is window._details
    assert window._extensions_tab_index == 7 and window.stack.widget(7) is window._extensions_host
    assert window._assistant_tab_index == 8 and window.stack.widget(8) is window._assistant_host
    assert window._nav_buttons[8].isVisible() and window._nav_buttons[8].accessibleName() == "AI Assistant"
    assert window._sidebar.isVisible()
    for retired in ("layout_combo", "_details_v2", "_history_classic", "_history_modern", "_cinema_nav",
                    "_library_tabs", "_stats_classic", "_custom_sites_section", "custom_sites_view"):
        assert not hasattr(window, retired)
    assert window.stack.currentWidget() is window._cinema_overview
    window._on_detection({"title":"Playing","episode":7,"url":"https://ani.pm/test"})
    window._open_anime({"title":"Example","anilist_id":42,"episodes":25})
    page=window._details
    page.search_episode.setText("25");page.jump_episode()
    assert page.cards[0][0]==25 and len(page.cards)==1
    page.search_episode.setText("999");page.jump_episode()
    assert len(page.cards)==1
    for mode in ("classic", "modern", "cinema"):
        window.cfg.set(ui_layout=mode); window._apply_stylesheet(); app.processEvents()
        assert window.cfg.data.ui_layout == "cinema"
        assert window.stack.currentWidget() is window._details
        assert window._details.entry["anilist_id"]==42
        assert window._current_payload["title"]=="Playing"
    window._details.go_back()
    assert window.stack.currentWidget() is window._cinema_overview
    window._navigate(window._stats_tab_index)
    assert window.stack.currentWidget() is window._cinema_stats
    window._cinema_stats.select(365)
    assert len(window._cinema_stats.chart.series)==53
    window.resize(760,800);app.processEvents()
    assert window._cinema_stats.widget().width()<=window._cinema_stats.viewport().width()
    window._navigate(window._history_tab_index)
    assert window.stack.currentWidget() is window._cinema_history
    window.show_placeholder()
    assert not window._cinema_overview.payload


@pytest.mark.parametrize("tab", [2, 4])
def test_restored_cinema_page_loads_before_first_show(make_window, monkeypatch, tab):
    from src.core.watchlog import WatchLog
    rows = [{"title": "Restored show", "episode": 2, "last_watched": 1}]
    monkeypatch.setattr(WatchLog, "history", lambda *args, **kwargs: rows)
    app, window = make_window(current_tab=tab, smooth_animations=False)
    window.show(); app.processEvents()
    assert window.stack.currentIndex() == tab and window._nav_buttons[tab].isChecked()
    if tab == 2:
        assert [card.entry for card in window._cinema_history.cards] == rows
    else:
        assert len(window._cinema_stats.chart.series) == 30
        assert not window._cinema_history.cards


def test_v3_history_filters_groups_and_removal(make_window):
    app,window=make_window(ui_layout="cinema",smooth_animations=False)
    window.controller.recent.add({"title":"First","episode":1,"url":"https://ani.pm/1"})
    window.controller.recent.add({"title":"Second","episode":2,"url":"https://ani.pm/2"})
    panel=window._cinema_history
    panel.refresh()
    assert len(panel.cards)==2
    panel.search.setText("First")
    assert len(panel.cards)==1
    panel.remove(panel.cards[0].entry)
    assert not panel.cards
    panel.search.clear()
    assert len(panel.cards)==1 and panel.cards[0].entry["title"]=="Second"


def test_v3_sidebar_all_time_and_responsive_episode_details(make_window,monkeypatch):
    import time
    app,window=make_window(ui_layout="cinema",smooth_animations=True)
    entry={"anilist_id":42,"title":"A long anime title for responsive layout",
           "episode":3,"episodes":12,"url":"https://ani.pm/watch/3",
           "airing_at":time.time()+90000,"next_episode":4,
           "trailer_url":"https://www.youtube.com/watch?v=abc123"}
    window.controller.recent.add(dict(entry,current_time=1380,duration=1400))
    window.show();app.processEvents()
    window._open_anime(entry);app.processEvents()
    page=window._details
    assert page.resume["episode"]==4 and not page.resume["url"]
    assert "Airs in" in page.airing.text()
    assert page.trailer.isVisible()
    opened=[]
    monkeypatch.setattr("src.ui.cinema_details.webbrowser.open",opened.append)
    page.trailer.click()
    assert opened==[entry["trailer_url"]]
    for width in (1500,1000,760,600):
        window.resize(width,850)
        for _ in range(3):app.processEvents()
        assert page.widget().width()<=page.viewport().width()
        assert window._sidebar.isVisible()
    window._navigate(window._stats_tab_index)
    window._cinema_stats.select(None)
    for _ in range(3):app.processEvents()
    panel=window._cinema_stats
    assert panel.periods[None].isChecked()
    assert "all time" in panel.episode_caption.text()
    assert "Measured playback:" in panel.note.text()
    assert panel.widget().width()<=panel.viewport().width()
    window._navigate(window._settings_tab_index)
    for _ in range(3):app.processEvents()
    assert window._settings_page.widget().width()<=window._settings_page.viewport().width()


def test_v3_header_hidden_sidebar_search_and_watched_art(make_window):
    app,window=make_window(ui_layout="cinema",smooth_animations=False)
    window.show();app.processEvents()
    assert window._page_heading.isVisible()
    window.sidebar_toggle.click();app.processEvents()
    assert window._sidebar.isHidden() and window.cfg.data.sidebar_hidden
    assert ConfigManager(window.cfg.path).data.sidebar_hidden
    window.sidebar_toggle.click()
    entry={"anilist_id":42,"title":"Example","episodes":12,"progress":4,"status":"CURRENT"}
    window._on_library_loaded({"username":"","sections":{"Watching":[entry]}})
    window._open_quick_search()
    dialog=window._quick_search
    dialog.search.setText("Example");dialog.timer.stop()
    assert dialog.results.count()==1
    dialog.receive(dialog.generation-1,{"entries":[{"anilist_id":99,"title":"Stale"}]})
    assert dialog.results.count()==1
    dialog.receive(dialog.generation,{"entries":[entry,{"anilist_id":99,"title":"Another example"}]})
    assert dialog.results.count()==2
    dialog.results.setCurrentRow(0);dialog.activate_current();app.processEvents()
    assert window.stack.currentWidget() is window._details
    assert window._details.cards[0][1].watched
    assert not window._details.cards[4][1].watched


def test_v3_defers_hidden_history_and_library_grid(make_window):
    app,window=make_window(ui_layout="cinema",smooth_animations=False)
    window.show();app.processEvents()
    rows=[{"title":f"Example {i}","anilist_id":i+1,"episodes":12,"progress":2,"status":"CURRENT"} for i in range(500)]
    window._on_recent([dict(e,episode=2) for e in rows])
    assert not window._cinema_history.cards
    window._on_library_loaded({"username":"","sections":{"Watching":rows}})
    assert len(window._library_modern.entries)==500
    assert window._library_modern.grid.count()==0
    window._navigate(window._library_tab_index);app.processEvents()
    assert window._library_modern.grid.count()==500


def test_interactive_queries_only_run_first_and_latest(make_window):
    import threading
    from PySide6.QtTest import QTest
    from src.ui.tasks import LatestTask
    app,window=make_window(smooth_animations=False)
    task=LatestTask(window);release=threading.Event();calls=[];results=[]
    task.completed.connect(lambda token,result:results.append(token))
    def first():
        release.wait(2);calls.append("first");return {}
    task.submit(0,first)
    task.submit(1,lambda:(calls.append("obsolete") or {}))
    task.submit(2,lambda:(calls.append("latest") or {}))
    release.set()
    for _ in range(100):
        if len(results)==2:break
        QTest.qWait(10)
    assert calls==["first","latest"] and results==[0,2]


def test_discovery_modes_restore_filters_and_invalidate_personal_results(make_window,monkeypatch):
    app,window=make_window(ui_layout="cinema",smooth_animations=False)
    panel=window._browse
    submitted=[]
    monkeypatch.setattr(panel.task,"submit",lambda token,work:submitted.append(token))
    panel.select_discovery("airing")
    assert panel.filters()["status"]=="RELEASING"
    assert not panel.studio.signalsBlocked()
    panel.select_discovery("upcoming")
    assert panel.filters()["status"]=="NOT_YET_RELEASED"
    panel.select_discovery("personal")
    generation=panel.generation
    window._on_library_loaded({"username":"","sections":{"Watching":[{"title":"Seed","anilist_id":1,"status":"CURRENT"}]}})
    assert panel.generation>generation
    panel.receive(generation,1,{"entries":[{"title":"Old account suggestion","anilist_id":99}]})
    assert panel.grid.count()==0
    panel.select_discovery("trending")
    assert panel.filters()["status"] is None
    assert panel.discovery_buttons["trending"].isChecked()


def test_episode_artwork_control_and_undo_follow_confirmed_progress(make_window,monkeypatch):
    app,window=make_window(ui_layout="cinema",smooth_animations=False)
    entry={"anilist_id":42,"title":"Example","episodes":12,"progress":3,"status":"CURRENT"}
    window.show();window._on_library_loaded({"username":"","sections":{"Watching":[entry]}})
    window._open_anime(entry);app.processEvents()
    page=window._details
    calls=[]
    monkeypatch.setattr(window.controller,"change_episode_progress",lambda *args:calls.append(args))
    page.cards[3][1].episode_toggle.click()
    assert calls[-1][1:]==(4,True)
    payload={"account":"","media_id":42,"entry":entry,"status":"EPISODE",
             "episode_edit":{"episode":4,"watched":True}}
    window._on_library_changed(dict(payload,loading=True))
    assert not page.cards[3][1].episode_toggle.isEnabled()
    undo={"previous":{"progress":3,"status":"CURRENT","exists":True},"expected":{"progress":4,"status":"CURRENT"},"local":None}
    window._on_library_changed(dict(payload,result={"progress":4,"status":"CURRENT"},undo=undo))
    assert page.cards[3][1].watched and page.undo_button.isVisible()
    page.undo_button.click()
    assert calls[-1][3]==undo
    window._on_library_changed(dict(payload,episode_edit=dict(payload["episode_edit"],restore=undo),
                                   result={"progress":3,"status":"CURRENT"}))
    assert not page.cards[3][1].watched and page.undo_button.isHidden()


def test_browse_scroll_pagination_keeps_retry_only(make_window,monkeypatch):
    app,window=make_window(ui_layout="cinema",smooth_animations=False)
    window.show();window._navigate(window._browse_tab_index);app.processEvents()
    panel=window._browse;submitted=[]
    monkeypatch.setattr(panel.task,"submit",lambda token,work:submitted.append(token))
    panel.reload()
    panel.receive(panel.generation,1,{"entries":[{"anilist_id":i+1,"title":str(i)} for i in range(40)],"hasNextPage":True})
    app.processEvents()
    assert panel.retry.isHidden()
    panel.grid.verticalScrollBar().setValue(panel.grid.verticalScrollBar().maximum())
    assert submitted[-1][1]==2 and panel.loading
    panel.receive(panel.generation,2,{"error":"Offline"})
    assert panel.retry.isVisible()
    panel.retry.click()
    assert submitted[-1][1]==2 and panel.retry.isHidden()


def test_cinema_sidebar_geometry_and_margins_survive_navigation(make_window):
    app,window=make_window(smooth_animations=False)
    window.resize(1200,900);window.show();app.processEvents()
    before=(window._sidebar.geometry(),window._brand.geometry(),
            window._body_layout.contentsMargins(),window._nav_buttons[0].geometry())
    window._navigate(window._settings_tab_index);app.processEvents()
    after=(window._sidebar.geometry(),window._brand.geometry(),
           window._body_layout.contentsMargins(),window._nav_buttons[0].geometry())
    assert before==after
    assert window._brand.parentWidget() is window._sidebar


def test_reference_sidebar_alignment_bottom_actions_and_popup(make_window, tmp_path):
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtTest import QTest
    from src.ui.experience import apply_navigation
    app, window = make_window(ui_layout="cinema", anilist_accounts=["Stxrqzy", "Public"],
        anilist_username="Stxrqzy", anilist_sessions={"stxrqzy": "test-session"},
        smooth_animations=False, sidebar_order=[5,6,8,0,1,2,3,7,4], sidebar_hidden_pages=[5,6,8])
    window.show()
    for theme in ("dark", "light", "oled"):
        window.cfg.set(theme=theme); window._apply_stylesheet()
        for mode, width, height in (("expanded",1200,1000), ("compact",1200,1000),
                                     ("expanded",800,750), ("automatic",600,600)):
            window.cfg.set(sidebar_mode=mode)
            window.resize(width,height); window._update_header_for_width(); apply_navigation(window)
            app.processEvents()
            account = window._sidebar_account
            settings, log = window._nav_buttons[5], window._nav_buttons[6]
            assert settings.isVisible() and log.isVisible()
            assert settings.geometry().bottom() < log.y() < account.y()
            assert all(b.geometry().bottom() < settings.y() for i,b in enumerate(window._nav_buttons)
                       if i not in (5,6) and b.isVisible())
            assert window._sidebar.height()-account.geometry().bottom() <= 16
            assert account.geometry().bottom() < window._sidebar.height()
            for button in [*window._nav_buttons, account]:
                rect = button.icon_rect()
                assert button.rect().contains(rect.toRect())
                if account.compact:
                    assert abs(rect.center().x()-button.width()/2) < 1
                else:
                    assert button.text() and rect.right()+12 < button.width()-26
            assert account.compact == (mode == "compact" or width == 600)
            window._sidebar.grab().save(str(tmp_path/f"sidebar-{theme}-{mode}-{width}.png"))
        window._show_account_menu(); app.processEvents()
        menu = window._account_menu
        available = menu.screen().availableGeometry()
        assert available.contains(menu.geometry())
        assert next(row for row in menu.rows if row.account == "Stxrqzy").connected
        assert not next(row for row in menu.rows if row.account == "Public").connected
        menu.grab().save(str(tmp_path/f"accounts-{theme}.png"))
        QTest.keyClick(menu, Qt.Key_Escape); app.processEvents()
        assert window.controller.active_anilist_account == "Stxrqzy"
    window._show_account_menu(); app.processEvents()
    menu = window._account_menu
    public = next(row for row in menu.rows if row.account == "Public")
    public.setFocus(); QTest.keyClick(public, Qt.Key_Return); app.processEvents()
    assert window.controller.active_anilist_account == "Public"
    assert "Public" in window._sidebar_account.text()


def test_overview_logo_fallback_and_account_flyout(make_window, monkeypatch, tmp_path):
    from PySide6.QtGui import QPixmap, QColor
    app, window = make_window(overview_title_logo=True, anilist_accounts=["Alice", "Bob"],
                              anilist_username="Alice", anilist_access_token="alice-test",
                              anilist_sync_account="Alice", anilist_sessions={"bob": "bob-test"})
    window._current_payload = {"title": "Example", "title_logo": "https://test/logo.png"}
    pm = QPixmap(600, 150); pm.fill(QColor("white"))
    monkeypatch.setattr(window._images, "get", lambda *args: pm)
    window._refresh_overview_logo()
    assert not window.anime_logo.isHidden() and window.anime_title.isHidden()
    window._current_payload = {"title": "No logo"}
    window._refresh_overview_logo()
    assert window.anime_logo.isHidden() and not window.anime_title.isHidden()
    window._show_account_menu()
    menu = window._account_menu
    next(row for row in menu.rows if row.account == "Bob").click()
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QElapsedTimer
    deadline = QElapsedTimer(); deadline.start()
    while window.cfg.data.anilist_access_token != "bob-test" and deadline.elapsed() < 3000:
        QTest.qWait(20)
    assert window.cfg.data.anilist_access_token == "bob-test"
    assert window.controller.active_anilist_account == "Bob"
    window._on_anilist_disconnect()
    assert "bob" not in window.cfg.data.anilist_sessions
    window._switch_account_menu("Alice")
    assert window.cfg.data.anilist_access_token == "alice-test"


def test_oled_custom_font_theme_art_and_settings_cleanup(make_window, monkeypatch, tmp_path):
    import base64
    from src.fonts import _FIGTREE_B64
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QPixmap, QFont, QFontDatabase
    from src.ui.v3_widgets import illustrated_surface
    from src.ui.app import ACCENT_PRESETS
    app, window = make_window(theme="oled", smooth_animations=False)
    window.show(); app.processEvents()
    assert window._applied_theme == "oled"
    assert window.centralWidget().grab().toImage().pixelColor(0, 0).name() == "#000000"
    assert window._ambient.isHidden()
    assert not hasattr(window, "watch_any_btn")
    assert not hasattr(window, "launch_chrome_btn")
    assert not hasattr(window, "pwa_url_edit")
    images = [illustrated_surface(QSize(500, 112), 1, name, accent, "dark", QPixmap()).toImage()
              for name, accent in ACCENT_PRESETS]
    assert all(images[i] != images[j] for i in range(len(images)) for j in range(i))
    source = tmp_path / "custom.ttf"; source.write_bytes(base64.b64decode(_FIGTREE_B64))
    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getOpenFileName", lambda *a: (str(source), ""))
    window._import_font()
    saved = ConfigManager(window.cfg.path).data
    assert saved.font_family == "Figtree" and saved.font_path
    family = QFontDatabase.families()[0]
    window.font_combo.setCurrentFont(QFont(family))
    assert window.cfg.data.font_family == family
    assert f'font-family: "{family}"' in app.styleSheet()
    window._set_font_family("Missing font family")
    assert 'font-family: "Figtree"' in app.styleSheet()
    window._show_update_settings()
    assert window._updates_section.toggle.isChecked()


def test_library_filters_sorting_account_reset_and_calendar(make_window):
    from PySide6.QtCore import Qt
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice", smooth_animations=False)
    rows = [{"title": "Zeta", "anilist_id": 1, "episodes": 24, "mean_score": 90, "created_at": 10,
             "progress": 4, "genres": ["Action"], "season_year": 2024},
            {"title": "Romaji", "title_english": "Alpha", "aliases": ["Romaji"], "anilist_id": 2,
             "episodes": 12, "mean_score": 80, "created_at": 20, "genres": ["Drama"], "season_year": 2025}]
    window._on_library_loaded({"username": "Alice", "sections": {"Watching": rows, "Planning": [rows[0]]}})
    window.show(); window._navigate(window._library_tab_index); app.processEvents()
    panel = window._library_modern
    assert len(panel.entries) == 2
    assert panel.buttons["All"].text() == "All  2"
    assert panel.grid.item(0).data(Qt.UserRole)["title"] == "Alpha"
    panel.sort.setCurrentIndex(2)
    assert panel.grid.item(0).data(Qt.UserRole)["title"] == "Zeta"
    panel.search.setText("romaji")
    assert panel.grid.count() == 1
    panel.search.clear(); panel.genre.setCurrentText("Action")
    assert panel.grid.count() == 1
    panel.reset_filters()
    window.show(); window.resize(1500, 900)
    window.tabbar.setCurrentIndex(window._library_tab_index)
    for _ in range(3): app.processEvents()
    window.resize(600, 900)
    for _ in range(5): app.processEvents()
    assert window._library_page.widget().width() <= window._library_page.viewport().width()
    assert all(b.height() == 44 for b in panel.buttons.values())
    assert panel.grid.visualItemRect(panel.grid.item(1)).x() > 0
    assert panel.grid.visualItemRect(panel.grid.item(1)).right() < panel.grid.viewport().width()
    window._show_library_calendar(True)
    assert panel.isHidden() and window._calendar_page.isVisible()
    window._library_back.click()
    assert panel.isVisible() and panel.grid.count() == 2
    window.anilist_combo.setCurrentIndex(window.anilist_combo.findData("Bob"))
    assert not panel.entries
    window._on_library_loaded({"username": "Alice", "sections": {"Watching": rows}})
    assert not panel.entries
    window.cover_source_combo.setCurrentIndex(1)
    assert window._artwork.cover_source == "anilist"
    assert ConfigManager(window.cfg.path).data.cover_source == "anilist"


def test_settings_wheel_scrolls_page_without_changing_controls(make_window):
    from PySide6.QtCore import Qt, QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    app,window=make_window(smooth_animations=False)
    window.show();window.resize(800,700);window.tabbar.setCurrentIndex(window._settings_tab_index)
    app.processEvents()
    bar=window._settings_page.verticalScrollBar()
    assert bar.maximum()>300 and not bar.isVisible()
    for control in (window.browser_combo,window.interval_spin,window.interval_spin.lineEdit()):
        before=(window.browser_combo.currentIndex(),window.interval_spin.value())
        bar.setValue(100)
        control.setFocus()
        event=QWheelEvent(QPointF(5,5),QPointF(control.mapToGlobal(QPoint(5,5))),QPoint(),QPoint(0,-120),
                          Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
        app.sendEvent(control,event)
        assert (window.browser_combo.currentIndex(),window.interval_spin.value())==before
        assert bar.value()>100


def test_library_badge_menu_and_confirmed_status_updates(make_window):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    app,window=make_window(anilist_accounts=["Alice"],anilist_username="Alice",smooth_animations=False)
    entry={"title":"Example","anilist_id":42,"status":"PLANNING","progress":7,"episodes":12}
    window._on_library_loaded({"username":"Alice","sections":{"Planning":[entry]}})
    panel=window._library_modern;requested=[]
    panel.status_changed.disconnect()
    panel.status_changed.connect(lambda entry,status:requested.append(status))
    window.show();window.tabbar.setCurrentIndex(window._library_tab_index);app.processEvents()
    QTest.mouseClick(panel.grid.viewport(),Qt.LeftButton,pos=panel.grid.badge_rect(panel.grid.item(0)).center().toPoint())
    menu=panel._status_menu
    actions={a.data():a for a in menu.actions() if a.data()}
    assert set(actions)=={"CURRENT","REPEATING","PLANNING","COMPLETED","PAUSED","DROPPED","REMOVE"}
    assert actions["PLANNING"].isChecked()
    actions["REPEATING"].trigger();menu.close()
    assert requested==["REPEATING"]
    window._on_library_changed({"account":"Alice","media_id":42,"status":"REPEATING","error":"Offline"})
    assert panel.entries[0]["status"]=="PLANNING"
    window._on_library_changed({"account":"Alice","media_id":42,"status":"REPEATING",
                               "result":{"status":"REPEATING","progress":7}})
    assert panel.entries[0]["status"]=="REPEATING"
    assert panel.entries[0]["progress"]==7
    assert panel.buttons["Watching"].text()=="Watching  1"
    window._on_library_changed({"account":"Bob","media_id":42,"status":"REMOVE","result":{"removed":True}})
    assert len(panel.entries)==1
    window._on_library_changed({"account":"Alice","media_id":42,"status":"REMOVE","result":{"removed":True}})
    assert not panel.entries


def test_artwork_notifications_and_cached_navigation_do_not_rebuild_lists(make_window,monkeypatch):
    app,window=make_window(smooth_animations=False)
    window._on_recent([{"title":"Example","episode":1}])
    window._on_library_loaded({"username":"","sections":{"Watching":[{"title":"Example","anilist_id":1}]}})
    window.show();app.processEvents()
    monkeypatch.setattr(window._cinema_history,"refresh",lambda:pytest.fail("history rebuilt"))
    monkeypatch.setattr(window,"_refresh_stats",lambda:pytest.fail("stats rebuilt for artwork"))
    monkeypatch.setattr(window,"_on_refresh_library",lambda:pytest.fail("cached library refetched"))
    window._refresh_artwork_views()
    for index in (1,window._library_tab_index,window._settings_tab_index,1,window._library_tab_index):
        window.tabbar.setCurrentIndex(index)
        app.processEvents()


def test_history_cards_page_explicitly_and_search_all_entries(make_window, monkeypatch):
    app, window = make_window(smooth_animations=False)
    entries = [{"title": f"Anime {i}", "episode": i, "last_watched": i} for i in range(1, 1301)]
    monkeypatch.setattr(window.controller.watchlog, "history", lambda *args, **kwargs: entries)
    panel = window._cinema_history
    window.show(); window._navigate(window._history_tab_index); app.processEvents()
    assert len(panel.cards) == 48 and panel.more.isVisible()
    assert panel.cards[0].entry["episode"] == 1300
    panel.more.click()
    assert len(panel.cards) == 96 and len({card.entry["episode"] for card in panel.cards}) == 96
    panel.search.setText("Anime 357")
    assert [c.entry["episode"] for c in panel.cards] == [357] and panel.more.isHidden()
    panel.search.clear()
    panel.order.setCurrentIndex(1)
    assert len(panel.cards) == 48 and panel.cards[0].entry["episode"] == 1
    window._navigate(window._settings_tab_index)
    window._on_recent(entries)
    app.processEvents()
    assert len(panel.cards) == 48


def test_image_cache_decodes_once_and_retains_high_resolution(make_window,tmp_path):
    from PySide6.QtGui import QImage,QColor
    app,window=make_window()
    image=QImage(1920,1080,QImage.Format_RGB32);image.fill(QColor("#6d389f"))
    path=tmp_path/"episode.png";image.save(str(path))
    cache=window._images
    assert cache.get(path,1536,864).isNull()
    assert cache.get(path,1536,864).isNull()
    assert len(cache.pending)==1
    loop=QEventLoop();cache.ready.connect(loop.quit);QTimer.singleShot(3000,loop.quit);loop.exec()
    pixmap=cache.get(path,1536,864)
    assert pixmap.width()==1536 and pixmap.height()==864
    assert not cache.pending and cache.bytes<=cache.budget
    assert cache.get(path,1536,864).cacheKey()==pixmap.cacheKey()


def test_startup_update_is_immediate_and_surfaces_available_release(make_window, monkeypatch):
    requests = []
    def release(feed):
        requests.append(feed)
        return {"version": "99.0.0", "url": "https://example.com/setup.exe"}
    monkeypatch.setattr("src.updates.check_release", release)
    app, window = make_window(auto_check_updates=True)
    loop = QEventLoop()
    window.bridge.update_status.connect(lambda result: loop.quit())
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)
    deadline.start(3000)
    loop.exec()
    deadline.stop()
    assert len(requests) == 1
    assert window._update_state["stage"] == "available"
    assert not window._update_banner.isHidden()
    assert "99.0.0" in window._update_banner_label.text()
    assert not window._startup_update_timer.isActive()
    window._show_update_settings()
    assert window.stack.currentWidget() is window._settings_page
    # Rebuilding appearance does not schedule a second startup request.
    window._rebuild_ui()
    app.processEvents()
    assert len(requests) == 1
    assert not window._update_banner.isHidden()


def test_feed_history_updates_cinema_and_preserves_episode_selection(make_window):
    from test_history import snapshot
    app, window = make_window(smooth_animations=False)
    ctrl = window.controller
    ctrl.switch_anilist_account("Alice")
    ctrl.watchlog.set_activity(snapshot())
    ctrl.recent.add({"title": "naruto", "episode": 2, "url": "https://watch/2"})
    window.show(); window._navigate(window._history_tab_index); app.processEvents()
    window._on_activity_stats({"account": "Alice", "loading": False})
    panel = window._cinema_history
    assert len(panel.cards) == 3
    assert {c.entry["title"] for c in panel.cards} == {"NARUTO"}
    selected = next(c for c in panel.cards if c.entry["episode"] == 3)
    selected.setFocus()
    window._on_activity_stats({"account": "Alice", "loading": False})
    assert selected in panel.cards and selected.hasFocus()
    ctrl.switch_anilist_account("Bob")
    window._populate_anilist_accounts()
    assert not panel.cards
    window._on_activity_stats({"account": "Alice", "loading": False})
    assert not panel.cards


def test_sidebar_avatar_switch_rejects_stale_metadata_and_image(make_window, monkeypatch, tmp_path):
    from PySide6.QtCore import QSize, QUrl
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtNetwork import QNetworkReply, QNetworkRequest
    app, window = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice")
    monkeypatch.setattr(window._nam, "get", lambda request: None)
    alice_url, bob_url = "https://avatar/alice", "https://avatar/bob"
    window._on_account_avatar("Alice", alice_url)
    assert alice_url in window._avatar_pending_reply
    window.anilist_combo.setCurrentIndex(window.anilist_combo.findData("Bob"))
    assert "Bob" in window._sidebar_account.text()
    assert window._account_avatar_url == ""
    window._on_account_avatar("Alice", alice_url)
    assert window._account_avatar_url == ""
    pixmap = QPixmap(50, 50)
    pixmap.fill(QColor("#12cd45"))
    window._cover_cache_dir.mkdir(parents=True, exist_ok=True)
    pixmap.save(str(window._cover_cache_path(bob_url)), "PNG")
    window._on_account_avatar("Bob", bob_url)
    bob = window._sidebar_account.icon().pixmap(QSize(34, 34)).toImage()
    assert bob.pixelColor(17, 17) == QColor("#12cd45")
    assert bob.pixelColor(0, 0).alpha() == 0
    pixmap.fill(QColor("red"))
    path = tmp_path / "alice.png"
    pixmap.save(str(path))
    class Reply:
        def request(self): return QNetworkRequest(QUrl(alice_url))
        def error(self): return QNetworkReply.NoError
        def readAll(self): return path.read_bytes()
        def deleteLater(self): pass
    window._on_cover_reply(Reply())
    assert window._sidebar_account.icon().pixmap(QSize(34, 34)).toImage() == bob
    assert window.account_avatar.pixmap().toImage() == bob
    window.anilist_combo.setCurrentIndex(0)
    assert "Default profile" in window._sidebar_account.text()
    assert window._sidebar_account.icon().pixmap(QSize(34, 34)).toImage() != bob


def test_continue_cards_use_local_progress_and_keep_activation_current(make_window, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    app, window = make_window(smooth_animations=False, streaming_site="Custom", streaming_search_url="https://watch/search?q={query}")
    ctrl = window.controller
    ctrl.watchlog.add("Example", 2, "Browser", "https://watch/2", "", 300, media_id=42)
    ctrl.recent.add({"title": "Example", "anilist_id": 42, "episode": 2,
                     "episode_title": "The beginning", "url": "https://watch/2", "current_time": 300, "duration": 1200})
    window.show(); app.processEvents()
    window._refresh_continue()
    panel = window._cinema_overview
    assert len(panel.cards) == 1
    card = panel.cards[0]
    assert card.entry["current_time"] == 300
    assert card.entry["episode_title"] == "The beginning"
    window.show(); app.processEvents()
    assert not card.grab().isNull()
    opened = []
    monkeypatch.setattr("src.ui.app.webbrowser.open", opened.append)
    card.setFocus(); QTest.keyClick(card, Qt.Key_Space)
    assert not opened
    assert window.stack.currentWidget() is window._details
    window._details.watch.click()
    assert opened == ["https://watch/2"]
    window._details.go_back()
    ctrl.recent.add({"title": "Example", "anilist_id": 42, "episode": 3, "url": "https://watch/3"})
    window._refresh_continue()
    card = panel.cards[0]
    assert card.entry["episode"] == 3
    QTest.keyClick(card, Qt.Key_Space)
    window._details.watch.click()
    assert opened[-1] == "https://watch/3"
    # Progress from episode 2 must not carry over to episode 3.
    assert not card.entry.get("duration")
    window._navigate(window._history_tab_index)
    assert window.stack.currentIndex() == window._history_tab_index


def test_history_renders_episode_names_and_numeric_runs(make_window, monkeypatch):
    app, window = make_window()
    rows = [{"title": "Example", "episode": 10, "last_watched": 30, "episode_title": "Ten"},
            {"title": "Example", "episode": 2, "last_watched": 20, "episode_title": "Two"}]
    monkeypatch.setattr(window.controller.watchlog, "history", lambda *args, **kwargs: rows)
    panel = window._cinema_history
    panel.refresh()
    assert [c.entry["episode"] for c in panel.cards] == [10, 2]
    panel.search.setText("Two")
    assert [c.entry["episode"] for c in panel.cards] == [2]


def test_automatic_updates_respect_opt_out_busy_and_downloaded_state(make_window, monkeypatch):
    app, window = make_window()
    requests = []
    monkeypatch.setattr(window, "_check_for_updates", lambda: requests.append(True))
    app.processEvents()
    assert not requests
    window.auto_updates_check.setChecked(True)
    assert requests == [True]
    window._update_state = {"stage": "downloaded"}
    window._auto_check_updates()
    assert requests == [True]
    # The real network entry point also refuses concurrent requests.
    monkeypatch.setattr("src.updates.check_release", lambda feed: pytest.fail("duplicate request"))
    window._update_busy = True
    MainWindow._check_for_updates(window)


def test_transitions_cancel_cleanly_and_progress_finishes_on_disable(make_window):
    app, window = make_window()
    window.show()
    app.processEvents()
    window.tabbar.setCurrentIndex(window._history_tab_index)
    first = window._tab_overlay
    assert first is not None
    window.tabbar.setCurrentIndex(window._settings_tab_index)
    assert first.isHidden()
    assert window._tab_overlay is not first
    window._tab_anim.setCurrentTime(window._tab_anim.duration())
    assert window._tab_overlay is None
    assert window.stack.currentWidget().graphicsEffect() is None
    section = next(s for s in window._settings_sections if s.isAncestorOf(window.progress))
    section.expand()
    window._tab_anim_stop()
    app.processEvents()
    payload = {"title": "Example", "url": "https://example.com/episode-1", "duration": 1000, "current_time": 100}
    window._on_detection(payload)
    window._on_detection(dict(payload, current_time=130))
    assert window._progress_animation.state() == QAbstractAnimation.Running
    window.animations_check.setChecked(False)
    assert window.progress.value() == 130
    assert window._progress_animation.state() == QAbstractAnimation.Stopped
    window.tabbar.setCurrentIndex(window._history_tab_index)
    assert window._tab_overlay is None
    window.animations_check.setChecked(True)
    window.tabbar.setCurrentIndex(0)
    assert window._tab_overlay is not None
    window._apply_stylesheet()
    assert window._tab_overlay is None
    window._on_detection(dict(payload, current_time=150))
    window.show_placeholder()
    assert window.progress.value() == 0
    assert window._progress_animation.state() == QAbstractAnimation.Stopped


def test_glass_applies_on_first_open_and_persists_across_navigation(make_window):
    app, window = make_window()
    assert "QFrame#sidebar" in app.styleSheet()
    assert "border-top-color" in app.styleSheet()
    assert window.centralWidget().glass
    window.glass_check.setChecked(False)
    assert not window.centralWidget().glass
    assert "border-top-color" not in app.styleSheet()
    window._navigate(window._settings_tab_index)
    window.glass_check.setChecked(True)
    assert window.centralWidget().glass
    assert "border-top-color" in app.styleSheet()
    saved = ConfigManager(window.cfg.path).data
    assert saved.glass_effects and saved.ui_layout == "cinema"


def test_anime_selection_has_no_focus_box_and_keeps_keyboard_activation(make_window, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QStyle, QStyleOptionViewItem
    window_args = dict(smooth_animations=False, streaming_site="Custom", streaming_search_url="https://example.com/search?q={query}")
    app, window = make_window(**window_args)
    window.show()
    window._navigate(window._library_tab_index)
    window._show_library_calendar(True)
    window._on_calendar_loaded({"username": "", "entries": [
        {"title": "First", "url": "https://example.com/1"},
        {"title": "Second", "url": "https://example.com/2"}]})
    app.processEvents()
    view = window._calendar_list
    view.setCurrentRow(1)  # row 0 is the non-interactive day heading
    view.setFocus()
    option = QStyleOptionViewItem()
    option.state |= QStyle.State_HasFocus | QStyle.State_Selected
    view.itemDelegate().initStyleOption(option, view.model().index(0, 0))
    assert not option.state & QStyle.State_HasFocus
    assert option.state & QStyle.State_Selected
    opened = []
    monkeypatch.setattr("src.ui.app.webbrowser.open", opened.append)
    QTest.keyClick(view, Qt.Key_Down)
    QTest.keyClick(view, Qt.Key_Return)
    assert not opened
    assert window._details.entry["title"] == "Second"
    window._details.watch.click()
    assert opened == ["https://example.com/2"]
    assert not view.grab().isNull()  # Exercise the custom delegate's paint path.


def test_stats_refresh_and_sync_are_bound_to_visible_account(make_window, monkeypatch):
    app, window = make_window(anilist_username="Alice", smooth_animations=False)
    calls = []
    monkeypatch.setattr(window.controller, "sync_anilist", lambda: calls.append("sync"))
    monkeypatch.setattr(window.controller, "refresh_activity_stats", lambda force=False: calls.append(force))
    window.show(); window._navigate(window._stats_tab_index)
    window._cinema_stats.sync.click()
    assert calls == [False, "sync", True]
    window._on_activity_stats({"account": "Alice", "loading": True})
    assert not window._cinema_stats.sync.isEnabled() and not window._history_refresh.isEnabled()
    window._on_activity_stats({"account": "Bob", "loading": False})
    assert not window._cinema_stats.sync.isEnabled()
    window._on_activity_stats({"account": "Alice", "loading": False})
    assert window._cinema_stats.sync.isEnabled() and window._history_refresh.isEnabled()
    window._navigate(window._settings_tab_index)
    window._poll_activity()
    assert calls == [False, "sync", True]


def test_stats_responsive_margins_and_readable_chart(make_window):
    app, window = make_window(smooth_animations=False)
    window.show()
    window.tabbar.setCurrentIndex(window._stats_tab_index)
    window.resize(600, 700)
    app.processEvents()
    assert window._sidebar.x() > 0
    panel = window._cinema_stats
    assert panel.metrics.getItemPosition(2)[:2] == (1, 0)
    assert panel.widget().width() <= panel.viewport().width()
    assert len(panel.chart.series) == 30
    assert not panel.chart.grab().isNull()


def test_v3_completion_uses_only_recorded_timing(make_window, monkeypatch):
    import time
    _, window = make_window()
    rows = [{"title": "Finished", "episode": 1, "duration": 100, "current_time": 95, "last_watched": time.time()},
            {"title": "Legacy", "episode": 2, "last_watched": time.time()},
            {"title": "Old", "episode": 3, "duration": 100, "current_time": 20, "last_watched": time.time()-86400*100}]
    monkeypatch.setattr(window.controller.watchlog, "history", lambda *args, **kwargs: rows)
    panel = window._cinema_stats
    panel.select(30)
    assert panel.values["finished"].text() == "1" and panel.values["completion"].text() == "95%"
    panel.select(None)
    assert panel.values["completion"].text() == "57%"


def test_v3_activity_persists_filters_exports_and_clears(make_window,tmp_path):
    from src.core.activity import ActivityJournal
    _,window=make_window()
    window._on_log("Connected to Discord")
    window._on_detection({"title":"Example", "episode":4, "paused":True, "url":"https://example.com"})
    panel=window._activity_panel
    panel.kind.setCurrentText("Playback")
    assert len(panel.filtered)==1
    assert panel.filtered[0]["message"]=="Paused"
    path=tmp_path/"activity.csv"
    panel.export_to(path)
    assert "Example" in path.read_text(encoding="utf-8-sig")
    reloaded=ActivityJournal(window._activity.path)
    assert len(reloaded.entries)==2
    window._on_clear_log()
    assert not ActivityJournal(window._activity.path).entries
    assert not panel.filtered


def test_v3_analytics_range_does_not_distribute_imports_into_local_days(make_window,monkeypatch):
    from datetime import date
    _,window=make_window()
    log=window.controller.watchlog
    log.add("Example", 1, "site", "", "", 3600)
    log.import_titles([{"title":"Example", "seconds":360000}])
    panel = window._cinema_stats
    panel.select(None)
    assert panel.values["time"].text() == "100h"
    panel.select(30)
    assert panel.values["time"].text() == "1h"
    assert sum(value for _, value, _ in panel.chart.series) == 1
