"""Exercise Overview in a real Qt scroll viewport, with deferred catalogue delivery."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from src.config import ConfigManager
from src.core.dashboard import layout_for, preset, save_layout
from src.ui.cinema import Overview, stylesheet
from src.ui.library import PosterGrid


@pytest.fixture
def overview(tmp_path):
    app = QApplication.instance() or QApplication([])
    owner = QWidget()
    owner.setObjectName("cinemaRoot")
    owner.cfg = ConfigManager(tmp_path / "test.json")
    owner.cfg.set(smooth_animations=False, taste_profiles={"alice": {"favorite_genres": ["Fantasy"]}})
    owner._applied_theme = "dark"
    owner.setStyleSheet(stylesheet("dark"))
    owner._current_payload = None
    owner._artwork = SimpleNamespace(enrich=lambda entry, **kwargs: entry)
    owner._library_modern = SimpleNamespace(entries=[])
    owner._continue_frame = SimpleNamespace(entries=[])
    owner._remove_continue = lambda _: None
    owner.opened = []
    owner._open_anime = owner.opened.append
    owner.controller = SimpleNamespace(
        active_anilist_account="Alice", _account_generation=1,
        privacy=SimpleNamespace(epoch=1, active=lambda: False),
        watchlog=SimpleNamespace(revision=1, history=lambda *a, **kw: [], progress_edit=lambda _: None),
        recent=SimpleNamespace(items=lambda: []), private_path=tmp_path / "private.sqlite")
    home = Overview()
    QVBoxLayout(owner).addWidget(home)
    owner.resize(670, 900)
    owner.tasks = []
    home.workspace.remote.submit = lambda token, work: owner.tasks.append((token, work))
    home.workspace.task.submit = lambda token, work: None

    def show(*visible):
        profile = preset()
        profile["hidden"] = [k for k in profile["order"] if k not in visible]
        save_layout(owner.cfg, "Alice", profile)
        owner.show()
        app.processEvents()
        home.refresh()
        app.processEvents()

    yield app, owner, home, show
    owner.close()
    owner.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)


def test_feature_selection_respects_playback_filter_and_motion(overview):
    app, owner, home, show = overview
    owner._library_modern.entries = [
        {"title": "First", "anilist_id": 1}, {"title": "Adult", "is_adult": True},
        {"title": "Second", "anilist_id": 2}]
    owner._current_payload = {"title": "First", "anilist_id": 1, "episode": 2}
    show("hero")
    hero = home.hero
    assert hero.width() == home.viewport().width()
    assert hero.title.property("compact") == (home.viewport().width() < 650)
    assert hero.selected["episode"] == 2 and len(hero.slides) == 2
    assert not hero.rotation.isActive()
    QTest.keyClick(hero.previous, Qt.Key_Space)
    home.refresh(refresh_cards=False)
    hero.button.click()
    assert owner.opened[-1]["title"] == "Second"
    assert hero.counter.text() == "2 / 2"
    owner._current_payload = None
    owner.cfg.set(smooth_animations=True)
    home.refresh()
    assert hero.rotation.isActive()
    hero.toggle.click()
    assert not hero.rotation.isActive()
    hero.toggle.click()
    owner.cfg.set(performance_profile="low")
    home.refresh()
    assert not hero.rotation.isActive()
    assert not owner.tasks


def test_hero_timeline_follows_live_slide_and_spoiler_policy(overview):
    app, owner, home, show = overview
    owner._library_modern.entries = [{"title": "Another show", "anilist_id": 2}]
    entry = {"title": "Series", "episode": 4, "episode_title": "The River", "anilist_id": 1,
             "current_time": 30, "duration": 120}
    owner._current_payload = entry
    show("hero")
    hero = home.hero
    assert hero.subtitle.text() == "Episode 4 · The River"
    assert hero.timeline.isVisible() and hero.progress.value() == 250
    assert hero.clock.text() == "00:30 / 02:00"
    hero.move_slide(1)
    assert not hero.timeline.isVisible() and not hero.clock.text()
    owner._current_payload = dict(entry, current_time=90)
    home.update_playback(owner._current_payload)
    assert hero.selected["title"] == "Another show" and hero.timeline.isHidden()
    hero.move_slide(-1)
    assert hero.progress.value() == 750 and hero.selected["current_time"] == 90
    owner.cfg.set(spoiler_protection=True)
    owner._current_payload = dict(entry, paused=True, current_time=150)
    home.refresh()
    assert hero.eyebrow.text() == "PAUSED" and hero.progress.value() == 1000
    assert hero.subtitle.accessibleName() == "Episode 4"
    owner._current_payload = dict(entry, duration=0)
    home.refresh()
    assert hero.timeline.isHidden() and not hero.progress.accessibleDescription()
    owner._current_payload = None
    home.refresh()
    assert hero.timeline.isHidden()


def test_hero_composites_bright_art_before_rounding_and_reuses_it(overview, monkeypatch):
    from PySide6.QtGui import QPixmap
    app, owner, home, show = overview
    bright = QPixmap(900, 450)
    bright.fill(Qt.white)
    monkeypatch.setattr("src.ui.featured.theme_art", lambda *a, **kw: bright)
    owner._current_payload = {"title": "Series", "episode": 2, "duration": 100, "current_time": 0}
    show("hero")
    hero = home.hero
    image = hero.grab().toImage()
    key = hero._background.cacheKey()
    for y in range(24):
        for x in range(24):
            for row in (y, image.height()-1-y):
                pixel = image.pixelColor(x, row)
                assert pixel.alpha() == 0 or pixel.lightness() < 48
    home.update_playback(dict(owner._current_payload, current_time=22))
    hero.grab()
    assert hero._background.cacheKey() == key and hero.progress.value() == 220
    owner.controller.privacy.epoch += 1
    owner.controller.privacy.active = lambda: True
    home.refresh()
    assert hero.timeline.isHidden() and not hero.clock.text()


def test_recommendations_load_into_horizontal_poster_row_and_drop_stale_results(overview, monkeypatch):
    app, owner, home, show = overview
    owner.cfg.set(smooth_animations=True)
    owner._library_modern.entries = [{"title": "Seed", "anilist_id": 22}]
    calls = []

    def recommend(library, hide, preferences):
        calls.append((library, hide, preferences))
        return {"entries": [{"anilist_id": i, "title": f"Pick {i}", "suggestion_reason": "Fantasy"}
                            for i in range(1, 13)]}

    monkeypatch.setattr("src.anime.browse.recommendations", recommend)
    show("hero", "recommendations")
    section = home.sections["recommendations"]
    section.skeleton.grab()
    assert section.skeleton.timer.isActive()
    token, fetch = owner.tasks.pop()
    response = fetch()
    assert calls == [(owner._library_modern.entries, True, {"favorite_genres": ["Fantasy"]})]
    home.workspace.remote_loaded(token, response)
    app.processEvents()
    assert section.skeleton.isHidden() and not section.skeleton.timer.isActive()
    grid = section.results
    assert isinstance(grid, PosterGrid) and not grid.isWrapping()
    assert grid.item(0).data(Qt.AccessibleDescriptionRole) == "Fantasy"
    assert grid.horizontalScrollBar().maximum() > 0
    owner.cfg.set(smooth_animations=False)
    section.controls.forward.click()
    assert grid.horizontalScrollBar().value() > 0
    assert home.hero.slides[0][1]["title"] == "Pick 1"
    owner.controller.privacy.epoch += 1
    owner.controller.privacy.active = lambda: True
    home.refresh()
    home.workspace.remote_loaded(token, response)
    assert not grid.count() and not owner.tasks
    assert all(label != "FOR YOU" for label, _ in home.hero.slides)


def test_drag_updates_draft_then_saves_for_one_account(overview):
    app, owner, home, show = overview
    show("hero", "watching", "shortcuts")
    tools = home.tools
    tools.begin()
    app.processEvents()
    before = layout_for(owner.cfg, "Alice")
    handle = tools.tools["watching"].title
    target = handle.mapFromGlobal(home.hero.mapToGlobal(QPoint(20, 20)))
    QTest.mousePress(handle, Qt.LeftButton, pos=handle.rect().center())
    QTest.mouseMove(handle, target)
    assert tools.indicator.isVisible()
    QTest.mouseRelease(handle, Qt.LeftButton, pos=target)
    assert tools.draft["order"][0] == "watching"
    assert not tools.indicator.isVisible()
    assert layout_for(owner.cfg, "Alice") == before
    tools.finish(True)
    assert layout_for(owner.cfg, "Alice")["order"][0] == "watching"
    assert layout_for(owner.cfg, "Bob") == preset()


def test_continue_row_reaches_all_cards_and_preserves_keyboard_activation(overview):
    app, owner, home, show = overview
    owner._continue_frame.entries = [{"title": f"Episode {i}", "episode": 2} for i in range(6)]
    show("watching")
    assert len(home.cards) == 6 and home.watch_controls.isVisible()
    assert home.widget().width() <= home.viewport().width()
    home.watch_controls.forward.click()
    assert home.watching.horizontalScrollBar().value() > 0
    QTest.keyClick(home.cards[-1], Qt.Key_Space)
    assert owner.opened[-1]["title"] == "Episode 5"
