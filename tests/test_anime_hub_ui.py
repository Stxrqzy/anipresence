from test_ui_effects import make_window
from test_extension_studio import wait
from src.core.private_store import PrivateStore
from src.core.timeline import Timeline
from src.core.media import MediaKey
from src.ui.timeline import TimelineDialog
from src.ui.anime_hub import AnimeHub


def test_timeline_rewatch_reactions_and_universe_account_boundary(make_window):
    app, owner = make_window(ui_layout="cinema", anilist_username="Alice", smooth_animations=False)
    ctrl = owner.controller
    service = Timeline(PrivateStore(ctrl.private_path, "Alice"))
    media = MediaKey("ANIME", 1)
    entry = {"title": "Example", "anilist_id": 1, "episode": 1, "genres": ["Comedy"]}
    owner._library_modern.set_sections({"Watching": [entry, dict(entry, title="Second", anilist_id=2)]})
    service.record(media, "1", 100, (0, 10, 10))
    dialog = TimelineDialog(owner, entry, [{"id": "arc-1"}])
    dialog.show(); wait(dialog.task)
    assert "10.0%" in dialog.info.text() and dialog.rows.count() == 2
    dialog.favorite.setChecked(True); dialog.save.click(); wait(dialog.task)
    assert service.reaction(media, "episode", "1")["body"]["favorite"]
    dialog.target.setCurrentIndex(1); wait(dialog.task)
    dialog.rated.setChecked(True); dialog.rating.setValue(8); dialog.save.click(); wait(dialog.task)
    assert service.reaction(media, "arc", "arc-1")["body"]["rating"] == 8
    dialog.start.click(); wait(dialog.task)
    assert dialog.cycles.count() == 2 and dialog.rows.count() == 0
    dialog.cycles.setCurrentIndex(0); dialog.load.click(); wait(dialog.task)
    assert dialog.rows.count() == 2
    dialog.select.click(); wait(dialog.task)
    assert service.cycles(media)["current"] == "first"
    dialog.reject(); dialog.deleteLater()
    hub = AnimeHub(owner)
    hub.show(); wait(hub.task)
    assert hub.results.count() == 1
    hub.activate()
    assert hub.results.count() == 3
    hub.page.setCurrentText("Ratings & favorites")
    assert hub.results.count() == 2
    hub.page.setCurrentText("Achievements")
    hub.achievements.setChecked(True); wait(hub.task)
    assert hub.results.count() == 4
    ctrl.switch_anilist_account("Bob"); app.processEvents()
    assert not hub.isVisible()
    hub.deleteLater()
