import base64
import hashlib
import json
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QFileDialog, QPushButton, QWidget

from src.config import ConfigManager
from src.core import creative, dashboard
from src.ui import creative as library
from src.ui.bridge import UiBridge
from src.ui.theme_art import PALETTES, theme_definition


def package(kind, identity=None):
    return next(p for p in creative.builtins() if p["kind"] == kind and (identity is None or p["id"] == identity))


def digest(item):
    return hashlib.sha256(creative.encode(item)).hexdigest()


@pytest.fixture
def owner(tmp_path):
    window = QWidget()
    window.cfg = ConfigManager(tmp_path / "config.json")
    window.controller = SimpleNamespace(active_anilist_account="Alice", _account_generation=0,
                                        private_path=tmp_path / "private.sqlite3")
    window._applied_theme = "dark"
    window.bridge = UiBridge()
    library.account_changed(window)
    yield window
    window.deleteLater()


def test_catalogue_is_complete_fresh_and_deterministic():
    items = creative.builtins()
    assert {p["data"]["base"] for p in items if p["kind"] == "theme"} == PALETTES.keys()
    assert {p["id"] for p in items if p["kind"] == "layout"} == dashboard.PRESETS.keys()
    assert len({(p["kind"], p["id"]) for p in items}) == len(items)
    for p in items:
        assert p["publisher"] == "stxrqzy"
        raw = creative.encode(p)
        assert creative.decode(raw) == p
        assert creative.encode(dict(reversed(list(p.items())))) == raw
    package("preset")["data"]["profiles"]["watching"]["details"] = "mutated"
    assert items == creative.builtins()


@pytest.mark.parametrize("field,bad", [
    ("schema", True), ("schema", 2), ("version", "1.2"), ("version", "1.1.0-beta"),
    ("id", "a" * 58), ("id", "../x"), ("id", "ünicode"), ("id", "bad--id"),
    ("publisher", "Stxrqzy"), ("publisher", ""), ("kind", "extension"),
    ("name", "<img src='file:///secret'>"), ("description", "\u202eunsafe"),
    ("script", "execute()"),
])
def test_reject_invalid_manifest(field, bad):
    p = package("theme")
    p[field] = bad
    with pytest.raises(ValueError):
        creative.decode(json.dumps(p).encode())


def test_reject_ambiguous_json_and_invalid_content():
    raw = creative.encode(package("theme"))
    for invalid in (b'{"schema":1,' + raw[1:], raw.decode().encode("utf-16"),
                    b" " * creative.MAX_FILE + raw, b"[" * 2000, b'{"schema":NaN}'):
        with pytest.raises(ValueError):
            creative.decode(invalid)
    for kind, changes in [
        ("theme", {"images": {"top_banner": base64.b64encode(b"<svg/>").decode()}}),
        ("theme", {"images": {"../sidebar": "AAAA"}}), ("theme", {"base": []}),
        ("theme", {"accent": "#123456; color:red"}), ("theme", {"top_banner": "C:/private.png"}),
        ("theme", {"colors": {"text": "red; background:url(file:///private)"}}),
        ("theme", {"colors": {"unknown": "#abcdef"}}),
        ("theme", {"transparency": {"sidebar": 101}}),
        ("theme", {"transparency": {"panels": True}}),
        ("layout", {"order": ["hero"]}), ("layout", {"hidden": ["guides"]}),
        ("layout", {"pinned": ["queue", "queue"]}), ("layout", {"sizes": {"hero": "giant"}}),
        ("layout", {"densities": {"hero": []}}), ("preset", {"enabled": 1}),
        ("preset", {"timing": "custom"}), ("preset", {"profiles": {}}),
        ("preset", {"artwork": {"42": "https://user:pass@example.org/image.png"}}),
        ("preset", {"artwork": {"42": "https://127.0.0.1/a"}}),
        ("preset", {"artwork": {"42": "https://example.com/a?token=secret"}}),
        ("preset", {"artwork": {"42": "file:///private.png"}}),
    ]:
        p = package(kind)
        p["data"].update(changes)
        with pytest.raises(ValueError):
            creative.decode(json.dumps(p).encode())
    p = package("preset")
    p["data"]["profiles"]["paused"]["state"] = "{title.__class__}"
    with pytest.raises(ValueError):
        creative.encode(p)


