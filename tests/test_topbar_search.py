"""In-place global search and navigation feedback in the title bar."""
import pytest
from PySide6.QtCore import QAbstractAnimation, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from test_ui_effects import make_window
from test_extension_studio import wait


def test_topbar_search_stays_anchored_and_editable(make_window, monkeypatch, tmp_path):
    app, window = make_window(navigation_layout="top", smooth_animations=False)
    window._library_modern.set_sections({"Watching": [
        {"title": "Moon A", "anilist_id": 1}, {"title": "Moon B", "anilist_id": 2}]})
    opened = []
    monkeypatch.setattr(window, "_open_anime", opened.append)
    window.show()
    app.processEvents()
    field = window._topbar.search
    panel = field.panel
    assert isinstance(field, QLineEdit) and not field.isReadOnly()
    assert not panel.isVisible()
    QTest.mouseClick(field, Qt.LeftButton)
    assert field.hasFocus() and panel.isVisible() and not panel.isWindow()
    QTest.keyClicks(field, "@anime moon")
    assert panel.results.count() == 2
    QTest.keyClick(field, Qt.Key_Down)
    wait(panel.workspace_task)
    assert panel.results.currentRow() == 1 and field.hasFocus()
    for width in (600, 720, 780, 920, 1000, 1120, 1220, 1280, 1300, 1360, 1510, 1640, 1770):
        window.resize(width, 430 if width == 600 else 800)
        app.processEvents()
        assert window.title_bar.minimumSizeHint().width() <= width
        assert field.isVisible() and field.width() >= 145 and field.hasFocus()
        assert panel.isVisible() and panel.parentWidget().rect().contains(panel.geometry())
        anchor = field.mapTo(panel.parentWidget(), QPoint(0, field.height()))
        assert 0 < panel.y() - anchor.y() < 12
        assert panel.x() <= anchor.x() < panel.x() + panel.width()
        if width in (600, 1280, 1770):
            window.grab().save(str(tmp_path / f"search-{width}.png"))
    QTest.keyClick(field, Qt.Key_Up)
    assert panel.results.currentRow() == 0
    QTest.keyClicks(field, " b")
    assert panel.results.count() == 1 and field.hasFocus()
    QTest.keyClick(field, Qt.Key_Return)
    assert [row["title"] for row in opened] == ["Moon B"]
    assert not field.text() and not panel.isVisible()


def test_topbar_dismissal_scope_privacy_and_account_switch(make_window, monkeypatch):
    app, window = make_window(navigation_layout="top", smooth_animations=False,
                              anilist_accounts=["Alice", "Bob"], anilist_username="Alice")
    window.show()
    app.processEvents()
    bar = window._topbar
    field = bar.search
    panel = field.panel
    requested = []
    monkeypatch.setattr(panel.task, "submit", lambda *args: requested.append(args))
    assert bar.focus_search()
    field.setText("@private secret")
    panel.request()
    assert not requested and not panel.timer.isActive()
    field.setText("example")
    assert panel.timer.isActive()
    generation = panel.generation
    session = panel.session
    QTest.keyClick(field, Qt.Key_Escape)
    assert not panel.isVisible() and not panel.timer.isActive() and not field.text()
    assert bar.focus_search()
    panel.receive(generation, {"entries": [{"anilist_id": 3, "title": "Late"}]})
    panel.workspace_loaded(session, {"entries": [{"title": "Private"}]})
    assert not panel.results.count()
    QTest.mouseClick(window.title_bar, Qt.LeftButton)
    assert not panel.isVisible()
    assert bar.focus_search()
    field.setText("Alice only")
    window.controller.switch_anilist_account("Bob")
    app.processEvents()
    assert not panel.isVisible() and not panel.timer.isActive() and not field.text()
    assert not panel.results.count() and not requested
    window.experience.navigation.setCurrentIndex(0)
    assert not bar.focus_search()


