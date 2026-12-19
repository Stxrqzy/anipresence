import threading
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest

from src.anime import people
from src.ui import cinema_cast


def _finish(panel):
    for row in (panel.cast, panel.crew):
        if row.task.running:
            loop = QEventLoop()
            row.task.completed.connect(loop.quit)
            QTimer.singleShot(3000, loop.quit)
            loop.exec()
        assert not row.task.running
    QCoreApplication.processEvents()


def _person(identity, name, url=None):
    return {"id": identity, "name": {"full": name}, "image": {"large": url}}


def test_bilingual_query_keeps_single_language_people_api(monkeypatch):
    calls = []

    def query(self, document, variables):
        calls.append((document, variables))
        return {"Media": {"characters": {"edges": [], "pageInfo": {"hasNextPage": True}}}}

    monkeypatch.setattr(people.AniListClient, "_query", query)
    assert people.credits(9, page=2, bilingual=True)["more"]
    people.credits(9, language="FRENCH")
    people.credits(9, "staff", bilingual=True)
    assert calls[0][1] == {"id": 9, "page": 2}
    assert "Japanese: voiceActors(language:JAPANESE" in calls[0][0]
    assert "English: voiceActors(language:ENGLISH" in calls[0][0]
    assert "$language" not in calls[0][0]
    assert "image { large medium }" in calls[0][0] and "image { large medium }" in calls[2][0]
    assert calls[1][1]["language"] == "FRENCH" and "voiceActors(language:$language" in calls[1][0]
    assert "voiceActors" not in calls[2][0] and "language" not in calls[2][1]


def test_visible_cards_reuse_artwork_and_switch_profiles_in_place(monkeypatch, qt_application):
    calls, requests, reads, links = [], [], [], []
    portrait = QPixmap()

    def get(path, width, height):
        reads.append(path)
        return portrait

    owner = SimpleNamespace(_images=SimpleNamespace(get=get), _image_repaint_timer=QTimer(),
                            _cover_cache_path=str, _request_library_poster=requests.append)

    def fetch(identity, section, page, *, bilingual):
        calls.append((identity, section, page, bilingual, threading.get_ident()))
        if section == "staff":
            return {"entries": [None, {"node": None}, {"node": _person(20, "Artist"), "role": "Art Director"}],
                    "more": False}
        return {"entries": [{"node": _person(i, f"Character {i}", f"https://example.org/{i}.jpg"),
                             "Japanese": [_person(11, "Voice A")], "English": [_person(12, "Voice B")]}
                            for i in range(1, 9)], "more": False}

    monkeypatch.setattr(cinema_cast, "credits", fetch)
    monkeypatch.setattr(cinema_cast.webbrowser, "open", links.append)
    panel = cinema_cast.CastCrewPanel(owner, {"anilist_id": 7})
    panel.resize(650, 740)
    assert not calls
    panel.show()
    _finish(panel)
    card = panel.cast.cards[0]
    panel.grab()
    assert "https://example.org/1.jpg" in requests and "https://example.org/8.jpg" not in requests
    assert "Voiced by Voice A" in card.accessibleName()
    assert panel.crew.cards[0].detail == "Art Director"
    assert card.width() * 3 == card.height() * 2
    portrait = QPixmap(20, 30)
    portrait.fill(Qt.red)
    reads.clear()
    owner._image_repaint_timer.timeout.emit()
    qt_application.processEvents()
    assert "https://example.org/1.jpg" in reads
    assert card.grab().toImage().pixelColor(40, 40).red() == 255
    assert panel.cast.next.isVisible() and not panel.cast.previous.isVisible()
    panel.cast.next.click()
    offset = panel.cast.horizontalScrollBar().value()
    assert offset > 0 and panel.cast.previous.isVisible()
    panel.languages.button(1).click()
    assert card.detail == "Voiced by Voice B" and panel.cast.horizontalScrollBar().value() == offset
    assert panel.crew.cards[0].detail == "Art Director"
    panel.cast.previous.click()
    QTest.keyClick(card, Qt.Key_Return)
    card.voice.click()
    panel.crew.cards[0].click()
    assert links == ["https://anilist.co/character/1", "https://anilist.co/staff/12", "https://anilist.co/staff/20"]
    panel.hide()
    panel.show()
    assert sorted(call[:4] for call in calls) == [(7, "characters", 1, True), (7, "staff", 1, True)]
    assert all(call[4] != threading.get_ident() for call in calls)
    panel.deleteLater()


def test_retry_keeps_previous_page_and_uses_current_language(monkeypatch):
    pages = []

    def fetch(identity, section, page, **kwargs):
        if section == "staff":
            return {"entries": [], "more": False}
        pages.append(page)
        if len(pages) == 2:
            raise OSError("offline")
        return {"entries": [{"node": _person(page, f"Role {page}"), "Japanese": [_person(6, "Voice")]}],
                "more": page == 1}

    monkeypatch.setattr(cinema_cast, "credits", fetch)
    panel = cinema_cast.CastCrewPanel(None, {"anilist_id": 9})
    panel.show()
    _finish(panel)
    assert "No crew" in panel.crew.more.text()
    panel.cast.more.click()
    _finish(panel)
    assert "Retry" in panel.cast.more.text() and len(panel.cast.cards) == 1
    panel.cast.more.click()
    panel.languages.button(1).click()
    _finish(panel)
    assert pages == [1, 2, 2] and len(panel.cast.cards) == 2
    assert all(card.detail == "No English voice listed" and card.voice.isHidden() for card in panel.cast.cards)
    assert panel.cast.more.isHidden()
    panel.deleteLater()


def test_unmatched_and_deleted_panels_do_not_start_or_deliver_work(monkeypatch):
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    delivered = []

    def fetch(identity, section, page, **kwargs):
        if section == "characters":
            entered.set()
            release.wait(3)
            finished.set()
        return {"entries": [], "more": False}

    monkeypatch.setattr(cinema_cast, "credits", fetch)
    unmatched = cinema_cast.CastCrewPanel(None, {"title": "Unmatched"})
    unmatched.show()
    assert not unmatched.cast.task.running and not unmatched.crew.task.running
    assert "Match" in unmatched.cast.more.text()
    unmatched.deleteLater()
    panel = cinema_cast.CastCrewPanel(None, {"anilist_url": "https://anilist.co/anime/11/"})
    panel.cast.task.completed.connect(lambda *args: delivered.append(args))
    panel.show()
    assert entered.wait(3)
    panel.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    release.set()
    assert finished.wait(3)
    QCoreApplication.processEvents()
    assert not delivered
