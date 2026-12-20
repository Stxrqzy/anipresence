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
