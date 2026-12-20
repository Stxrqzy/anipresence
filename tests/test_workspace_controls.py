"""Integrated release checks for theme drafts, shortcuts and playback commands."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from src.config import ConfigManager
from src.ui.theme_art import effects, theme_definition
from src.ui.theme_editor import ThemeEditor
from src.ui.theme_portable import portable_theme, save_theme, style_options
from test_ui_effects import make_window


def test_pages_and_dialogs_use_browse_control_metrics(make_window):
    from src.ui.notifications import NotificationDialog
    app, window = make_window(navigation_layout="top", smooth_animations=False)
    window.resize(1680, 850)
    window.show()
    browse, library = window._browse, window._library_modern
    home = window._cinema_overview
    history = window._cinema_history
    details = window._details
    dialog = NotificationDialog(window)
    window._navigate(1)
    app.processEvents()
    for theme in ("dark", "light"):
        window.cfg.set(theme=theme)
        window._apply_stylesheet()
        popup_styles = []

        def check_popup(combo):
            combo.showPopup()
            app.processEvents()
            view = combo.view()
            assert view.isVisible() and view.styleSheet()
            popup_styles.append((view.styleSheet(), view.sizeHintForRow(0), view.font().pixelSize(), view.font().weight()))
            assert view.font().pixelSize() == combo.font().pixelSize()
            assert view.window()._backdrop.light == (theme == "light")
            QTest.keyClick(view, Qt.Key_Escape)
            app.processEvents()
            assert not view.isVisible()

        for page, combo in ((1, browse.sort), (2, history.order), (3, library.sort)):
            window._navigate(page)
            app.processEvents()
            check_popup(combo)
        window._navigate(0)
        window._open_anime({"title": "Example", "episodes": 101})
        app.processEvents()
        check_popup(details.ranges)
        check_popup(details.sort)
        dialog.show()
        app.processEvents()
        check_popup(dialog.category)
        assert len(set(popup_styles)) == 1
        for group in ((browse.sort, library.sort, history.order, details.ranges, details.sort, dialog.category),
                      (browse.search, library.search, history.search, details.search_episode, window._topbar.search),
                      (browse.filters_button, library.filters_button, home.button, details.watch, dialog.settings_button)):
            reference = group[0]
            assert reference.height() == 40
            for control in group[1:]:
                assert control.height() == reference.height(), control.accessibleName()
                assert control.font().pixelSize() == reference.font().pixelSize()
                assert control.font().weight() == reference.font().weight()
        dialog.hide()
        window._navigate(1)
        app.processEvents()
    dialog.deleteLater()


def test_wallpaper_and_effects_roundtrip_and_privacy(make_window, tmp_path):
    app, window = make_window(smooth_animations=False)
    window.show()
    path = tmp_path / "wallpaper.png"
    image = QImage(320, 180, QImage.Format_RGB32)
    image.fill(QColor("#c02158"))
    assert image.save(str(path))
    editor = ThemeEditor(window)
    editor.paths["wallpaper"] = str(path)
    selected = {"opacity": 50, "blur": 0, "radius": 8}
    for key, value in selected.items():
        editor.sliders[key][0].setValue(value)
    editor.save()
    path.unlink()
    app.processEvents()
    config = ConfigManager(window.cfg.path).data
    assert effects(config) == selected
    assert window._ambient.isVisible() and not window._ambient.pixmap().isNull()
    assert "border-radius:8px;" in app.styleSheet()
    portable = portable_theme(theme_definition(config))
    restored = save_theme(portable, tmp_path / "imported")
    assert restored["effects"] == selected
    assert QImage(restored["wallpaper"]).pixelColor(3, 2) == QColor("#c02158")
    window.controller.set_incognito(True)
    app.processEvents()
    assert window._ambient.isHidden()
    window.controller.set_incognito(False)
    window.cfg.set(theme="oled")
    window._apply_stylesheet()
    assert window._ambient.isHidden()
    editor.deleteLater()


@pytest.mark.parametrize("bad", [{"radius": -1}, {"radius": 20}, {"blur": True}, {"opacity": 101}, {"qss": "x"}])
def test_invalid_effects_are_rejected(bad):
    with pytest.raises(ValueError):
        style_options({"effects": bad})


def test_remap_focus_and_reset_without_stealing_typing(make_window):
    app, window = make_window(navigation_layout="top", smooth_animations=False)
    window.show()
    app.processEvents()
    record = window._shortcut_buttons["search"]
    record.click()
    QTest.keyClick(record, Qt.Key_M, Qt.ControlModifier)
    assert window.shortcut_error.text() and window._shortcuts["search"].key().toString() == "Ctrl+K"
    assert record.text() == "Ctrl+K"
    record.click()
    QTest.keyClick(record, Qt.Key_Escape)
    assert record.text() == "Ctrl+K" and not record.property("recording")
    record.click()
    QTest.keyClick(record, Qt.Key_K, Qt.ControlModifier | Qt.ShiftModifier)
    assert ConfigManager(window.cfg.path).data.shortcuts["search"] == "Ctrl+Shift+K"
    field = window._topbar.search
    QTest.keyClick(window, Qt.Key_K, Qt.ControlModifier | Qt.ShiftModifier)
    assert field.hasFocus() and field.panel.isVisible()
    assert "Ctrl+Shift+K" in field.toolTip()
    QTest.keyClick(field, Qt.Key_Escape)
    window._on_reset_hotkeys()
    assert window.cfg.data.shortcuts == {}
    QTest.keyClick(window, Qt.Key_K, Qt.ControlModifier)
    assert field.hasFocus() and field.panel.isVisible()


def test_mini_seeks_bound_to_current_episode_without_writing_progress(make_window, monkeypatch):
    app, window = make_window(smooth_animations=False)
    ctrl = window.controller
    current = {"generation": ctrl._account_generation, "duration": 120, "paused": False,
               "body": {"media": "anilist:ANIME:11", "unit": "4", "title": "Example",
                        "url": "https://example.org/4", "timestamp": 114}}
    commands = []
    monkeypatch.setattr(ctrl, "playback_snapshot", lambda: current)
    monkeypatch.setattr(ctrl, "request_player_action", lambda *args: commands.append(args))
    before = ctrl.watchlog.revision
    window._open_mini_companion()
    mini = window._mini_companion
    mini.forward.click()
    assert commands[-1][0] == "seekTo" and 119 <= commands[-1][2]["timestamp"] < 120
    mini.back.click()
    assert commands[-1][2]["timestamp"] == 104
    mini.player.click()
    assert commands[-1][0] == "togglePause"
    current = dict(current, body=dict(current["body"], unit="5"))
    mini.back.click()
    assert len(commands) == 3 and ctrl.watchlog.revision == before
    ctrl.set_incognito(True)
    app.processEvents()
    assert mini.title.text() == "Incognito" and not mini.scrubber.isEnabled()
    mini.hide()