def test_theme_art_round_trip_exceeds_private_document_limit(owner, tmp_path):
    source = tmp_path / "private-original.png"
    image = QImage(520, 340, QImage.Format_RGB888)
    image.bits()[:] = hashlib.shake_256(b"noise").digest(image.sizeInBytes())
    assert image.save(str(source))
    owner.cfg.set(artwork_theme="custom:example", custom_themes={"custom:example": {
        "base": "Ocean Depths", "name": "Example", "top_banner": str(source), "sidebar": str(source)}})
    p = dict(package("theme"), publisher="local", id="local-ocean", data=library._current(owner, "theme"))
    raw = creative.encode(p)
    assert len(raw) > 512_000 and b"private-original" not in raw
    source.unlink()
    library.install(owner, p, digest(p))
    library.apply(owner, "theme", p["id"])
    saved = theme_definition(owner.cfg.data)
    for role in ("sidebar", "top_banner"):
        assert QImage(saved[role]).pixelColor(125, 75) == image.pixelColor(125, 75)


def test_custom_colors_and_transparency_render_and_export(owner):
    from src.ui.sidebar import colors
    from src.ui.theme_art import atmospheric_qss
    from src.ui.v3_widgets import illustrated_surface
    item = package("theme")
    item["data"].update(colors={"background": "#123456", "surface": "#334455", "text": "#ffcc33",
                                "muted": "#ccbbdd", "border": "#888888"},
                        transparency={"panels": 50, "top_banner": 100, "sidebar": 0})
    library.install(owner, item, digest(item))
    library.apply(owner, "theme", item["id"])
    cfg = owner.cfg.data
    definition = theme_definition(cfg)
    assert library._current(owner, "theme") == item["data"]
    dialog = library.LibraryDialog(owner, "theme")
    assert dialog.image.pixmap().toImage().pixelColor(130, 35) == QColor("#123456")
    dialog.deleteLater()
    assert colors(owner)["text"] == QColor("#ffcc33")
    assert "rgba(51,68,85,128)" in atmospheric_qss("dark", cfg.accent, definition)
    art = QPixmap(80, 80)
    art.fill(QColor("#ffffff"))
    def pixel(sidebar):
        pm = illustrated_surface(QSize(80, 80), 1, cfg.artwork_theme, cfg.accent, "dark", art, sidebar, definition)
        return pm.toImage().pixelColor(60, 60)
    assert pixel(False) == QColor("#123456")
    assert pixel(True) != pixel(False)


def test_editor_drafts_and_live_account_switch(tmp_path, monkeypatch):
    from src.core.controller import Controller
    from src.ui.app import MainWindow
    from src.ui.dashboard import DashboardEditor
    from src.ui.presence_designer import PresenceDesigner
    from src.ui.theme_editor import ThemeEditor
    monkeypatch.setattr("src.core.controller.APP_DIR", tmp_path)
    monkeypatch.setattr("src.ui.app.APP_DIR", tmp_path)
    monkeypatch.setattr(MainWindow, "_build_tray", lambda self: None)
    for method in ("refresh_library", "refresh_calendar", "fetch_account_avatar"):
        monkeypatch.setattr(Controller, method, lambda *args, **kwargs: None)
    cfg = ConfigManager(tmp_path / "config.json")
    cfg.set(auto_check_updates=False, chrome_auto_launch=False, smooth_animations=False)
    bridge = UiBridge()
    controller = Controller(cfg, bridge)
    window = MainWindow(cfg, bridge, controller)
    try:
        theme = package("theme")
        theme["data"]["colors"] = {"background": "#122544"}
        layout = package("layout", "minimal")
        preset = package("preset", "quiet-mode")
        for p in (theme, layout, preset):
            library.install(window, p, digest(p))
        combo = window._theme_settings.combo
        combo.setCurrentIndex(combo.findData("installed:" + theme["id"]))
        assert theme_definition(cfg.data)["colors"] == theme["data"]["colors"]
        editor = ThemeEditor(window)
        designer = PresenceDesigner(window)
        designer.presets.setCurrentIndex(designer.presets.findData(preset["id"]))
        designer.load_preset()
        assert designer.draft == preset["data"] and not cfg.data.presence_design
        designer.save()
        view = DashboardEditor(window)
        view.presets.setCurrentIndex(view.presets.findData(layout["id"]))
        view.apply_preset()
        assert view.profile == dashboard.validate_layout(layout["data"]) != dashboard.layout_for(cfg, "")
        view.save()
        controller.switch_anilist_account("Bob")
        assert not cfg.data.presence_design and not cfg.data.custom_themes
        assert not library.list_installed(window)
        assert combo.findData("installed:" + theme["id"]) == -1
        editor.save()
        designer.save()
        assert not cfg.data.presence_design and not cfg.data.custom_themes
        controller.switch_anilist_account("")
        assert cfg.data.presence_design == preset["data"]
        assert dashboard.layout_for(cfg, "") == dashboard.validate_layout(layout["data"])
        assert theme_definition(cfg.data)["colors"] == theme["data"]["colors"]
    finally:
        window._quitting = True
        window.close()
        window.deleteLater()


