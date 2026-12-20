"""Focused checks for the details browser, with no live API or account."""
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap, QWindow
from PySide6.QtNetwork import QTcpSocket
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from src.anime.details import episode_schedule, streaming_stills
from src.ui.bridge import UiBridge
from src.ui.cinema_details import CinemaDetails
from src.ui.details_episodes import broadcast, local_time
from src.ui.library import LibraryPanel
from src.ui import trailer


@pytest.fixture
def details(monkeypatch):
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    host.bridge = UiBridge()
    host.cfg = SimpleNamespace(data=SimpleNamespace(
        smooth_animations=False, accent="#8080ff", hide_adult_content=True))
    host.controller = SimpleNamespace(
        _account_generation=0, active_anilist_account="Test",
        watchlog=SimpleNamespace(history=lambda *a, **kw: [], progress_edit=lambda identity: None),
        recent=SimpleNamespace(items=list))
    host._applied_theme = "dark"
    host._library_modern = LibraryPanel()
    host._library_modern.setParent(host)
    host._library_modern.hide()
    host._images = SimpleNamespace(get=lambda *a: QPixmap())
    host._cover_cache_path = lambda url: url
    host._request_library_poster = lambda url: None
    host._artwork = SimpleNamespace(enrich=lambda row, **kw: row)
    host.watched = []
    host._watch_anime = host.watched.append
    page = CinemaDetails()
    monkeypatch.setattr(page.task, "submit", lambda *args: None)
    QVBoxLayout(host).addWidget(page)
    host.resize(1430, 870)
    host.show()
    app.processEvents()
    yield host, page
    host.close()
    host.deleteLater()
    app.processEvents()


def test_explicit_episode_sources_only():
    assert streaming_stills([
        {"title": "Unknown", "thumbnail": "https://example.org/1"},
        {"title": "Episode 2.5 - Special", "thumbnail": "https://example.org/2.5"},
        {"title": "Episode 2 - A Winter Day", "thumbnail": "https://example.org/2"},
    ]) == {2: {"episode_title": "A Winter Day", "episode_art": "https://example.org/2"}}
    schedule = episode_schedule({"next_airing_episode": "7", "next_airing_at": 70000,
                                 "airing_schedule": [{"episode": 8, "airingAt": 80000}]})
    assert schedule == {7: 70000, 8: 80000}
    assert broadcast({}, schedule, 6, now=60000)[0] is False
    assert broadcast({}, schedule, 7, now=70000)[0] is False
    assert broadcast({}, schedule, 8, now=70000) == (True, local_time(80000))
    assert broadcast({}, schedule, 9, now=70000) == (True, "")
    assert broadcast({"media_status": "NOT_YET_RELEASED"}, {}, 1)[0] is True


def test_release_switches_to_real_progress_control(details, monkeypatch):
    host, page = details
    now = [1800000000]
    monkeypatch.setattr("time.time", lambda: now[0])
    entry = dict(media_id=43, title="Show", next_airing_episode=3, next_airing_at=now[0] + 72480,
                 progress=1, episode=2, episode_art="https://example.org/2", episode_title="A Winter Day")
    host._library_modern.entries = [entry]
    page.open(entry)
    QApplication.processEvents()
    assert page.watch.isVisible() and page.library_action.isVisible()
    assert page.cards[0][1].episode_toggle.isChecked()
    assert not page.cards[0][1].url and page.cards[1][1].url == entry["episode_art"]
    number, art, _, _, card = page.cards[2]
    assert number == 3 and art.clock == "in 20h 8m" and not hasattr(art, "episode_toggle")
    assert local_time(entry["next_airing_at"]) in card.date.text()
    card.click()
    assert not host.watched
    now[0] = entry["next_airing_at"]
    page.refresh_airing()
    assert not art.upcoming and not art.episode_toggle.isChecked()
    QTest.mouseClick(card, Qt.LeftButton)
    assert host.watched[-1]["episode"] == 3


