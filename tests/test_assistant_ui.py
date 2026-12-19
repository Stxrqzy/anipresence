"""Exercise the real desktop page and async account/privacy transitions without live providers."""
from datetime import datetime, timedelta
import threading
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QDesktopServices
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from test_ui_effects import make_window
from src.anime import assistant
from src.core.private_store import PrivateStore
from src.ui.assistant import GEMINI, LOCAL, OFFLINE, _Cover
from src.ui.assistant_widgets import Bubble, ChatButton


def wait(page):
    until = time.monotonic() + 5
    while (page.storage.running or page.task.running) and time.monotonic() < until:
        QTest.qWait(20)
    assert not page.loading and not page.pending


def open_page(make_window, **kwargs):
    app, owner = make_window(anilist_accounts=["Alice", "Bob"], anilist_username="Alice",
                             smooth_animations=False, **kwargs)
    owner.show()
    owner._navigate(owner._assistant_tab_index)
    app.processEvents()
    page = owner._assistant
    wait(page)
    assert page.isVisible() and page.saved
    owner._on_library_loaded({"username": "Alice", "sections": {"Watching": [
        {"anilist_id": 12, "title": "Alice example", "status": "CURRENT", "progress": 2, "episodes": 8,
         "genres": ["Drama"], "duration": 21}]}})
    return owner, page


def send(page, prompt):
    page.input.setPlainText(prompt)
    QTest.keyClick(page.input, Qt.Key_Return)
    wait(page)


def test_cached_posters_online_fetch_and_destination_search(make_window, monkeypatch):
    owner, page = open_page(make_window, streaming_site="Netflix")
    downloads, opened = [], []
    monkeypatch.setattr(owner, "_request_library_poster", downloads.append)
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(bytes(url.toEncoded())) or True)
    url = "https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx12-study.png"
    owner._library_modern.entries[0].update(title="A & B / 日本", cover=url,
                                          url="https://www.netflix.com/watch/999")
    page.mode.setCurrentIndex(OFFLINE)
    send(page, "What should I continue?")
    cover = page.findChild(_Cover)
    cover.grab()
    stream = next(w for w, cmd in page.online_controls if cmd == "stream")
    assert not stream.isEnabled() and not downloads and not opened
    page.mode.setCurrentIndex(LOCAL)
    cover.grab()
    assert url in downloads and stream.isEnabled() and stream.text() == "Search on Netflix"
    stream.trigger()
    assert opened == [b"https://www.netflix.com/search?q=A%20%26%20B%20%2F%20%E6%97%A5%E6%9C%AC"]
    owner.cfg.data.streaming_site = "Custom"
    owner.cfg.data.streaming_search_url = "https://video.example/find/{query}"
    stream.trigger()
    assert opened[-1].startswith(b"https://video.example/find/A%20%26%20B")
    owner.cfg.data.streaming_search_url = "javascript:{query}"
    stream.trigger()
    assert len(opened) == 2
    page.mode.setCurrentIndex(OFFLINE)
    downloads.clear()
    path = owner._cover_cache_path(url)
    path.parent.mkdir(exist_ok=True, parents=True)
    image = QImage(136, 192, QImage.Format_RGB32)
    image.fill(QColor("#74a822"))
    assert image.save(str(path))
    cover.grab()
    owner._images.pool.waitForDone(3000)
    QTest.qWait(40)
    assert cover.grab().toImage().pixelColor(34, 48).name() == "#74a822"
    path.unlink()
    owner.cfg.data.privacy_mode = True
    page.account_changed()
    send(page, "What should I continue?")
    page.findChild(_Cover).grab()
    page._act(page.turns[0]["cards"][0], "stream")
    assert not downloads and len(opened) == 2