def test_designer_inserts_at_selection_previews_draft_and_guards_invalid_profiles(owner):
    from src.ui.presence_designer import PresenceDesigner
    from src.core.presence import TOKENS
    owner._library_modern = SimpleNamespace(entries=[])
    owner._current_payload = {}
    editor = PresenceDesigner(owner)
    assert "Showing sample" in editor.preview_info.text()
    assert not editor.enabled.isChecked()
    insert = next(button for button in editor.findChildren(QPushButton)
                  if button.accessibleName() == "Insert placeholder in title line")
    actions = {a.data(): a for a in insert.menu().actions()}
    assert set(actions) == {"{" + token + "}" for token in TOKENS}
    editor.details.setText("On replace · {title}")
    editor.details.setSelection(3, 7)
    actions["{site}"].trigger()
    assert editor.details.text() == "On {site} · {title}"
    assert editor.preview.payload["details"].startswith("On Streaming site · ")
    assert not owner.cfg.data.presence_design
    editor.enabled.setChecked(True)
    editor.save()
    saved = owner.cfg.data.presence_design
    editor.mode.setCurrentIndex(editor.mode.findData("paused"))
    editor.state.setText("{unknown}")
    assert not editor.apply_button.isEnabled() and "Paused · Status line" in editor.validation.text()
    editor.mode.setCurrentIndex(0)
    editor.details.setText("a" * 129)
    assert "Title 128/128" in editor.preview_info.text()
    editor.save()
    assert owner.cfg.data.presence_design == saved
    editor.revert()
    assert editor.apply_button.isEnabled() and not editor.validation.text()
    assert editor.details.text() == "On {site} · {title}"
    editor.close()
    editor.deleteLater()


def test_designer_upgrades_only_editable_copies_and_keeps_custom_preset_bytes(owner):
    from src.ui.presence_designer import PresenceDesigner
    preset = dict(package("preset", "classic"), id="custom-old", publisher="local")
    lines = preset["data"]["profiles"]
    lines["watching"]["state"] = "{episode} · {arc_name} · Arc {arc_episode}/{arc_total}"
    lines["rewatching"]["details"] = "{site} · {arc_progress}%"
    raw = creative.encode(preset)
    assert creative.encode(creative.decode(raw)) == raw
    library.install(owner, preset, digest(preset))
    owner.cfg.set(presence_design=preset["data"])
    owner._library_modern = SimpleNamespace(entries=[])
    owner._current_payload = {"title": "Example", "anilist_id": 1, "episode": 2}
    owner.controller.presence_context = lambda _: {"progress": 1}
    editor = PresenceDesigner(owner)
    assert editor.presets.findData(":arc-tracker") < 0
    assert editor.state.text() == "{episode}"
    assert editor.preview.payload["state"] == "Episode 2"
    assert owner.cfg.data.presence_design == preset["data"]
    editor.presets.setCurrentIndex(editor.presets.findData("custom-old"))
    editor.load_preset()
    editor.save()
    assert owner.cfg.data.presence_design["profiles"]["rewatching"]["details"] == "{site}"
    assert creative.encode(library.installed_package(owner, "preset", "custom-old")) == raw
    editor.close()
    editor.deleteLater()


def test_retired_sections_are_only_kept_for_portable_compatibility(owner):
    raw = package("layout", "balanced")
    retired = {"journals", "bookmarks"}
    assert retired.issubset(raw["data"]["order"])
    assert retired.issubset(raw["data"]["hidden"])
    old = raw["data"]
    old.update(hidden=[], pinned=["bookmarks"], densities={"journals": "compact"})
    assert creative.decode(creative.encode(raw)) == raw
    dashboard.save_layout(owner.cfg, "Alice", old)
    layout = dashboard.layout_for(owner.cfg, "Alice")
    assert all(not retired.intersection(field) for field in layout.values())
    exported = library._current(owner, "layout")
    assert retired.issubset(exported["hidden"])
    assert creative.encode(dict(raw, data=exported))
    assert all(p["id"] not in creative.RETIRED_PRESETS for p in creative.builtins())


