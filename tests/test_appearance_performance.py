"""Appearance settings, local animated artwork and background work."""
import base64
from datetime import time
import os
from pathlib import Path

import pytest
from test_ui_effects import make_window
from PySide6.QtCore import QPoint, QPointF, Qt, QTime, QTimer
from PySide6.QtGui import QColor, QImage, QPixmap, QWheelEvent
from PySide6.QtWidgets import QApplication, QColorDialog

from src.config import ConfigManager
from src.theme import resolve_theme
from src.ui.image_cache import prune_covers
from src.ui.theme_art import effects, theme_definition
from src.ui.theme_editor import ThemeEditor
from src.ui.theme_portable import portable_theme
from src.ui.wallpaper import import_wallpaper


# Two 4 x 3 frames, red then blue.
GIF = base64.b64decode(
    "R0lGODlhBAADAIEAAP8AAAAAAAAAAAAAACH/C05FVFNDQVBFMi4wAwEAAAAh+QQADwAAACwAAAAABAADAAAICAABCBxI"
    "UGBAACH5BAEPAAEALAAAAAAEAAMAgQAA/wAAAAAAAAAAAAgIAAEIHEhQYEAAOw==")
WEBP = base64.b64decode(
    "UklGRoQAAABXRUJQVlA4WAoAAAACAAAAAwAAAgAAQU5JTQYAAAAAAAAAAABBTk1GKAAAAAAAAAAAAAMAAAIAAJYAAAJW"
    "UDhMDwAAAC8DgAAABxD9j/4HIqL/AQBBTk1GKAAAAAAAAAAAAAMAAAIAAJYAAABWUDhMDwAAAC8DgAAABxDR//4HIqL/AQA=")


@pytest.mark.parametrize("start,end,hour,minute,expected", [
    (420, 1140, 6, 59, "dark"), (420, 1140, 7, 0, "light"),
    (420, 1140, 19, 0, "dark"), (1200, 360, 0, 1, "light"),
    (1200, 360, 6, 0, "dark"), (1200, 360, 21, 12, "light")])
def test_schedule(start, end, hour, minute, expected):
    assert resolve_theme("scheduled", start, end, now=time(hour, minute)) == expected


def test_display_settings(make_window, monkeypatch):
    custom = {"base": "Winter Frost", "name": "My saved theme", "effects": {"radius": 8}}
    app, window = make_window(artwork_theme="custom:mine", custom_themes={"custom:mine": custom})
    window.show()
    window._navigate(window._settings_tab_index)
    controls = window._display_settings
    window.theme_combo.setCurrentText("Scheduled")
    assert not controls.schedule.isHidden()
    controls.day.setTime(QTime(20, 15))
    controls.night.setTime(QTime(4, 25))
    controls.update_schedule()
    controls.night.setTime(controls.day.time())
    controls.update_schedule()
    assert not controls.notice.isHidden()
    controls.radius.setValue(3)
    controls.opacity.setValue(65)
    controls.scale.setCurrentText("115%")
    cfg = ConfigManager(window.cfg.path).data
    assert (cfg.day_start, cfg.night_start, cfg.text_scale) == (1215, 265, 115)
    assert "font-size: 15px" in app.styleSheet()
    assert effects(cfg)["radius"] == 3 and theme_definition(cfg)["transparency"]["panels"] == 35
    assert cfg.custom_themes["custom:mine"] == custom
    editor = ThemeEditor(window)
    assert editor.options == {"effects": {"radius": 8}}
    editor.reject()
    controls.reset()
    assert effects(window.cfg.data)["radius"] == 8
    monkeypatch.setattr("src.ui.app.interface_theme", lambda cfg: "light")
    window._maybe_resync_system_theme()
    assert window._applied_theme == "light" and window.cfg.data.theme == "scheduled"


def test_live_accent_discard_and_confirm(make_window):
    app, window = make_window(auto_accent=True)
    editor = ThemeEditor(window)
    original = editor.accent
    seen = []
    def choose():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, QColorDialog):
            dialog.setCurrentColor(QColor("#fc9045"))
            seen.append(editor.accent)
            dialog.reject()
    QTimer.singleShot(0, choose)
    editor.choose_color()
    assert seen == ["#fc9045"] and editor.accent == original
    assert window.cfg.data.auto_accent
    def confirm():
        dialog = QApplication.activeModalWidget()
        dialog.setCurrentColor(QColor("#4db981"))
        dialog.accept()
    QTimer.singleShot(0, confirm)
    window._on_pick_accent()
    assert window.cfg.data.accent == "#4db981" and not window.cfg.data.auto_accent
    editor.reject()