def test_desktop_conversation_switch_temporary_incognito_clear(make_window, monkeypatch):
    owner, page = open_page(make_window)
    page.mode.setCurrentIndex(OFFLINE)
    send(page, "What should I continue?")
    assert page.turns[0]["cards"][0]["title"] == "Alice example"
    assert page.revision == 1
    page.retry.click()
    wait(page)
    assert page.revision == 2 and len(page.turns) == 1
    page.new.click()
    send(page, "my taste")
    assert len(page.rail.rows) == 2
    page.rail.search.setText("continue")
    assert page.rail.rows[0][0].isHidden() and not page.rail.rows[1][0].isHidden()
    page.rail.rows[1][0].findChild(ChatButton).click()
    assert page.turns[0]["question"] == "What should I continue?"
    page.input.setPlainText("draft")
    owner._populate_anilist_accounts()
    assert page.input.toPlainText() == "draft"
    owner._switch_account_menu("Bob")
    wait(page)
    assert not page.turns and not page.input.toPlainText() and page.mode.currentIndex() == LOCAL
    assert not page.rail.search.text()
    assert not any("Alice" in label.text() for label in page.findChildren(QLabel))
    page.temporary.setChecked(True)
    send(page, "my taste")
    assert "Alice example" not in str(page.turns)
    assert not PrivateStore(owner.controller.private_path, "Bob").get("assistant", "conversations")
    owner._switch_account_menu("Alice")
    wait(page)
    assert len(page.rail.rows) == 2
    owner.controller.set_incognito(True)
    wait(page)
    assert not page.turns and not page.mode.isEnabled() and page.temporary.isChecked()
    send(page, "Recommend anime")
    owner.controller.set_incognito(False)
    wait(page)
    assert len(page.records) == 2 and "Recommend anime" not in str(page.records)
    monkeypatch.setattr(page, "_confirm", lambda *a: True)
    page.rail.rows[0][0].findChild(QPushButton, "chatTool").menu().actions()[0].trigger()
    wait(page)
    assert len(page.records) == 1
    page.rail.clear.trigger()
    wait(page)
    assert not page.records and not PrivateStore(owner.controller.private_path, "Alice").get("assistant", "conversations")


def test_chat_rail_layout_dates_search_and_composer(make_window, monkeypatch):
    owner, page = open_page(make_window)
    owner.resize(1400, 850)
    page.mode.setCurrentIndex(OFFLINE)
    page.ideas.menu().actions()[3].trigger()
    assert page.input.toPlainText() == "What should I continue?"
    page.send_button.click()
    wait(page)
    turn = page.turns[0]
    now = datetime.now()
    page.records.extend({"id": str(i)*32, "turns": [dict(turn, question="Plan tonight",
                         at=int((now - timedelta(days=i)).timestamp()))]} for i in (1, 4, 8))
    page._sync_chats()
    QTest.qWait(40)
    assert list(page.rail.groups) == ["Today", "Yesterday", "Last 7 days", "Older"]
    assert page.rail.isVisible() and page.new.height() >= 36
    bubble = page.findChild(Bubble)
    assert bubble.height() >= bubble.heightForWidth(bubble.width())
    assert page.send_button.height() >= 36
    copied = []
    monkeypatch.setattr(QApplication.clipboard(), "setText", copied.append)
    next(b for b in page.findChildren(QPushButton) if b.accessibleName() == "Copy reply").click()
    assert "Alice example" in copied[0]
    page.rail.search.setText("ALICE EXAMPLE")
    assert all(not row.isHidden() for row, *_ in page.rail.rows)
    page.rail.search.setText("no match")
    assert page.rail.empty.isVisible()
    assert all(label.isHidden() for label in page.rail.groups.values())
    page.rail.search.clear()
    page.rail.collapse.click()
    assert not page.rail.isVisible() and page.expand.isVisible()
    page.expand.click()
    assert page.rail.isVisible()
    page.input.setPlainText("Draft")
    QTest.keyClick(page.input, Qt.Key_Return, Qt.ShiftModifier)
    assert "\n" in page.input.toPlainText() and not page.pending
    monkeypatch.setattr(page, "_confirm", lambda *a: True)
    page.rail.rows[-1][0].findChild(QPushButton, "chatTool").menu().actions()[0].trigger()
    wait(page)
    assert len(page.records) == 3 and "Draft" in page.input.toPlainText()
    owner.resize(760, 650)
    QTest.qWait(40)
    assert page.expand.isVisible() and not page.rail.isVisible()
    page.expand.click()
    assert page.rail.isVisible() and not page.main.isVisible()
    page.rail.rows[0][0].findChild(ChatButton).click()
    assert page.main.isVisible() and "Draft" in page.input.toPlainText()
    send(page, "What should I continue? " + "Pick something short. " * 15)
    QTest.qWait(40)
    bubble = page.findChildren(Bubble)[-1]
    assert bubble.height() >= bubble.heightForWidth(bubble.width())
    assert bubble.height() > 60 and bubble.width() < page.scroll.viewport().width()