def test_opening_search_cancels_and_blocks_poster_previews(make_window):
    app, window = make_window(navigation_layout="top", smooth_animations=False)
    window.show()
    window._navigate(window._library_tab_index)
    library = window._library_modern
    library.set_sections({"Watching": [{"title": "Moon", "anilist_id": 1}]})
    app.processEvents()
    grid = library.grid
    index = grid.model().index(0, 0)
    assert index.isValid()
    grid._preview_item(index)
    assert grid.preview.delay.isActive()
    assert window._topbar.focus_search()
    assert not grid.preview.delay.isActive()
    grid._preview_item(index, keyboard=True)
    assert not grid.preview.isVisible() and window._topbar.search.panel.isVisible()
    window.controller.set_incognito(True)
    app.processEvents()
    assert not window._topbar.search.panel.isVisible()
    assert window._topbar.focus_search()
    window._topbar.search.setText("Moon")
    assert not window._topbar.search.panel.timer.isActive()


def test_topbar_scopes_and_mouse_activation(make_window, monkeypatch):
    app, window = make_window(navigation_layout="top", smooth_animations=False)
    window.show()
    app.processEvents()
    field = window._topbar.search
    panel = field.panel
    assert window._topbar.focus_search()
    wait(panel.workspace_task)
    QTest.mouseClick(panel.scope_buttons["settings"], Qt.LeftButton)
    assert field.text().startswith("@settings") and field.hasFocus()
    field.setText("> history")
    app.processEvents()
    assert panel.results.count() == 1
    navigated = []
    monkeypatch.setattr(window, "_navigate", navigated.append)
    rect = panel.results.visualItemRect(panel.results.item(0))
    QTest.mouseClick(panel.results.viewport(), Qt.LeftButton, pos=rect.center())
    assert navigated == [window._history_tab_index]
    assert not panel.isVisible()
    wait(panel.history_task)


def test_sidebar_search_discards_query_and_rechecks_queued_requests(make_window, monkeypatch):
    app, window = make_window(navigation_layout="sidebar", smooth_animations=False)
    window.show()
    app.processEvents()
    window._open_quick_search()
    dialog = window._quick_search
    pending = []
    monkeypatch.setattr(dialog.task, "submit", lambda _, work: pending.append(work))
    monkeypatch.setattr("src.ui.quick_search.catalogue", lambda *_: pytest.fail("stale request"))
    dialog.search.setText("private title")
    dialog.request()
    window.controller.set_incognito(True)
    app.processEvents()
    assert pending and pending[0]() == {}
    assert not dialog.isVisible() and not dialog.search.text()
    assert not dialog.results.count() and not dialog.index


def test_topbar_shortcut_hint_and_motion_preferences(make_window):
    app, window = make_window(navigation_layout="top", smooth_animations=True)
    window.resize(1900, 900)
    window.show()
    app.processEvents()
    bar = window._topbar
    assert "Ctrl+K" in bar.search.toolTip()
    window.cfg.set(shortcuts={"search": "Ctrl+Shift+K"})
    bar.reflow()
    assert "Ctrl+Shift+K" in bar.search.toolTip() and "Ctrl+Shift+K" in bar.search.placeholderText()
    button = bar.nav.buttons[3]
    QTest.mouseMove(bar.search)
    QTest.mouseMove(button)
    assert button.motion.state() == QAbstractAnimation.Running
    button.motion.setCurrentTime(80)
    assert button.lift > 0
    for smooth, profile in ((False, "balanced"), (True, "low")):
        window.cfg.set(smooth_animations=smooth, performance_profile=profile)
        bar.reflow()
        QTest.mouseMove(bar.search)
        QTest.mouseMove(button)
        assert button.motion.state() == QAbstractAnimation.Stopped and button.lift == 0
        assert all(a.state() == QAbstractAnimation.Stopped for a in bar.nav.animations.values())