def test_companion_preserves_local_schedule(make_window):
    app, window = make_window(theme="scheduled", day_start=520, night_start=1150,
                              anilist_accounts=["Alice"], anilist_username="Alice")
    panel = window._companion
    window.cfg.set(companion_sessions={"alice": {"token": "a"*64, "url": "https://example.workers.dev"}})
    preferences = panel.local_preferences()
    assert preferences["theme"] == "system" and "day_start" not in preferences
    panel.receive((panel.sequence, "alice", "sync"), {
        "account": "Alice", "version": 2, "preferences": {"theme": "dark"},
        "library": [], "_local_snapshot": preferences,
    })
    assert window.cfg.data.theme == "scheduled" and window.cfg.data.day_start == 520


def test_display_backup_validation(tmp_path):
    from src.core.backup import create_backup, read_backup
    from src.core.backup_schema import validate_backup
    cfg = ConfigManager(tmp_path / "config.json")
    cfg.set(theme="scheduled", text_scale=110, interface_radius=0, panel_opacity=52)
    target = tmp_path / "display.anipresence"
    create_backup(cfg, tmp_path, target)
    manifest = read_backup(target).manifest
    assert manifest["preferences"]["panel_opacity"] == 52
    assert manifest["preferences"]["text_scale"] == 110
    validate_backup(manifest)
    manifest["preferences"]["text_scale"] = -200
    with pytest.raises(ValueError):
        validate_backup(manifest)


@pytest.mark.parametrize("suffix,data", [(".gif", GIF), (".webp", WEBP)])
def test_wallpaper_lifecycle_and_profile_switch(make_window, tmp_path, monkeypatch, suffix, data):
    app, window = make_window(smooth_animations=True, anilist_accounts=["Alice", "Bob"], anilist_username="Alice")
    window.show()
    path = tmp_path / ("local"+suffix)
    path.write_bytes(data)
    editor = ThemeEditor(window)
    editor.paths["wallpaper"] = str(path)
    editor.save()
    path.unlink()
    saved = theme_definition(window.cfg.data)
    assert Path(saved["wallpaper"]).read_bytes() == data
    assert base64.b64decode(portable_theme(saved)["images"]["wallpaper"]).startswith(b"\x89PNG")
    player = window._wallpaper
    assert player.timer.isActive()
    for expected in ("#ff0000", "#0000ff", "#ff0000"):
        assert player.frame.toImage().pixelColor(0, 0).name() == expected
        player.advance()
    window.hide()
    assert not player.timer.isActive() and player.frame.isNull()
    window.show()
    assert player.timer.isActive()
    window._on_animations_changed(False)
    assert not player.timer.isActive() and not window._ambient.isHidden()
    window._on_animations_changed(True)
    for key, value, restore in (("performance_profile", "low", "balanced"), ("theme", "oled", "dark")):
        window.cfg.set(**{key: value})
        window._apply_stylesheet()
        assert not player.timer.isActive() and window._ambient.isHidden()
        window.cfg.set(**{key: restore})
        window._apply_stylesheet()
        assert player.timer.isActive()
    with monkeypatch.context() as mp:
        mp.setattr(window.controller.privacy, "active", lambda: True)
        window._refresh_incognito()
        assert not player.timer.isActive() and window._ambient.isHidden()
    window._switch_account_menu("Bob")
    assert not player.timer.isActive() and not theme_definition(window.cfg.data).get("wallpaper")
    window._switch_account_menu("Alice")
    assert player.timer.isActive()


def test_bad_animation_does_not_replace_theme(tmp_path):
    path = tmp_path / "oversized.gif"
    path.write_bytes(GIF + bytes(8_000_000))
    with pytest.raises(ValueError, match="8 MB"):
        import_wallpaper(path, tmp_path)
    assert not (tmp_path / "themes").exists()


def test_auto_accent_samples_only_changed_artwork(make_window, monkeypatch):
    app, window = make_window(auto_accent=True)
    calls = []
    monkeypatch.setattr("src.ui.app._sample_accent_color", lambda pm: calls.append(pm.cacheKey()) or "")
    window._cover_pixmap = QPixmap(16, 16)
    window._cover_pixmap.fill(Qt.gray)
    for _ in range(10):
        window._maybe_auto_accent()
    assert len(calls) == 1
    window._cover_pixmap.fill(Qt.red)
    window._maybe_auto_accent()
    assert len(calls) == 2


