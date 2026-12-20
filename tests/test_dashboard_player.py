"""Dashboard and search flows using the desktop's real account stores."""
import time

from test_ui_effects import make_window
from test_extension_studio import wait
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from src.core.palette import recent_searches, remember_search
from src.core.private_store import PrivateStore
from src.ui.banner_playback import next_url, ResumeRequest
from src.ui.banner_settings import BannerSettings, preferences


def test_next_requires_matching_episode_and_known_availability():
    episode = dict(episode=4, url="https://video.test/watch/ep-4", episodes_total=12)
    assert next_url(episode) == "https://video.test/watch/ep-5"
    for changes in (dict(episodes_total=4), dict(episode=5), dict(next_airing_episode=5),
                    dict(url="https://video.test/watch/234562"), dict(url="file:///ep-4")):
        assert next_url(dict(episode, **changes)) is None


def test_watch_restores_one_matching_saved_timestamp(make_window, monkeypatch):
    app, w = make_window(streaming_site="ani.pm", smooth_animations=False)
    saved = dict(title="Moon", anilist_id=12, episode=3, url="https://ani.pm/watch/ep-3",
                 current_time=347.25, duration=1200, last_watched=time.time())
    w.controller.recent.add(saved)
    seeks = []
    monkeypatch.setattr("src.ui.app.webbrowser.open", lambda url: url == saved["url"])
    def request(action, generation, point, *, expected):
        assert action == "seekTo" and generation == w.controller._account_generation
        seeks.append(point["timestamp"])
    monkeypatch.setattr(w.controller, "request_player_action", request)
    w._watch_anime(saved)
    w.bridge.recent.emit(w.controller.recent.items())
    live = dict(saved, player_ready=True, current_time=2, _account_generation=w.controller._account_generation)
    for changes in (dict(episode=4), dict(anilist_id=11), dict(player_ready=False), dict(seeking=True)):
        w._on_detection(dict(live, **changes))
    assert not seeks and w._resume_request
    w._on_detection(live)
    w._on_detection(live)
    assert seeks == [347.25] and not w._resume_request
    for changes in (dict(duration=1250), dict(current_time=350)):
        w._watch_anime(saved)
        w._on_detection(dict(live, **changes))
        assert not w._resume_request and seeks == [347.25]
    w._watch_anime(saved)
    w.controller.set_incognito(True)
    w._on_detection(live)
    assert seeks == [347.25] and not w._resume_request
    assert ResumeRequest.create(w, saved, saved["url"]) is None


def test_real_bridge_session_controls_and_resume(make_window, monkeypatch):
    from test_controller_extension import _payload
    from src.anime.anilist import Media
    app, w = make_window(rpc_enabled=False, detection_enabled=True, streaming_site="Custom",
                        streaming_search_url="https://gogoanime.example/search?q={query}", smooth_animations=False)
    ctrl = w.controller
    monkeypatch.setattr(ctrl, "_resolve_anime", lambda detection: (Media(20, title_english="Example"), 100))
    monkeypatch.setattr("src.ui.app.webbrowser.open", lambda url: True)
    payload = dict(_payload(), documentID="doc", tab="1", playerVersion=1,
                   playerDocument="player", playerURL="https://player.example/watch")
    payload["video"].update(currentTime=2., playbackRate=1.5)
    saved = dict(title="Example", episode=5, anilist_id=20, url=payload["url"], current_time=286.75, duration=1200)
    ctrl.recent.add(saved)
    w.show()
    app.processEvents()
    w._watch_anime(saved)
    ctrl.extension.report(payload)
    ctrl._tick_extension([("1", payload)])
    app.processEvents()
    pending, = ctrl.desktop_actions()
    assert pending["command"]=="seekTo" and pending["position"] == 286.75
    ctrl.desktop_command({"command":"desktopConfirm", "id":pending["id"]})
    ctrl.desktop_command({"command":"desktopResult", "id":pending["id"], "status":"done"})
    timeline = w._cinema_overview.hero.timeline
    assert timeline.bar.available
    timeline.play.click()
    action, = ctrl.desktop_actions()
    assert action["command"]=="togglePause"
    assert not timeline.bar.available
    ctrl.desktop_command({"command":"desktopConfirm", "id":action["id"]})
    ctrl.desktop_command({"command":"desktopResult", "id":action["id"], "status":"done"})
    timeline.tick()
    assert timeline.bar.available


