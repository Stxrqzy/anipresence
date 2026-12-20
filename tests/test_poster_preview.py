"""Exercise the shared poster overlay without opening a player or making live requests."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QListWidgetItem, QVBoxLayout, QWidget

from src.anime import browse
from src.ui.bridge import UiBridge
from src.ui.library import PosterGrid


URL = "https://www.youtube.com/watch?v=sample_1"


@pytest.fixture
def grid(monkeypatch):
    app = QApplication.instance() or QApplication([])
    owner = QWidget()
    owner.cfg = SimpleNamespace(data=SimpleNamespace(
        smooth_animations=False, performance_profile="balanced", accent="#8780ef",
        hide_adult_content=True, privacy_mode=False))
    owner.bridge = UiBridge()
    owner.controller = SimpleNamespace(
        active_anilist_account="Alice", _account_generation=1,
        privacy=SimpleNamespace(active=lambda: False, blocked=lambda _: False, epoch=1))
    owner._applied_theme = "dark"
    owner._artwork = SimpleNamespace(enrich=lambda row, **kw: row)
    owner.queue = []
    owner._open_organization = lambda entry: owner.queue.append(entry)
    monkeypatch.setattr("src.ui.poster_preview.poster_metadata", lambda *a: {})
    grid = PosterGrid(catalogue=True)
    QVBoxLayout(owner).addWidget(grid)
    owner.resize(940, 580)
    for i in range(1, 13):
        entry = dict(title=f"Title {i}", anilist_id=i, genres=["Fantasy", "Drama"], mean_score=87)
        if i != 2:
            entry.update(description="<i>A story</i> about a ship.", trailer_url=URL)
        item = QListWidgetItem()
        item.setData(Qt.UserRole, entry)
        grid.addItem(item)
    owner.show()
    grid.setCurrentRow(0)
    grid.setFocus()
    app.processEvents()
    yield grid
    owner.close()
    owner.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def test_delayed_hover_can_move_to_actions_and_scroll_away(grid, monkeypatch):
    played = []
    monkeypatch.setattr("src.ui.trailer.show_trailer", lambda *args: played.append(args))
    view = grid.viewport()
    QTest.mouseMove(view, QPoint(1, 1))
    QTest.mouseMove(view, grid.visualItemRect(grid.item(0)).center())
    preview = grid.preview
    assert preview.delay.isActive() and not preview.isVisible()
    QTest.qWait(550)
    assert preview.isVisible() and grid.window().rect().contains(preview.geometry())
    assert preview.synopsis.text().startswith("<i>") and preview.synopsis.textFormat() == Qt.PlainText
    assert "8.7" in preview.rating.text() and "Drama" in preview.genres.text()
    assert not preview.request.isActive() and not preview.task.running and not played
    QTest.mouseMove(preview.trailer, preview.trailer.rect().center())
    QTest.qWait(270)
    assert preview.isVisible()
    QTest.mouseClick(preview.trailer, Qt.LeftButton)
    assert played == [(grid.window(), URL)] and not preview.isVisible()
    QTest.mouseMove(view, grid.visualItemRect(grid.item(0)).center())
    grid.verticalScrollBar().setValue(40)
    assert not preview.delay.isActive()


def test_keyboard_access_and_existing_grid_actions(grid):
    activated, menus = [], []
    grid.itemActivated.connect(activated.append)
    grid.status_requested.connect(lambda entry, pos: menus.append(entry))
    assert grid.item(0).data(Qt.AccessibleTextRole) == "Title 1"
    QTest.keyClick(grid, Qt.Key_P)
    card = grid.preview
    assert card.isVisible() and card.details.hasFocus()
    QTest.keyClick(card.details, Qt.Key_Escape)
    assert not card.isVisible() and grid.hasFocus()
    QTest.keyClick(grid, Qt.Key_P)
    QTest.keyClick(card.details, Qt.Key_Return)
    assert activated == [grid.item(0)]
    QTest.keyClick(grid, Qt.Key_P)
    card.library.click()
    assert menus == [grid.item(0).data(Qt.UserRole)]
    QTest.keyClick(grid, Qt.Key_P)
    card.queue.click()
    assert grid.window().queue == menus
    QTest.keyClick(grid, Qt.Key_P)
    grid.clear()
    assert not card.isVisible() and not card.title.text()


def test_missing_data_is_bounded_and_rechecked_at_delivery(grid, monkeypatch):
    owner = grid.window()
    submitted = []
    monkeypatch.setattr("src.ui.poster_preview.LatestTask.submit",
                        lambda self, token, job: submitted.append((token, job)))
    grid.setCurrentRow(1)
    QTest.keyClick(grid, Qt.Key_P)
    QApplication.processEvents()
    card = grid.preview
    assert len(submitted) == 1 and not card.trailer.isEnabled()
    token, job = submitted[0]
    card.dismiss()
    grid.setCurrentRow(0)
    QTest.keyClick(grid, Qt.Key_P)
    card._receive(token, {"description": "Second title", "trailer_url": URL})
    assert "Second title" not in card.synopsis.text()
    card.dismiss()
    grid.setCurrentRow(1)
    QTest.keyClick(grid, Qt.Key_P)
    assert card.synopsis.text() == "Second title" and card.trailer.isEnabled()
    assert not card.request.isActive() and len(submitted) == 1
    owner.controller._account_generation += 1
    card.queue.click()
    assert not owner.queue and not card.isVisible() and not card.cache
    assert job() == {}
    card._receive(token, {"description": "Wrong account"})
    assert not card.cache


def test_private_low_power_and_invalidated_previews(grid):
    owner = grid.window()
    grid.setCurrentRow(1)
    owner.cfg.data.performance_profile = "low"
    QTest.keyClick(grid, Qt.Key_P)
    card = grid.preview
    assert card.isVisible() and not card.request.isActive()
    owner.controller.privacy.epoch += 1
    owner.bridge.privacy_changed.emit()
    assert not card.isVisible()
    owner.cfg.data.privacy_mode = True
    QTest.keyClick(grid, Qt.Key_P)
    assert not card.isVisible()
    owner.cfg.data.privacy_mode = False
    owner.controller.privacy.active = lambda: True
    QTest.keyClick(grid, Qt.Key_P)
    assert not card.isVisible()
    owner.controller.privacy.active = lambda: False
    grid.currentItem().setData(Qt.UserRole, dict(title="Filtered", is_adult=True))
    QTest.keyClick(grid, Qt.Key_P)
    assert not card.isVisible()


def test_skeleton_only_animates_visible_empty_loading_grid(grid):
    cfg = grid.window().cfg.data
    grid.clear()
    grid.loading = True
    grid.viewport().grab()
    assert not grid.skeleton_timer.isActive()
    cfg.smooth_animations = True
    grid.viewport().grab()
    assert grid.skeleton_timer.isActive()
    cfg.performance_profile = "low"
    QTest.qWait(85)
    assert not grid.skeleton_timer.isActive()
    cfg.performance_profile = "balanced"
    grid.viewport().grab()
    grid.hide()
    assert not grid.skeleton_timer.isActive()
    grid.show()
    grid.viewport().grab()
    assert grid.skeleton_timer.isActive()
    grid.loading = False
    assert not grid.skeleton_timer.isActive()


def test_metadata_uses_a_single_public_id_and_validates_response(monkeypatch):
    calls, closed = [], []
    media = {"id": 8, "description": "<b>Here</b> &amp; there",
             "trailer": {"site": "youtube", "id": "sample_1"}}

    class Client:
        def __init__(self, timeout):
            assert 0 < timeout <= 5
            self._session = SimpleNamespace(close=lambda: closed.append(True))

        def _query(self, query, variables, _retry):
            assert not _retry and "type: ANIME" in query
            calls.append(variables)
            return {"Media": media}

    monkeypatch.setattr(browse, "AniListClient", Client)
    data = browse.poster_metadata(8)
    assert data["description"] == "Here & there" and data["trailer_url"] == URL
    assert calls == [{"id": 8}] and closed == [True]
    assert browse.poster_metadata(9) == {}
    media["isAdult"] = True
    assert browse.poster_metadata(8) == {}
    assert len(closed) == 3