def test_search_interruptible_motion_and_snapshot_invalidation(make_window):
    app, window = make_window(navigation_layout="top", smooth_animations=True)
    window._library_modern.set_sections({"Watching": [{"title": "One", "anilist_id": 1}]})
    window.show()
    app.processEvents()
    field = window._topbar.search
    panel = field.panel
    field.focus_search()
    assert panel.motion.state() == QAbstractAnimation.Running
    panel.motion.setCurrentTime(65)
    assert 0 < panel.reveal < 1 and panel.fade.isEnabled()
    field.setText("@anime one")
    assert panel.results.count() == 1
    first = panel.index
    QTest.keyClick(field, Qt.Key_Escape)
    assert panel.closing and not panel.timer.isActive() and not field.text()
    panel.motion.setCurrentTime(55)
    field.focus_search()
    panel.motion.setCurrentTime(panel.motion.duration())
    assert panel.isVisible() and field.hasFocus() and not panel.closing
    assert not panel.fade.isEnabled() and panel.index is first
    QTest.keyClick(field, Qt.Key_Escape)
    panel.motion.setCurrentTime(panel.motion.duration())
    assert not panel.isVisible() and not field.text()
    window._library_modern.set_sections({"Watching": [{"title": "Two", "anilist_id": 2}]})
    field.focus_search()
    assert panel.index is not first and panel.index[0][1]["title"] == "Two"
    window.controller.set_incognito(True)
    assert not panel.isVisible() and panel._snapshot is None
    window.cfg.set(performance_profile="low")
    field.focus_search()
    assert panel.motion.state() == QAbstractAnimation.Stopped and not panel.fade.isEnabled()
    panel.dismiss()
    assert not panel.isVisible()


def test_sidebar_search_motion_and_immediate_privacy_close(make_window):
    app, window = make_window(navigation_layout="sidebar", smooth_animations=True)
    window.show()
    app.processEvents()
    window._open_quick_search()
    palette = window._quick_search
    palette.motion.setCurrentTime(80)
    assert 0 < palette.windowOpacity() < 1
    palette.reject()
    assert palette.closing
    palette.motion.setCurrentTime(palette.motion.duration())
    assert not palette.isVisible()
    window._open_quick_search()
    window.controller.set_incognito(True)
    assert not palette.isVisible() and palette._snapshot is None


def test_single_header_refresh_in_both_layouts(make_window, monkeypatch):
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QPushButton
    app, window = make_window(navigation_layout="top", smooth_animations=True, anilist_username="Alice")
    calls = []
    ctrl = window.controller
    monkeypatch.setattr(ctrl, "refresh_library", lambda: calls.append("library"))
    monkeypatch.setattr(ctrl, "refresh_calendar", lambda: calls.append("calendar"))
    monkeypatch.setattr(ctrl, "refresh_activity_stats", lambda force=False: calls.append(force))
    window.show()
    app.processEvents()
    button = window._topbar.refresh
    for mode in ("top", "sidebar"):
        window.cfg.set(navigation_layout=mode)
        window._sync_sidebar()
        for width in (600, 920, 1500):
            window.resize(width, 740)
            app.processEvents()
            assert button.isVisible() and window.title_bar.minimumSizeHint().width() <= width
    assert all(b.text() != "Refresh AniList" for b in window.stack.findChildren(QPushButton))
    assert all(a.text() != "Refresh AniList" for a in window.stack.findChildren(QAction))
    window._navigate(window._history_tab_index)
    calls.clear()
    button.click()
    assert calls == ["library", "calendar", True]
    assert button.spin.state() == QAbstractAnimation.Running
    button.spin.setCurrentTime(250)
    assert 0 < button.angle < 360
    button.spin.setCurrentTime(button.spin.duration())
    assert button.spin.state() == QAbstractAnimation.Running
    window._navigate(window._library_tab_index)
    window._on_library_loaded({"username": "Bob", "sections": {}})
    assert not button.isEnabled()
    window._on_library_loaded({"username": "Alice", "sections": {}})
    assert not button.isEnabled()
    window._on_calendar_loaded({"username": "Alice"})
    window._on_activity_stats({"account": "Alice", "loading": False})
    assert button.isEnabled() and button.confirmed and button.angle == 0
    assert button.spin.state() == QAbstractAnimation.Stopped
    window._on_animations_changed(False)
    calls.clear()
    button.click()
    assert calls == ["library", "calendar"] and button.spin.state() == QAbstractAnimation.Stopped
    window._on_library_loaded({"username":"Alice", "message":"Offline"})
    window._on_calendar_loaded({"username":"Alice"})
    assert button.isEnabled() and not button.confirmed and button.toolTip() == "Offline"