def test_preferences_lazy_pages_and_metadata_boundary(make_window, monkeypatch):
    from src.anime.details import streaming_stills
    app, w = make_window(smooth_animations=False, anilist_username="Alice")
    entry = {"title":"Moon", "anilist_id":2, "episode":3}
    w.show()
    app.processEvents()
    assert w._activity_page is None and not hasattr(w._cinema_stats, "metrics")
    dialog = BannerSettings(w, entry)
    dialog.height_box.setValue(470)
    dialog.sliders["gradient"].setValue(71)
    dialog.images[dialog.key] = "sample.png"
    dialog.save()
    w._on_detection(entry)
    h = w._cinema_overview.hero
    assert h.minimumHeight()==470 and h.local_image=="sample.png" and h.settings["gradient"]==71
    calls = []
    def load(*args):
        calls.append(1)
        return {"anilist_id":2, "streaming_stills":streaming_stills([
            {"title":"Episode 3", "thumbnail":"https://example.org/pic"},
            {"title":"Ep. #3: Starry Night"}])}
    monkeypatch.setattr("src.ui.details.load_details", load)
    w._open_anime(entry)
    wait(w._details.task)
    w._open_anime(entry)
    assert calls == [1] and w._details.episode_name(entry) == "Starry Night"
    assert not w._details.episode_name(dict(entry, episode=4))
    w._navigate(0)
    w._on_detection(entry)
    assert "Starry Night" in h.subtitle.text()
    w.controller.switch_anilist_account("Bob")
    app.processEvents()
    assert not preferences(w) and not w._details.episode_name(entry)


def test_local_background_import_reset_and_dialog_privacy(make_window, tmp_path, monkeypatch):
    from PySide6.QtGui import QImage, QColor
    from pathlib import Path
    from src.ui.theme_art import read_art
    monkeypatch.setattr("src.config.APP_DIR", tmp_path)
    app, w = make_window(smooth_animations=False, privacy_mode=True)
    entry = {"title":"Local", "anilist_id":2}
    w.show()
    w._on_detection(entry)
    app.processEvents()
    source = tmp_path / "art.png"
    image = QImage(500,300,QImage.Format_RGB32)
    image.fill(QColor("#2b9991"))
    assert image.save(str(source))
    monkeypatch.setattr("src.ui.banner_settings.QFileDialog.getOpenFileName", lambda *args: (str(source), ""))
    picker = BannerSettings(w, entry)
    picker.show()
    picker.pick()
    picker.save()
    source.unlink()
    w._cinema_overview.refresh()
    hero = w._cinema_overview.hero
    assert Path(hero.local_image).is_file()
    assert read_art(hero.local_image).pixelColor(1,1).name() == "#2b9991"
    w._on_detection(dict(entry, anilist_id=3))
    assert not hero.local_image
    reset = BannerSettings(w, entry)
    reset.clear_image()
    reset.save()
    assert not preferences(w)["images"]
    dialog = BannerSettings(w, entry)
    dialog.show()
    w.controller.set_incognito(True)
    assert not dialog.isVisible()


def test_search_history_trending_preview_and_privacy(make_window, monkeypatch):
    app, w = make_window(navigation_layout="top", anilist_username="Alice", smooth_animations=False)
    monkeypatch.setattr(w, "_open_anime", lambda e: None)
    monkeypatch.setattr("src.ui.quick_search.catalogue", lambda *a: {"entries":[]})
    w.show()
    app.processEvents()
    row = dict(title="Moon", anilist_id=1, description="The moon rises.")
    w._library_modern.set_sections({"Watching":[row]})
    store = PrivateStore(w.controller.private_path, "Alice")
    for i in range(9):
        remember_search(store, f"Sun {i}")
    assert len(recent_searches(store)) == 6
    field = w._topbar.search
    panel = field.panel
    field.focus_search()
    wait(panel.workspace_task)
    panel.trending_loaded(panel.session, {"entries":[dict(title="Sky", anilist_id=2)]})
    assert any(e.get("search_source") == "Trending on AniList" for e in panel.local)
    field.setText("moo")
    panel.receive(panel.generation, {"entries":[]})
    field.setText("mo")
    field.setText("moo")
    assert not panel.timer.isActive()
    app.processEvents()
    view = panel.results
    pos = view.visualItemRect(view.item(0)).center()
    QTest.mouseMove(view.viewport(), pos)
    panel.preview.hover(view.model().index(0,0))
    panel.preview.present()
    assert panel.preview.isVisible() and panel.preview.summary.text()=="The moon rises." and field.hasFocus()
    QTest.keyClick(field, Qt.Key_Return)
    wait(panel.history_task)
    assert recent_searches(store)[0] == "moo" and not panel.preview.isVisible()
    assert not recent_searches(PrivateStore(w.controller.private_path, "Bob"))
    field.focus_search()
    wait(panel.workspace_task)
    panel.activate(view.item(0))
    assert field.text()=="moo"
    field.clear()
    panel.clear_history.click()
    wait(panel.history_task)
    assert not recent_searches(store)
    w.controller.set_incognito(True)
    assert not panel.isVisible() and not panel.catalogue_cache
    field.focus_search()
    field.setText("moon")
    panel.activate_current()
    wait(panel.history_task)
    assert not recent_searches(store)