def test_menu_uses_canonical_identity_and_pending_state(details):
    host, page = details
    host._library_modern.entries = [dict(media_id=90, title="Saved", status="PLANNING", progress=3)]
    edits = []
    host._library_modern.status_changed.connect(lambda row, value: edits.append((row, value)))
    page.open(dict(anilist_id=90, title="Catalogue", media_status="RELEASING", episodes=9))
    page.library_action.click()
    menu = host._library_modern._status_menu
    actions = {action.data(): action for action in menu.actions() if not action.isSeparator()}
    assert all(not action.icon().isNull() for status, action in actions.items() if status)
    assert any(action.text() == "Add to Smart Queue" for action in actions.values())
    assert actions["PLANNING"].isChecked()
    actions["CURRENT"].trigger()
    assert edits == [(host._library_modern.entries[0], "CURRENT")]
    host.controller.active_anilist_account = "Another"
    actions["PAUSED"].trigger()
    assert len(edits) == 1
    menu.close()
    page.episode_changed({"media_id": 90, "loading": True})
    assert not page.library_action.isEnabled()
    page.episode_changed({"media_id": 90, "error": "Not connected"})
    assert page.notice.text() == "Not connected" and page.library_action.isEnabled()


def test_episode_controls_and_cast_lifecycle(details, monkeypatch):
    host, page = details
    monkeypatch.setattr("src.ui.cinema_cast.credits", lambda *a, **kw: {"entries": [], "more": False})
    page.open(dict(title="Test", episodes=26, anilist_id=8, description="A long description. " * 50,
                   streaming_stills={25: {"episode_title": "Final battle"}}))
    QApplication.processEvents()
    assert page.columns() == 2 and page.expand.isVisible()
    page.list_button.click()
    assert page.columns() == 1
    page.sort.setCurrentIndex(1)
    assert [n for n, *_ in page.cards] == list(range(26, 0, -1))
    assert page.ranges.isHidden()
    page.search_episode.setText("battle")
    assert [n for n, *_ in page.cards] == [25]
    page.search_episode.clear()
    page.tabs[1].click()
    QApplication.processEvents()
    assert page.cast_panel.isVisible() and page.cast_panel.cast.identity == 8
    page.tabs[0].click()
    host.resize(560, 780)
    QApplication.processEvents()
    assert page.widget().width() <= page.viewport().width()
    page.open(dict(title="Other", episodes=2, anilist_id=9))
    assert not page.cast_panel and page.search_episode.text() == ""


def test_metadata_refresh_reuses_episode_cards_until_progress_changes(details):
    host, page = details
    page.open(dict(title="Test", anilist_id=8, episodes=125))
    page.ranges.setCurrentIndex(1)
    first = page.cards[0][-1]
    assert first.isVisible()
    assert first.geometry().bottom() < page.cards[2][-1].geometry().top()
    page.receive(page.generation, {"streaming_stills": {51: {"episode_title": "A new day"}}})
    assert page.cards[0][-1] is first and first.raw[0] == "A new day"
    host._library_modern.entries = [dict(title="Test", anilist_id=8, progress=51, status="CURRENT")]
    page.render()
    assert page.cards[0][0] == 51 and page.cards[0][1].watched
    page.open(dict(title="Different", anilist_id=9, episodes=125, episode=51))
    assert page.cards[0][-1] is not first and not page.cards[0][1].watched