def test_install_update_apply_switch_and_remove(owner):
    theme = package("theme")
    theme["name"] = "Custom"
    preset = package("preset", "classic")
    preset["data"]["artwork"]["123"] = "https://images.example.com/custom.jpg"
    layout = package("layout", "minimal")
    layout["data"].update(pinned=["queue"], sizes={"hero": "large"}, densities={"queue": "compact"})
    for p in (theme, preset, layout):
        library.install(owner, p, digest(p))
    assert owner.cfg.data.presence_design == {} and owner.cfg.data.custom_themes == {}
    for p in (theme, preset, layout):
        library.apply(owner, p["kind"], p["id"])
    old = owner.cfg.data.presence_design
    assert old == preset["data"]
    assert dashboard.layout_for(owner.cfg, "Alice") == dashboard.validate_layout(layout["data"])
    updated = dict(preset, version="1.1.0", data=dict(old, timing="hidden"))
    with pytest.raises(ValueError):
        library.install(owner, updated, digest(preset))
    library.install(owner, updated, digest(updated))
    assert len(library.list_installed(owner)) == 3
    assert {"kind": "preset", "id": preset["id"], "version": "1.1.0",
            "digest": digest(updated)} in library.list_installed(owner)
    assert owner.cfg.data.presence_design == old
    owner.controller.active_anilist_account = "Bob"
    library.account_changed(owner)
    assert library.list_installed(owner) == []
    assert owner.cfg.data.presence_design == {} and owner.cfg.data.custom_themes == {}
    assert dashboard.layout_for(owner.cfg, "Bob") == dashboard.preset()
    with pytest.raises(ValueError):
        library.apply(owner, "theme", theme["id"])
    library.uninstall(owner, "theme", theme["id"])
    owner.cfg.set(accent="#333333")
    owner.controller.active_anilist_account = "ALICE"
    library.account_changed(owner)
    assert owner.cfg.data.presence_design == old
    assert theme_definition(owner.cfg.data)["name"] == "Custom"
    assert dashboard.layout_for(owner.cfg, "ALICE") == dashboard.validate_layout(layout["data"])
    library.apply(owner, "preset", preset["id"])
    assert owner.cfg.data.presence_design == updated["data"]
    library.uninstall(owner, "preset", preset["id"])
    assert len(library.list_installed(owner)) == 2
    assert owner.cfg.data.presence_design == updated["data"]
    owner.cfg = ConfigManager(owner.cfg.path)
    del owner._creative_store
    library.account_changed(owner)
    assert owner.cfg.data.presence_design == updated["data"]
    owner.controller.active_anilist_account = "Bob"
    library.account_changed(owner)
    assert owner.cfg.data.accent == "#333333"


def test_settings_paths_import_export_and_update(owner, tmp_path, monkeypatch):
    calls = []
    owner.marketplace = SimpleNamespace(import_file=lambda: calls.append("verified"), request=calls.append)
    monkeypatch.setattr(library.webbrowser, "open", calls.append)
    settings = library.CreativeSettings(owner)
    for button in settings.findChildren(QPushButton):
        if button.text() == "Browse Marketplace":
            button.click()
    assert calls == ["https://anipresence-marketplace.tnahexy.workers.dev/#/" + route
                     for route in ("themes", "presets", "layouts")]
    p = package("preset")
    library.install(owner, p, digest(p))
    dialog = library.LibraryDialog(owner, "preset")
    dialog.update_package.click()
    assert calls[-1] == "anipresence://install/preset/classic"
    dialog.deleteLater()
    dialog = library.LibraryDialog(owner, "preset")
    path = tmp_path / "draft.apcontent"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    dialog.export_file()
    assert path.read_bytes() == creative.encode(p)
    dialog.import_local()
    assert "Import verified" in dialog.notice.text()
    local = dict(p, publisher="local", id="local-new")
    path.write_bytes(creative.encode(local))
    dialog.import_local()
    assert dialog.choice.currentData() == "local-new"
    assert not dialog.update_package.isEnabled()
    dialog.verified()
    assert calls[-1] == "verified"
    owner.controller.active_anilist_account = "Bob"
    owner.controller._account_generation += 1
    owner.bridge.recent.emit([])
    dialog.activate()
    assert owner.cfg.data.presence_design == {}
    dialog.deleteLater()
    settings.deleteLater()
