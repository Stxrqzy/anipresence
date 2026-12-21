"""Dashboard titles, the More popup and shared poster geometry."""
from pathlib import Path

import pytest
from PySide6.QtCore import QAbstractAnimation, QElapsedTimer, QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from test_ui_effects import make_window
from src.config import ConfigManager
from src.ui.banner_settings import BannerSettings, preferences


def test_tmdb_artwork_worker_updates_playing_banner(make_window, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from src.anime.tmdb import TMDBClient

    logo = QImage(640, 200, QImage.Format_ARGB32)
    logo.fill(QColor("#8980ed"))
    path = tmp_path / "tmdb.png"
    assert logo.save(str(path))
    url = "https://image.tmdb.org/t/p/original/feature.png"
    responses = {
        "/search/tv": {"results": [{"name": "Feature", "id": 75, "genre_ids": [16]}]},
        "/tv/75/images": {"logos": [{"file_path": "/feature.png", "iso_639_1": "en"}]},
    }
    monkeypatch.setattr(TMDBClient, "get", lambda _, key, **kwargs: responses.get(key, {}))

    def download(session, link, **kwargs):
        assert link == url
        return SimpleNamespace(content=path.read_bytes(), raise_for_status=lambda: None)

    monkeypatch.setattr("requests.Session.get", download)
    app, w = make_window(smooth_animations=False, tmdb_credential="test", cover_source="anilist")
    w.show()
    w._on_detection({"title": "Feature", "anilist_id": 11})
    hero = w._cinema_overview.hero
    assert hero.title.isVisible()
    clock = QElapsedTimer()
    clock.start()
    while not hero.logo.isVisible() and clock.elapsed() < 5000:
        QTest.qWait(25)
    assert hero.logo.isVisible()
    assert hero.logo.url == url and hero.title.isHidden()
    assert hero.logo.pixmap().toImage().pixelColor(0, 0).name() == "#8980ed"


def test_banner_prefers_loaded_logo_and_keeps_title_accessible(make_window):
    app, w = make_window(smooth_animations=False, auto_accent=False)
    w.show()
    hero = w._cinema_overview.hero
    url = "https://example.org/logo.png"
    logo = QImage(440, 106, QImage.Format_ARGB32)
    logo.fill(QColor("white"))
    path = w._cover_cache_path(url)
    path.parent.mkdir(exist_ok=True, parents=True)
    assert logo.save(str(path))
    entry = {"title": "Featured", "anilist_id": 1, "title_logo": url, "episode": 3}
    w._on_detection(entry)
    assert hero.title.isVisible()
    w._images.pool.waitForDone()
    app.processEvents()
    w._repaint_artwork()
    assert hero.logo.isVisible() and hero.title.isHidden()
    assert hero.logo.accessibleName() == hero.logo.toolTip() == "Featured"
    hero.set_slides([("TRENDING", entry), ("UPCOMING", {"title": "No logo", "anilist_id": 2})], {})
    assert hero.logo.isVisible()
    hero.move_slide(1)
    assert hero.logo.isHidden() and hero.title.text() == "No logo" and not hero.logo.url
    w.overview_logo_check.setChecked(False)
    assert not ConfigManager(w.cfg.path).data.banner_title_logo
    w._on_detection(entry)
    assert hero.logo.isHidden() and hero.title.isVisible()


def test_local_logo_survives_source_removal_and_is_scoped(make_window, monkeypatch, tmp_path):
    monkeypatch.setattr("src.config.APP_DIR", tmp_path)
    app, w = make_window(smooth_animations=False, privacy_mode=True,
                         anilist_accounts=["Alice", "Bob"], anilist_username="Alice")
    w.show()
    entry = {"title": "Example", "anilist_id": 8}
    w._on_detection(entry)
    source = tmp_path / "local.png"
    image = QImage(550, 135, QImage.Format_ARGB32)
    image.fill(QColor("#acbfff"))
    assert image.save(str(source))
    monkeypatch.setattr("src.ui.banner_settings.QFileDialog.getOpenFileName", lambda *a: (str(source), ""))
    picker = BannerSettings(w, entry)
    picker.show()
    picker.choose_logo.click()
    picker.save()
    source.unlink()
    assert Path(preferences(w)["logos"]["anime:8"]).is_file()
    w._cinema_overview.refresh()
    hero = w._cinema_overview.hero
    w._images.pool.waitForDone()
    app.processEvents()
    w._repaint_artwork()
    assert hero.logo.isVisible() and not hero.title.isVisible()
    w._on_detection(dict(entry, anilist_id=9))
    assert not hero.logo.local_path and hero.logo.isHidden()
    w._on_detection(entry)
    w.controller.set_incognito(True)
    app.processEvents()
    assert not hero.logo.local_path and not hero.logo.toolTip().startswith("Example")
    w.controller.set_incognito(False)
    w.controller.switch_anilist_account("Bob")
    app.processEvents()
    w._on_detection(entry)
    assert not preferences(w) and not hero.logo.local_path and hero.title.isVisible()
    w.controller.switch_anilist_account("Alice")
    app.processEvents()
    picker = BannerSettings(w, entry)
    assert picker.remove_logo.isEnabled()
    picker.remove_logo.click()
    picker.save()
    # FeaturedHero.edit_banner refreshes the active slide after accepting the dialog.
    w._cinema_overview.refresh()
    assert not preferences(w)["logos"] and hero.title.isVisible()


@pytest.mark.parametrize("layout", ["top", "sidebar"])
def test_more_menu_keyboard_shortcut_and_overflow(make_window, layout):
    app, w = make_window(smooth_animations=False, navigation_layout=layout, sidebar_hidden_pages=[1])
    w.resize(600, 720)
    w.show()
    w.activateWindow()
    assert QTest.qWaitForWindowActive(w)
    bar = w._topbar
    assert w._settings_tab_index not in bar.nav.buttons
    assert w._nav_buttons[w._settings_tab_index].isHidden() and bar.more.isVisible()
    bar.more.click()
    menu = bar.popup
    assert QTest.qWaitForWindowExposed(menu)
    assert menu.isVisible() and menu.motion is None
    labels = [button.text() for button in menu.rows]
    assert labels[0] == "Settings" and labels.count("Settings") == 1 and "Browse" in labels
    assert menu.rows[0].shortcut == "Ctrl+6"
    assert menu.screen().availableGeometry().contains(menu.geometry())
    QTest.keyClick(menu.rows[0], Qt.Key_Down)
    assert menu.rows[1].hasFocus()
    QTest.keyClick(menu.rows[1], Qt.Key_Up)
    QTest.keyClick(menu.rows[0], Qt.Key_Return)
    app.processEvents()
    assert w.stack.currentWidget() is w._settings_page
    w._navigate(0)
    QTest.qWait(50)
    assert app.activeWindow() is w
    assert not app.activePopupWidget()
    QTest.keyClick(w, Qt.Key_6, Qt.ControlModifier)
    assert w.stack.currentWidget() is w._settings_page


def test_more_animation_can_reverse_and_dispatch_once(make_window, monkeypatch):
    app, w = make_window(smooth_animations=True, animation_speed=50, navigation_layout="top")
    w.show()
    app.processEvents()
    calls = []
    monkeypatch.setattr(w, "_navigate", calls.append)
    bar = w._topbar
    bar.more.click()
    menu = bar.popup
    assert menu.motion.duration() == 340 and menu.motion.state() == QAbstractAnimation.Running
    menu.motion.setCurrentTime(120)
    menu.rows[0].click()
    menu.rows[-1].click()
    assert menu._closing and menu.motion.duration() == 260 and not calls
    menu.motion.setCurrentTime(menu.motion.duration())
    app.processEvents()
    assert calls == [w._settings_tab_index]
    bar.more.click()
    menu = bar.popup
    QTest.keyClick(menu, Qt.Key_Escape)
    assert menu._closing
    menu.motion.setCurrentTime(menu.motion.duration())
    app.processEvents()
    assert calls == [w._settings_tab_index]
    w.cfg.set(performance_profile="low")
    bar.more.click()
    assert bar.popup.motion is None
    bar.popup.close()


def test_more_outside_click_and_layout_switch(make_window):
    app, w = make_window(smooth_animations=True, navigation_layout="top")
    w.show()
    app.processEvents()
    bar = w._topbar
    bar.more.click()
    menu = bar.popup
    menu.motion.setCurrentTime(menu.motion.duration())
    QTest.mouseClick(menu, Qt.LeftButton, pos=QPoint(-5, -10))
    assert menu._closing
    menu.motion.setCurrentTime(menu.motion.duration())
    assert app.activePopupWidget() is None and w.stack.currentIndex() == 0
    w.cfg.set(smooth_animations=False)
    for title, expected in (("Switch to sidebar", "sidebar"), ("Switch to top bar", "top")):
        bar.more.click()
        next(row for row in bar.popup.rows if row.text() == title).click()
        app.processEvents()
        assert w.cfg.data.navigation_layout == expected and bar.more.isVisible()


def test_library_and_browse_center_whole_and_short_rows(make_window, monkeypatch):
    app, w = make_window(smooth_animations=False, navigation_layout="top")
    w.show()
    browse = w._browse
    monkeypatch.setattr(browse.task, "submit", lambda *a: None)
    for count in (32, 3):
        rows = [dict(title=f"Anime {i}", anilist_id=i, episodes=12) for i in range(1, count+1)]
        w._on_library_loaded({"username": "", "sections": {"Watching": rows}})
        for tab, grid in [(3, w._library_modern.grid), (1, browse.grid)]:
            w._navigate(tab)
            if tab == 1:
                browse.reload()
                browse.receive(browse.generation, 1, {"entries": rows})
            for width in (600, 920, 1200, 1287, 1680):
                w.resize(width, 810)
                app.processEvents()
                grid.doItemsLayout()
                start = grid.viewport().mapTo(grid, QPoint()).x()
                columns = min(count, max(1, min(8, grid.width()//210)))
                first = grid.visualItemRect(grid.item(0))
                last = grid.visualItemRect(grid.item(columns-1))
                assert first.top() == last.top()
                left = start + grid.poster_rect(first).left()
                right = grid.width() - start - grid.poster_rect(last).right()
                assert abs(left-right) <= 1
                assert grid.itemAt(last.center()) is grid.item(columns-1)