def test_search_recomputes_after_load_and_pages_all_results(details):
    _, page = details
    page.open({"title": "Test", "episodes": 106, "anilist_id": 8})
    page.search_episode.setText("battle")
    assert not page.cards
    page.receive(page.generation, {"streaming_stills": {n: {"episode_title": "Battle"} for n in range(2, 107, 2)}})
    assert page.ranges.count() == 2 and len(page.cards) == 50
    assert [n for n, *_ in page.cards] == list(range(2, 101, 2))
    page.ranges.setCurrentIndex(1)
    assert [n for n, *_ in page.cards] == [102, 104, 106]
    page.sort.setCurrentIndex(1)
    assert [n for n, *_ in page.cards] == [106, 104, 102]
    page.open({"title": "Next", "episodes": 109, "anilist_id": 9})
    assert page.ranges.isEnabled() and page.ranges.count() == 3
    assert page.ranges.currentText() == "1–50"
    page.search_episode.setText("battle")
    assert not page.cards
    page.search_episode.setText("100")
    page.jump_episode()
    QApplication.processEvents()
    assert page.ranges.currentText() == "51–100"
    assert not page.cards[-1][-1].visibleRegion().isEmpty()
    page.receive(page.generation, {"description": "Loaded"})
    assert page.ranges.currentText() == "51–100"
    page.sort.setCurrentIndex(1)
    assert [n for n, *_ in page.cards] == list(range(109, 100, -1))
    page.search_episode.setText("50")
    page.jump_episode()
    assert page.cards[0][0] == 50


def test_section_transitions_are_interruptible_and_respect_motion(details):
    host, page = details
    page.open(dict(title="Show", episodes=51, episode=51))
    assert page.ranges.currentText() == "51–51"
    page.tabs[2].click()
    assert page._transition is None
    host.cfg.data.smooth_animations = True
    page.tabs[3].click()
    first = page._transition
    assert first.isVisible()
    page.tabs[0].click()
    assert first.isHidden() and page._transition is not first
    page._transition.animation.setCurrentTime(page._transition.animation.duration())
    assert page._transition is None
    host.cfg.data.performance_profile = "low"
    page.ranges.setCurrentIndex(0)
    assert page._transition is None


def test_trailer_validation_and_fallback(details, monkeypatch):
    host, page = details
    opened = []
    monkeypatch.setattr(trailer.webbrowser, "open", opened.append)
    attempts = []
    monkeypatch.setattr(trailer, "_native_view", lambda: attempts.append(True))
    url = "https://www.youtube.com/watch?v=a-b_C3"
    for bad in (url + "&redirect=evil", url + "#fragment", url + "\n", "file:///video",
                "https://www.dailymotion.com/video/abc/../unknown", None, 42):
        assert not trailer.embed_url(bad)
        trailer.show_trailer(host, bad)
    assert not opened and not attempts
    page.open({"title": "Show", "trailer_url": url})
    assert page.trailer.isVisible() and not attempts
    page.trailer.click()
    assert attempts == [True] and opened == [url]
    assert trailer.embed_url(url).startswith("https://www.youtube-nocookie.com/embed/a-b_C3?")


def test_trailer_player_serves_one_frame_and_stops_on_close(details, monkeypatch):
    host, _ = details
    opened = []
    monkeypatch.setattr(trailer.webbrowser, "open", opened.append)

    class View(QWindow):
        loadingChanged = Signal(object)

        def setUrl(self, url):
            self.loaded = url

        def stop(self):
            self.stopped = True

    view = View()
    monkeypatch.setattr(trailer, "_native_view", lambda: view)
    url = "https://www.dailymotion.com/video/abc123"
    dialog = trailer.show_trailer(host, url)
    assert dialog.isVisible() and not opened
    assert view.loaded.host() == "127.0.0.1" and dialog.page.isListening()
    socket = QTcpSocket()
    disconnected = QSignalSpy(socket.disconnected)
    socket.connectToHost(view.loaded.host(), view.loaded.port())
    assert socket.waitForConnected(1000)
    socket.write(f"GET {view.loaded.path()} HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n".encode())
    socket.flush()
    assert disconnected.count() or disconnected.wait(3000)
    assert b"https://www.dailymotion.com/embed/video/abc123?" in bytes(socket.readAll())
    assert not dialog.page.isListening()
    view.loadingChanged.emit(SimpleNamespace(status=lambda: SimpleNamespace(name="Failed")))
    assert not dialog.timeout.isActive() and dialog.player.isHidden()
    next(b for b in dialog.findChildren(QPushButton) if b.text() == "Open in browser").click()
    assert opened == [url] and view.stopped and not dialog.isVisible()