def test_reply_and_explicit_actions(make_window, monkeypatch):
    owner, page = open_page(make_window)
    owner.cfg.data.gemini_keys = {"alice": "example-only-key"}
    owner.cfg.data.recommendation_settings = {"alice": {"enabled": True}}
    candidate = {"anilist_id": 13, "title": "New show", "genres": ["Drama"]}
    monkeypatch.setattr(assistant, "recommendations", lambda *a: {"entries": [candidate]})
    monkeypatch.setattr(assistant, "call_gemini", lambda *a, **kw: (
        {"ids": [13], "reply": "A strong match for drama."}, "Connected"))
    changes = []
    monkeypatch.setattr(owner.controller, "change_library_status", lambda *args: changes.append(args))
    page.mode.setCurrentIndex(GEMINI)
    send(page, "Recommend anime")
    assert page.turns[0]["provider"] == "Gemini" and not changes
    assert any("strong match" in label.text() for label in page.findChildren(QLabel))
    row = page.turns[0]["cards"][0]
    page._act(row, "similar")
    assert page.input.toPlainText() == "More like New show"
    page._act(row, "like")
    assert owner.cfg.data.taste_profiles["alice"]["feedback"]["13"]["vote"] == "like"
    owner.cfg.data.anilist_access_token = "test-token"
    owner.cfg.data.anilist_sync_account = "Alice"
    monkeypatch.setattr(page, "_confirm", lambda *a: False)
    page._act(row, "plan")
    assert not changes
    monkeypatch.setattr(page, "_confirm", lambda *a: True)
    page._act(row, "plan")
    assert changes[0][0]["anilist_id"] == 13 and changes[0][1] == "PLANNING"
    owner.bridge.library_changed.emit({"account": "Alice", "_privacy_epoch": owner.controller.privacy.epoch,
                                       "media_id": 13, "result": {"status": "PLANNING"}})
    assert page.pending_plan is None and "Added" in page.notice.text()


def test_switch_discards_inflight_lookup_before_gemini_or_storage(make_window, monkeypatch):
    owner, page = open_page(make_window)
    owner.cfg.data.gemini_keys = {"alice": "example-only-key"}
    owner.cfg.data.recommendation_settings = {"alice": {"enabled": True}}
    started, release = threading.Event(), threading.Event()
    sent = []
    def slow(*args):
        started.set()
        release.wait(4)
        return {"entries": [{"anilist_id": 87, "title": "Late response"}]}
    monkeypatch.setattr(assistant, "recommendations", slow)
    monkeypatch.setattr(assistant, "call_gemini", lambda *a, **kw: sent.append(a))
    page.mode.setCurrentIndex(GEMINI)
    page.input.setPlainText("Recommend anime")
    page.send()
    assert started.wait(2)
    owner._switch_account_menu("Bob")
    release.set()
    wait(page)
    assert not page.records and not page.turns and not sent
    assert not PrivateStore(owner.controller.private_path, "Alice").get("assistant", "conversations")
    page.shutdown()
    owner.bridge.privacy_changed.emit()
    assert page.closed and not page.rail.rows
