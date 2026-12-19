from test_ui_effects import make_window
from test_extension_studio import wait
from src.core.private_store import PrivateStore
from src.core.timeline import Timeline
from src.core.media import MediaKey
from src.ui.anime_hub import AnimeHub
from src.ui.quick_search import QuickSearch


def test_universe_achievements_and_account_boundary(make_window):
    app, owner = make_window(ui_layout="cinema", anilist_username="Alice", smooth_animations=False)
    ctrl = owner.controller
    service = Timeline(PrivateStore(ctrl.private_path, "Alice"))
    media = MediaKey("ANIME", 1)
    entry = {"title": "Example", "anilist_id": 1, "episode": 1, "genres": ["Comedy"]}
    owner._library_modern.set_sections({"Watching": [entry, dict(entry, title="Second", anilist_id=2)]})
    service.record(media, "1", 10, (0, 10, 10))
    service.start_cycle(media)
    service.record(media, "1", 10, (0, 10, 10))
    hub = AnimeHub(owner)
    hub.show(); wait(hub.task)
    assert hub.results.count() == 1
    hub.activate()
    assert hub.results.count() == 3
    assert hub.page.findText("Ratings & favorites") == -1
    hub.page.setCurrentText("Achievements")
    hub.achievements.setChecked(True); wait(hub.task)
    assert hub.results.count() == 4
    assert "2 / 1" in hub.results.item(0).text()
    ctrl.switch_anilist_account("Bob"); app.processEvents()
    assert not hub.isVisible()
    hub.deleteLater()


def test_palette_ignores_retired_commands_and_keeps_old_scopes_local(make_window, monkeypatch):
    _, owner = make_window(anilist_username="Alice", smooth_animations=False)
    store = PrivateStore(owner.controller.private_path, "Alice")
    retired = {"bookmarks", "bookmark_current", "hub:Ratings & favorites"}
    store.put("workspace", "palette", {"commands": sorted(retired)})
    palette = QuickSearch(owner)
    palette.present(); wait(palette.workspace_task)
    palette.search.setText(">")
    commands = {row["command"] for row in palette.local}
    assert commands.isdisjoint(retired)
    assert {"queue", "collections", "hub:Soundtracks", "hub:Achievements"} <= commands
    requested = []
    monkeypatch.setattr(palette.task, "submit", lambda *args: requested.append(args))
    for query in ("@journals secret", "@bookmarks secret"):
        palette.search.setText(query)
        assert not palette.timer.isActive() and not palette.results.count()
        palette.request()
    assert not requested
    palette.search.setText("title")
    assert palette.timer.isActive()
    palette.reject(); palette.deleteLater()