def test_cache_cleanup_only_removes_old_generated_covers(tmp_path):
    now = 1_800_000_000
    folder = tmp_path / "covers"
    folder.mkdir()
    nested = folder / "themes"
    nested.mkdir()
    def create(name, age):
        path = folder / name
        path.write_bytes(b"cover")
        when = now-age*86400
        os.utime(path, (when, when))
        return path
    expired = create("a"*20+".jpg", 91)
    older = create("b"*20+".webp", 30)
    recent = create("c"*20+".png", 4)
    new = create("e"*20+".jpeg", 0)
    user = create("mine.jpg", 120)
    private = create("themes/"+"f"*20+".jpg", 150)
    prune_covers(folder, now=now)
    assert not expired.exists() and older.exists()
    prune_covers(folder, now=now, budget=10)
    assert not older.exists() and recent.exists()
    prune_covers(folder, now=now, budget=0)
    assert all(p.exists() for p in (new, user, private))


def test_background_trim_and_resize(make_window):
    app, window = make_window()
    window.show()
    for width in (950, 1040, 1140, 1192):
        window.resize(width, 700)
    assert window._resize_timer.isActive()
    assert window._ambient.geometry() == window.rect()
    cache = window._images
    for i in range(4):
        cache._loaded((str(i), 1024, 1024), QImage(1024, 1024, QImage.Format_RGB32))
    budget = cache.budget
    window.hide()
    assert window._idle_trim.isActive() and not window._diagnostics_timer.isActive()
    window._trim_background_images()
    assert cache.bytes <= 8*1024*1024 and cache.budget == budget
    window.show()
    assert window._diagnostics_timer.isActive() and not window._idle_trim.isActive()


def test_scroll_reverse_and_trackpad(make_window):
    app, window = make_window(smooth_animations=True)
    window.show()
    window._navigate(window._settings_tab_index)
    app.processEvents()
    area = window._settings_page.scroll
    bar = area.verticalScrollBar()
    bar.setValue(180)
    def wheel(angle, pixel=0):
        event = QWheelEvent(QPointF(), QPointF(), QPoint(0, pixel), QPoint(0, angle),
                            Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
        window._scrolling.eventFilter(area.viewport(), event)
    wheel(-120)
    animation = window._scrolling.animations[bar]
    first = animation.endValue()
    wheel(-120)
    assert animation.endValue() > first > bar.value()
    wheel(120)
    assert animation.endValue() < bar.value()
    before = bar.value()
    wheel(0, -8)
    assert bar.value() == before + 8
    window.cfg.set(performance_profile="low")
    wheel(120)
    assert bar.value() < before


def test_placeholders_ignore_stale_results(make_window, monkeypatch):
    app, window = make_window(smooth_animations=False)
    window.show()
    window._navigate(window._library_tab_index)
    library = window._library_modern
    assert library.grid.loading
    window._on_library_loaded({"generation": -1, "sections": {}})
    assert library.grid.loading
    window._on_library_loaded({"sections": {}, "message": "Offline"})
    assert not library.grid.loading and library.empty.text() == "Offline"
    page = window._details
    monkeypatch.setattr(page.task, "submit", lambda *a: None)
    window._open_anime({"title": "Example", "anilist_id": 125})
    app.processEvents()
    assert page.skeleton.isVisible() and not page.skeleton.timer.isActive()
    page.receive(page.generation-1, {"error": "Discard me"})
    assert page.skeleton.isVisible()
    page.receive(page.generation, {"error": "Offline"})
    assert page.skeleton.isHidden() and page.retry.isVisible()


def test_slider_commit_and_reset(make_window):
    from PySide6.QtTest import QTest
    app, window = make_window(smooth_animations=False)
    window.show()
    window._navigate(window._settings_tab_index)
    panel = window._display_settings
    panel.opacity.setSliderDown(True)
    panel.opacity.setValue(43)
    assert window.cfg.data.panel_opacity == -1
    panel.opacity.setSliderDown(False)
    QTest.qWait(260)
    assert window.cfg.data.panel_opacity == 43
    panel.reset()
    assert window.cfg.data.panel_opacity == -1
