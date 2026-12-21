"""Check an extracted installer/bundle and launch it with disposable app data.

Requires the existing PyInstaller build dependency. On Windows, verifies migrated
startup and orderly shutdown. Does not run the installer or alter installation
registration. Pass an empty --output folder for the verification artifacts.
"""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sqlite3
from contextlib import closing
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import __version__


def verify_files(folder):
    from PyInstaller.archive.readers import CArchiveReader

    executable = folder / "AniPresence.exe"
    assert executable.is_file(), "Missing application executable"
    forbidden = {"settings.json", "config.json", "private.sqlite3", ".dev.vars"}
    assert not [p for p in folder.rglob("*") if p.is_file() and p.name in forbidden], "Runtime data in package"
    for extension in (folder / "_internal" / "extension", folder / "extension"):
        if extension == folder / "extension" and not extension.exists():
            continue  # PyInstaller-only bundles have just the internal copy.
        for source in (ROOT / "browser-extension").iterdir():
            if source.is_file() and source.name != "settings.json":
                assert (extension / source.name).read_bytes() == source.read_bytes(), f"Extension mismatch: {source.name}"
    archive = CArchiveReader(str(executable)).open_embedded_archive("PYZ.pyz")
    expected = {
        "src.credentials", "src.core.anime_sync", "src.core.organization", "src.core.collections",
        "src.core.dashboard", "src.core.workspace", "src.core.library_editor", "src.core.notifications",
        "src.core.palette", "src.core.bookmarks", "src.core.spoilers", "src.core.player_commands",
        "src.core.backup", "src.core.rewind", "src.ui.organization", "src.ui.library_editor",
        "src.ui.home_sections", "src.ui.notifications", "src.ui.mini_companion",
        "src.ui.backup", "src.ui.rewind", "src.ui.notification_service",
        "src.anime.music", "src.anime.people",
        "src.anime.skip", "src.anime.smart_search", "src.browser.sites",
        "src.core.migrations.legacy_evidence", "src.core.migrations.legacy_guides", "src.core.insights",
        "src.core.media", "src.core.overlay", "src.core.private_store", "src.core.backup_schema",
        "src.core.migrations.backup_v1", "src.core.migrations.backup_v2", "src.core.migrations.backup_file",
        "src.core.migrations.startup", "src.core.migrations.reading_v1", "src.core.migrations.preferences_v1",
        "src.ui.controller_navigation", "src.core.migrations.native_v400",
        "src.anime.recommendation_engine", "src.ui.ai_settings", "src.ui.tray_panel",
        "src.ui.extension_catalogue", "src.ui.extension_details", "src.ui.community", "anipresence_sdk.community",
        "src.ui.dashboard", "src.ui.dialogs", "src.ui.experience", "src.ui.sidebar", "src.ui.account_transition",
        "src.ui.insights", "src.ui.music",
        "src.ui.smart_search", "src.ui.theme_portable", "sqlite3",
        "src.core.privacy", "src.ui.shortcuts", "src.core.integrations",
        "src.ui.incognito", "src.ui.trailer", "src.ui.marketplace", "src.ui.touch",
        "src.anime.details", "src.ui.details", "src.ui.cinema_details",
        "src.core.extension_registry", "src.core.extension_developer", "src.core.extension_updates",
        "src.browser.official", "src.core.anime_hub", "src.core.continuity", "src.core.timeline",
        "src.core.local_players", "src.ui.anime_hub", "src.ui.cinema_cast", "src.ui.extension_studio",
        "anipresence_sdk.__main__", "anipresence_sdk.packages", "anipresence_sdk.runtime",
        "anipresence_sdk.snapshots", "anipresence_sdk.templates", "anipresence_sdk.trust",
        "anipresence_sdk.validation", "anipresence_sdk.testing", "anipresence_sdk.submission",
        "jsonschema", "jsonschema_specifications", "cryptography", "regex", "bs4",
    }
    ecosystem = {"src.ui.assistant", "src.anime.assistant", "src.anime.assistant_history",
                 "src.ui.assistant_widgets", "src.ui.details_widgets", "src.ui.details_episodes",
                 "src.ui.cinema_cast", "src.anime.people", "src.ui.library", "src.ui.companion",
                 "src.browser.episode_health", "src.core.episode_health", "src.core.diagnostics",
                 "src.ui.browser_connection", "src.ui.diagnostics", "src.ui.onboarding",
                 "src.ui.cinema", "src.ui.topbar", "src.ui.frost", "src.ui.experience",
                 "src.ui.effects", "src.ui.settings", "src.ui.dashboard", "src.ui.home_sections",
                 "src.ui.modern", "src.ui.theme_art", "src.ui.dialogs", "src.ui.cinema_stats", "src.ui.v3_pages",
                 "src.discord.rpc", "src.discord.connection", "src.discord.vencord",
                 "src.ui.instance", "src.ui.marketplace_install", "src.core.marketplace",
                 "src.ui.creative", "src.core.creative", "src.ui.extension_health",
                 "src.ui.extension_builder", "anipresence_sdk.builder", "src.core.migrations.custom_sites"}
    ecosystem.update({"src.ui.featured", "src.ui.overview_rows", "src.ui.notification_report",
                      "src.ui.poster_preview", "src.core.weekly_report", "src.ui.mini_companion",
                      "src.ui.theme_editor", "src.ui.quick_search", "src.ui.notification_service",
                      "src.ui.theme_portable", "src.ui.notifications", "src.core.notifications",
                      "src.core.dashboard", "src.core.backup", "src.core.backup_schema",
                      "src.core.migrations.backup_v1", "src.core.migrations.documents_v1"})
    ecosystem.update({"src.logo", "src.core.palette", "src.ui.airing", "src.ui.cinema",
                      "src.ui.cinema_stats", "src.ui.continue_watching", "src.ui.library",
                      "src.ui.splash", "src.ui.topbar", "src.ui.touch"})
    ecosystem.update({"src.ui.banner_playback", "src.ui.banner_settings", "src.ui.motion", "src.ui.search_preview"})
    ecosystem.update({"src.theme", "src.ui.appearance", "src.ui.wallpaper", "src.ui.scrolling", "src.ui.image_cache"})
    ecosystem.update({"src.ui.companion", "src.ui.polish"})
    ecosystem.update({"src.anime.mal", "src.core.mal_sync", "src.ui.mal", "src.anime.oauth",
                      "src.credentials", "src.ui.bridge"})
    ecosystem.update({"src.anime.tmdb_seasons", "src.core.activity_stats", "src.core.history",
                      "src.core.media_identity", "src.core.watchlog"})
    for plugin in ("qgif.dll", "qwebp.dll"):
        assert (folder / "_internal" / "PySide6" / "plugins" / "imageformats" / plugin).is_file()
    expected.update(ecosystem)
    assert expected <= set(archive.toc), f"Missing frozen modules: {expected-set(archive.toc)}"
    removed = {"src.core.guides", "src.ui.guides", "src.core.evidence", "src.ui.evidence",
               "src.ui.arcs", "src.anime.tmdb_arcs", "src.core.arcs",
               "src.ui.timeline", "src.ui.franchise", "src.ui.spoilers", "src.ui.bookmarks", "src.ui.journal",
               "src.anime.reading", "src.browser.readers", "src.core.reading", "src.core.reading_session",
               "src.core.reading_tracker", "src.ui.reading"}
    assert not removed & set(archive.toc), "Removed feature in package"
    assert not {"numpy", "h2"} & set(archive.toc), "Unused optional modules in package"
    assert __version__ in archive.extract("src").co_consts, "Frozen version mismatch"
    for module in (*ecosystem, "src.anime.details", "src.ui.details", "src.ui.cinema_details", "src.ui.trailer",
                   "src.ui.ai_settings", "src.ui.tray_panel", "src.anime.recommendation_engine",
                   "src.ui.browse", "src.anime.taste", "src.anime.browse", "src.anime.anilist",
                   "src.ui.shortcuts", "src.anime.tmdb", "src.anime.music", "src.anime.skip",
                   "src.ui.polish", "src.core.artwork",
                   "src.core.presence", "src.core.spoilers", "src.core.controller", "src.config",
                   "src.ui.presence_designer", "src.ui.app", "src.core.timeline", "src.core.integrations",
                   "src.core.extension_registry", "src.ui.marketplace", "src.ui.extension_studio",
                   "src.core.migrations.reading_v1", "anipresence_sdk.runtime", "src.ui.extension_catalogue",
                   "src.ui.community", "anipresence_sdk.community", "anipresence_sdk.trust",
                   "src.ui.extension_details", "src.core.migrations.native_v400", "src.browser.detectors",
                   "src.browser.official", "src.browser.extension", "src.browser.sites"):
        frozen = archive.extract(module)
        source = (ROOT / (module.replace(".", "/") + ".py")).read_text(encoding="utf-8")
        assert frozen == compile(source, frozen.co_filename, "exec"), f"Frozen details code mismatch: {module}"
    assert not (folder / "_internal/assets/arcs.json").exists(), "Legacy bundled arc source in package"
    assert not (folder / "_internal/assets/integrations/webtoon-1.0.0.json").exists()
    assert list((folder / "_internal/jsonschema_specifications/schemas").rglob("metaschema.json")), "Missing JSON Schema data"
    from src.browser.official import packages
    icons = folder / "_internal/assets/integrations/icons"
    from src.core.extension_registry import sources, validate_sources
    from anipresence_sdk.community import STABLE
    roots = validate_sources(json.loads((icons.parent / "trust.json").read_bytes()))
    assert roots == sources() and roots["community-stable"]["url"] == STABLE
    assert roots["community-stable"]["download_domains"] == ["stxrqzy.github.io"]
    assert set(roots["community-stable"]["keys"]) == {"anipresence-registry-v1"}
    assert {p.stem for p in icons.glob("*.svg")} == set(packages()) | {"retrocrush-episodes"}
    assert list((folder / "_internal").rglob("qsvg.dll")), "Missing SVG support"
    for file in ("QtWebView.pyd", "Qt6WebView.dll", "plugins/webview/qtwebview_webview2.dll"):
        assert (folder / "_internal/PySide6" / file).is_file(), f"Missing trailer dependency: {file}"
    for relative in ("assets/integrations/LICENSE.txt", "docs/sdk/1.0.0/README.md",
                     *[str(p.relative_to(ROOT)) for p in (ROOT / "assets/integrations/icons").glob("*.svg")],
                     *[str(p.relative_to(ROOT)) for p in (ROOT / "anipresence_sdk/schemas").glob("*.json")],
                     *[str(p.relative_to(ROOT)) for p in (ROOT / "assets/integrations").glob("*.json")]):
        assert (folder / "_internal" / relative).read_bytes() == (ROOT / relative).read_bytes(), f"Data mismatch: {relative}"
    return {"version": __version__, "registry": STABLE, "frozen_modules": len(expected), "extension_icons": len(list(icons.glob("*.svg"))),
            "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest()}


def compare_installer(folder, bundle):
    """Verify every distributed application file against the build before launching it."""
    import filecmp

    expected = {p.relative_to(bundle): p for p in bundle.rglob("*") if p.is_file()}
    expected[Path("anipresence-orbit.ico")] = ROOT / "assets/logo.ico"
    expected.update({Path("extension") / p.name: p for p in (ROOT / "browser-extension").iterdir()
                     if p.is_file() and p.name != "settings.json"})
    extracted = {p.relative_to(folder) for p in folder.rglob("*") if p.is_file()}
    assert extracted == set(expected), f"Unexpected installer file set: {extracted ^ set(expected)}"
    for name, source in expected.items():
        assert filecmp.cmp(source, folder / name, shallow=False), f"Installer payload mismatch: {name}"
    return len(expected)


def launch(folder, output, layout, tab, *, upgrade=False):
    profile = output / (layout+"-upgrade" if upgrade else layout)
    profile.mkdir()
    data = profile / "AniPresence"
    data.mkdir()
    config = data / "config.json"
    if upgrade:
        sys.path.insert(0, str(ROOT / "tests"))
        from legacy_data import LegacyStore, add_session
        store = LegacyStore(data / "private.sqlite3", "Alice")
        store.put("reading", "anilist:MANGA:1", {"chapter": "12.50"},
                  enqueue={"media": "anilist:MANGA:1", "changes": {"remove": True}})
        store.put("journal", "anilist:ANIME:1:2", {"media": "anilist:ANIME:1", "note": "Preserved"})
        add_session(store)
    config.write_text(json.dumps({
        "onboarding_complete": True, "start_windows": False, "chrome_auto_launch": False,
        "detection_enabled": False, "extension_enabled": False, "rpc_enabled": False,
        "auto_check_updates": False, "minimize_to_tray": False, "smooth_animations": False,
        "hotkey_toggle": "", "hotkey_pause": "", "hotkey_clear": "", "hotkey_next": "", "hotkey_bookmark": "", "hotkey_incognito": "",
        "ui_layout": layout, "current_tab": tab, "navigation_version": 2 if upgrade else 3,
        "navigation_layout": "top" if layout == "modern" else "sidebar",
        **({"reading_measurement_enabled": True, "dashboard_order": ["hero", "reading", "watching"]} if upgrade else {}),
    }), encoding="utf-8")
    startup = run_application(folder, profile, __version__)
    settings = json.loads(config.read_text(encoding="utf-8"))
    assert settings["ui_layout"] == "cinema" and "reading_measurement_enabled" not in settings
    assert settings["update_feed_url"] == "https://api.github.com/repos/Stxrqzy/anipresence/releases/latest"
    assert settings["navigation_version"] == 3 and settings["current_tab"] == (0 if upgrade and tab == 7 else tab)
    assert settings["navigation_layout"] == ("top" if layout == "modern" else "sidebar")
    layout_settings = settings["dashboard_layouts"]["local"]
    discovery = {"recommendations", "trending"}
    assert discovery <= set(layout_settings["order"])
    if upgrade:
        assert discovery <= set(layout_settings["hidden"]), "Legacy dashboard enabled new online rows"
    else:
        assert discovery.isdisjoint(layout_settings["hidden"]), "New dashboard missing discovery rows"
    with closing(sqlite3.connect(data / "private.sqlite3")) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='reading_sessions'").fetchone()
        if upgrade:
            assert not db.execute("SELECT 1 FROM documents WHERE collection='reading'").fetchone()
            assert not db.execute("SELECT 1 FROM outbox").fetchone()
            assert json.loads(db.execute("SELECT body FROM documents WHERE collection='journal'").fetchone()[0])["note"] == "Preserved"
            assert (data / "legacy/preferences-v1.json").is_file()
            from src.core.migrations.reading_v1 import recover_legacy
            recovered = profile / "recovered.sqlite3"
            recover_legacy(data / "private.sqlite3", data / "legacy/reading-v1.sqlite3", recovered)
            with closing(sqlite3.connect(recovered)) as restored:
                assert restored.execute("SELECT chapter FROM reading_sessions").fetchone()[0] == "12.50"
                assert restored.execute("SELECT count(*) FROM outbox").fetchone()[0] == 1
    return {"layout": layout, "tab": tab, "upgrade": upgrade, "visible_startup_seconds": startup, "exit_code": 0}


def run_application(folder, profile, version):
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    config = profile / "AniPresence/config.json"
    layout = profile.name
    env = dict(os.environ, APPDATA=str(profile), LOCALAPPDATA=str(profile))
    process = subprocess.Popen([str(folder / "AniPresence.exe"), "--config", str(config)],
                               cwd=folder, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    started = time.monotonic()
    handle = None
    try:
        while time.monotonic()-started < 35:
            assert process.poll() is None, f"{layout} exited during startup: {process.returncode}"
            matches = []
            @callback_type
            def visit(hwnd, _):
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value == process.pid and user32.IsWindowVisible(hwnd):
                    title = ctypes.create_unicode_buffer(256)
                    user32.GetWindowTextW(hwnd, title, len(title))
                    if title.value == f"AniPresence {version}":
                        matches.append(hwnd)
                return True
            user32.EnumWindows(visit, 0)
            if matches:
                handle = matches[0]
                break
            time.sleep(.1)
        assert handle, f"{layout} main window did not appear"
        startup = round(time.monotonic()-started, 2)
        assert user32.PostMessageW(handle, 0x0010, 0, 0), "Could not request orderly close"
        assert process.wait(timeout=20) == 0, f"{layout} shutdown failed"
        log = profile / "AniPresence" / "logs" / "anipresence.log"
        if log.exists():
            content = log.read_text(encoding="utf-8")
            assert "[ERROR]" not in content and "Traceback" not in content, f"Errors in {layout} log"
        return startup
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def check_previous_profile(previous, folder, output):
    """Use a real 3.6.2-generated profile and DPAPI credential, then restart 4.x."""
    from src.credentials import unseal, system_protector
    profile = output / "from-3.6.2"
    profile.mkdir()
    data = profile / "AniPresence"
    data.mkdir()
    config = data / "config.json"
    config.write_text(json.dumps({
        "onboarding_complete": True, "start_windows": False, "chrome_auto_launch": False,
        "detection_enabled": False, "extension_enabled": False, "rpc_enabled": False,
        "auto_check_updates": False, "minimize_to_tray": False, "smooth_animations": False,
        "ui_layout": "cinema", "navigation_version": 2, "current_tab": 7,
        "reading_measurement_enabled": True, "accent": "#9944dd",
    }), encoding="utf-8")
    old = run_application(previous, profile, "3.6.2")
    before = json.loads(config.read_text(encoding="utf-8"))
    token = unseal(before["protected_credentials"], system_protector())["extension_token"]
    assert token and before["reading_measurement_enabled"]
    database = data / "private.sqlite3"
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        db.execute("INSERT INTO reading_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   ("local", "legacy", "anilist:MANGA:1", "7.50", "", 1, 3, 2, 0, "measured", 1, 0))
        db.commit()
    upgrade = run_application(folder, profile, __version__)
    archive = data / "legacy/reading-v1.sqlite3"
    digest = hashlib.sha256(archive.read_bytes()).digest()
    restart = run_application(folder, profile, __version__)
    assert digest == hashlib.sha256(archive.read_bytes()).digest()
    after = json.loads(config.read_text(encoding="utf-8"))
    assert unseal(after["protected_credentials"], system_protector())["extension_token"] == token
    assert after["accent"] == before["accent"] and "reading_measurement_enabled" not in after
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='reading_sessions'").fetchone()
    from src.core.migrations.reading_v1 import recover_legacy
    recovered = profile / "recovered.sqlite3"
    recover_legacy(database, archive, recovered)
    with closing(sqlite3.connect(recovered)) as db:
        assert db.execute("SELECT chapter,statistics_visible FROM reading_sessions").fetchone() == ("7.50", 0)
    return {"previous": "3.6.2", "credential_preserved": True, "archive_unchanged": True,
            "visible_startup_seconds": [old, upgrade, restart]}


def check_extensions_profile(previous, folder, output):
    """Exercise a real 4.0.0 inventory and restart with disposable custom settings."""
    from src.browser.official import packages
    from src.core.migrations.native_v400 import historical
    profile = output / "from-4.0.0"
    data = profile / "AniPresence"
    data.mkdir(parents=True)
    config = data / "config.json"
    custom = [{"name": "My site", "host": "anime.example"}]
    config.write_text(json.dumps({
        "onboarding_complete": True, "start_windows": False, "chrome_auto_launch": False,
        "detection_enabled": False, "extension_enabled": False, "rpc_enabled": False,
        "auto_check_updates": False, "minimize_to_tray": False, "smooth_animations": False,
        "ui_layout": "cinema", "navigation_version": 2, "current_tab": 0, "custom_sites": custom,
    }), encoding="utf-8")
    old = run_application(previous, profile, "4.0.0")
    assert json.loads(config.read_bytes())["update_feed_url"].endswith("/anipresence-releases/releases/latest")
    database = data / "private.sqlite3"

    def inventory(db):
        return {identity: (revision, json.loads(body)) for identity, revision, body in db.execute(
            "SELECT identity, revision, body FROM documents WHERE collection='integrations'")}

    with closing(sqlite3.connect(database)) as db:
        before = inventory(db)
        assert len(before) == 22 and sum(historical(body["package"]) for _, body in before.values()) == 21
        disabled = dict(before["official-hulu"][1], enabled=False, settings={"preserved": True})
        db.execute("UPDATE documents SET body=? WHERE identity='official-hulu'", (json.dumps(disabled),))
        db.commit()
    upgrade = run_application(folder, profile, __version__)
    with closing(sqlite3.connect(database)) as db:
        after = inventory(db)
        from src.core.migrations.custom_sites import site_package
        assert set(after) == set(packages()) | {"retrocrush-episodes", site_package(custom[0])["id"]}
        for identity, package in packages().items():
            source = disabled if identity == "official-hulu" else before[identity][1]
            assert after[identity][1] == dict(source, package=package)
        assert after["retrocrush-episodes"] == before["retrocrush-episodes"]
    settings = json.loads(config.read_text(encoding="utf-8"))
    assert not settings["custom_sites"]
    assert json.loads((data/"legacy/custom-sites-v1.json").read_bytes()) == custom
    assert settings["update_feed_url"] == "https://api.github.com/repos/Stxrqzy/anipresence/releases/latest"
    assert settings["auto_check_updates"] is False
    config.write_text(json.dumps(dict(settings, current_tab=7)), encoding="utf-8")
    restart = run_application(folder, profile, __version__)
    with closing(sqlite3.connect(database)) as db:
        assert inventory(db) == after
    return {"previous": "4.0.0", "extensions": [len(before), len(after)], "settings_preserved": True,
            "visible_startup_seconds": [old, upgrade, restart]}


def check_release_feed_profile(previous, folder, output, version="4.0.1"):
    """Compare account records across upgrade and a restart, including custom-site recovery."""
    release = tuple(map(int, version.split(".")))
    profile = output / ("from-"+version)
    data = profile / "AniPresence"
    data.mkdir(parents=True)
    config = data / "config.json"
    sites = [{"name": "My site", "host": "anime.example.org"}, {"name": "Invalid", "host": "not a host"}]
    config.write_text(json.dumps({
        "onboarding_complete": True, "start_windows": False, "chrome_auto_launch": False,
        "detection_enabled": False, "extension_enabled": False, "rpc_enabled": False,
        "auto_check_updates": False, "minimize_to_tray": False, "smooth_animations": False,
        "ui_layout": "modern" if version == "4.1.3" else "cinema", "navigation_version": 3, "current_tab": 7,
        "custom_sites": sites if version == "4.1.3" else [],
        **({"navigation_layout": "top", "cinematic_style": "diagonal",
            "dashboard_order": ["watching", "hero"], "dashboard_hidden": ["upcoming"]}
           if release >= (4, 2, 4) else {}),
        **({"episode_views": {"local": "grouped"}, "tmdb_arc_airing_hours": 5,
            "hotkey_toggle": "Ctrl+Alt+W", "mini_companion": {"pinned": True}}
           if release >= (4, 2, 5) else {}),
        **({"font_family": "Figtree", "animation_speed": 125, "accent": "#6d8bef",
            "auto_accent": False, "artwork_theme": "custom:test",
            "custom_themes": {"custom:test": {"name": "Night", "base": "Winter Frost",
                                               "effects": {"radius": 9}}}} if release >= (4, 4, 0) else {}),
        **({"theme": "scheduled", "day_start": 510, "night_start": 1155, "text_scale": 115,
            "interface_radius": 12, "panel_opacity": 80, "sidebar_hidden_pages": [1],
            "banner_preferences": {"local": {"brightness": 81}}} if release >= (4, 4, 1) else {}),
        **({"banner_title_logo": False, "cover_source": "anilist"} if release >= (4, 4, 2) else {}),
    }), encoding="utf-8")
    old = run_application(previous, profile, version)
    before = json.loads(config.read_bytes())
    repo = "anipresence-releases" if version == "4.0.1" else "anipresence"
    assert before["update_feed_url"] == f"https://api.github.com/repos/Stxrqzy/{repo}/releases/latest"
    from src.credentials import unseal, system_protector
    secrets = unseal(before["protected_credentials"], system_protector())
    assert secrets["extension_token"]
    assert secrets.pop("gemini_keys", {}) == {}
    assert secrets.pop("mal_sessions", {}) == {}

    def inventory():
        with closing(sqlite3.connect(data / "private.sqlite3")) as db:
            return db.execute("""SELECT identity,revision,body FROM documents
                WHERE collection='integrations' ORDER BY identity""").fetchall()

    records = inventory()
    preserve_private = release >= (4, 2, 0)
    assert len(records) == (16 if preserve_private else 17)
    if preserve_private:
        from src.core.private_store import PrivateStore
        from src.core.journal import Journal
        from src.core.bookmarks import Bookmarks
        from src.core.media import MediaKey
        store = PrivateStore(data / "private.sqlite3", "")
        media = MediaKey("ANIME", 7)
        Journal(store.path, "").save(media, "3", "Saved before upgrade", [])
        saved = Bookmarks(store).save({"media": media.key, "title": "Example", "unit": "3", "timestamp": 90})
        store.put("franchise_routes", "7", {"entries": [{"anilist_id": 7, "title": "Example"}]})
    from src.browser.official import packages
    def expected(identity, rev, raw):
        if identity == "official-netflix" and version in ("4.0.1", "4.0.2"):
            return identity, rev+1, dict(json.loads(raw), package=packages()[identity])
        return identity, rev, json.loads(raw)
    target = [expected(*row) for row in records if row[0] != "official-custom-sites"]
    times = [old]
    for _ in range(2):
        times.append(run_application(folder, profile, __version__))
        after = json.loads(config.read_bytes())
        assert after["update_feed_url"] == "https://api.github.com/repos/Stxrqzy/anipresence/releases/latest"
        assert after["auto_check_updates"] is False and after["current_tab"] == 7
        # The feed-only migration deliberately leaves the old DPAPI envelope
        # intact; a later settings save may introduce the new, empty field.
        upgraded_secrets = unseal(after["protected_credentials"], system_protector())
        assert upgraded_secrets.pop("gemini_keys", {}) == {}
        assert upgraded_secrets.pop("mal_sessions", {}) == {}
        assert upgraded_secrets == secrets
        assert after["ui_layout"] == "cinema"
        if release >= (4, 4, 2):
            assert after["banner_title_logo"] is False and after["cover_source"] == "anilist"
        if release >= (4, 4, 1):
            for key in ("theme", "day_start", "night_start", "text_scale", "interface_radius",
                        "panel_opacity", "sidebar_hidden_pages", "banner_preferences"):
                assert after[key] == before[key]
        if release >= (4, 4, 0):
            for key in ("font_family", "animation_speed", "accent", "auto_accent", "artwork_theme", "custom_themes"):
                assert after[key] == before[key]
        if release >= (4, 2, 4):
            assert before["navigation_layout"] == after["navigation_layout"] == "top"
            assert before["cinematic_style"] == after["cinematic_style"] == "diagonal"
            assert before["dashboard_layouts"] and before["dashboard_layouts"] == after["dashboard_layouts"]
        if release >= (4, 2, 5):
            assert after["hotkey_toggle"] == "Ctrl+Alt+W" and after["mini_companion"]["pinned"]
            # Opening an existing profile need not rewrite it until a setting changes.
            from src.config import ConfigManager
            current = ConfigManager(config).data
            assert not hasattr(current, "episode_views") and not hasattr(current, "tmdb_arc_airing_hours")
        rows = inventory()
        assert [(key, rev, json.loads(raw)) for key, rev, raw in rows if not key.startswith("local-site-")] == target
        if preserve_private:
            assert Journal(store.path, "").get(media, "3")["body"]["note"] == "Saved before upgrade"
            assert store.get("bookmarks", saved["identity"])["body"] == saved["body"]
            assert store.get("franchise_routes", "7")["body"]["entries"][0]["anilist_id"] == 7
        if version == "4.1.3":
            assert not after["custom_sites"] and json.loads((data/"legacy/custom-sites-v1.json").read_bytes()) == sites
            local = [json.loads(raw) for key, _, raw in rows if key.startswith("local-site-")]
            assert len(local) == 1 and local[0]["enabled"] and local[0]["package"]["hosts"] == ["anime.example.org"]
    return {"previous": version, "feed_migrated": version == "4.0.1", "extensions_preserved": len(target),
            "visible_startup_seconds": times}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--previous-directory", type=Path, help="Extracted 3.6.2 application for a profile upgrade test")
    parser.add_argument("--v400-directory", type=Path, help="Extracted 4.0.0 application for native descriptor migration")
    parser.add_argument("--v401-directory", type=Path, help="Extracted 4.0.1 application for update feed migration")
    parser.add_argument("--v402-directory", type=Path, help="Extracted 4.0.2 application for Netflix migration")
    parser.add_argument("--v413-directory", type=Path, help="Extracted 4.1.3 application for Ecosystem migration")
    parser.add_argument("--v420-directory", type=Path, help="Extracted 4.2.0 application for private data retention")
    parser.add_argument("--v422-directory", type=Path, help="Extracted 4.2.2 application for Bridge upgrade")
    parser.add_argument("--v423-directory", type=Path, help="Extracted 4.2.3 application for navigation upgrade")
    parser.add_argument("--v424-directory", type=Path, help="Extracted 4.2.4 application for dashboard upgrade")
    parser.add_argument("--v425-directory", type=Path, help="Extracted 4.2.5 application for workspace upgrade")
    parser.add_argument("--v430-directory", type=Path, help="Extracted 4.3.0 application for Overview upgrade")
    parser.add_argument("--v431-directory", type=Path, help="Extracted 4.3.1 application for player upgrade")
    parser.add_argument("--v440-directory", type=Path, help="Extracted 4.4.0 application for appearance upgrade")
    parser.add_argument("--v441-directory", type=Path, help="Extracted 4.4.1 application for navigation upgrade")
    parser.add_argument("--v442-directory", type=Path, help="Extracted 4.4.2 application for artwork upgrade")
    parser.add_argument("--v443-directory", type=Path, help="Extracted 4.4.3 application for MyAnimeList upgrade")
    parser.add_argument("--v444-directory", type=Path, help="Extracted 4.4.4 application for Bleach artwork upgrade")
    parser.add_argument("--v445-directory", type=Path, help="Extracted 4.4.5 application for season matching upgrade")
    parser.add_argument("--compare-bundle", type=Path, help="Compare extracted files to the original PyInstaller directory")
    args = parser.parse_args()
    folder, output = args.directory.resolve(), args.output.resolve()
    assert not output.exists() or not any(output.iterdir()), "Use an empty verification output folder"
    output.mkdir(parents=True, exist_ok=True)
    report = verify_files(folder)
    if args.compare_bundle:
        report["matched_files"] = compare_installer(folder, args.compare_bundle.resolve())
    if sys.platform == "win32":
        report["launches"] = [launch(folder, output, layout, tab, upgrade=upgrade) for upgrade in (False, True)
                              for layout, tab in (("cinema", 7), ("modern", 3), ("classic", 8))]
        if args.previous_directory:
            report["previous_profile"] = check_previous_profile(args.previous_directory.resolve(), folder, output)
        if args.v400_directory:
            report["extensions_upgrade"] = check_extensions_profile(args.v400_directory.resolve(), folder, output)
        if args.v401_directory:
            report["feed_upgrade"] = check_release_feed_profile(args.v401_directory.resolve(), folder, output)
        if args.v402_directory:
            report["connected_upgrade"] = check_release_feed_profile(args.v402_directory.resolve(), folder, output, "4.0.2")
        if args.v413_directory:
            report["ecosystem_upgrade"] = check_release_feed_profile(args.v413_directory.resolve(), folder, output, "4.1.3")
        if args.v420_directory:
            report["private_records_upgrade"] = check_release_feed_profile(args.v420_directory.resolve(), folder, output, "4.2.0")
        if args.v422_directory:
            report["bridge_upgrade"] = check_release_feed_profile(args.v422_directory.resolve(), folder, output, "4.2.2")
        if args.v423_directory:
            report["navigation_upgrade"] = check_release_feed_profile(args.v423_directory.resolve(), folder, output, "4.2.3")
        if args.v424_directory:
            report["dashboard_upgrade"] = check_release_feed_profile(args.v424_directory.resolve(), folder, output, "4.2.4")
        if args.v425_directory:
            report["workspace_upgrade"] = check_release_feed_profile(args.v425_directory.resolve(), folder, output, "4.2.5")
        if args.v430_directory:
            report["overview_upgrade"] = check_release_feed_profile(args.v430_directory.resolve(), folder, output, "4.3.0")
        if args.v431_directory:
            report["player_upgrade"] = check_release_feed_profile(args.v431_directory.resolve(), folder, output, "4.3.1")
        if args.v440_directory:
            report["appearance_upgrade"] = check_release_feed_profile(args.v440_directory.resolve(), folder, output, "4.4.0")
        if args.v441_directory:
            report["banner_upgrade"] = check_release_feed_profile(args.v441_directory.resolve(), folder, output, "4.4.1")
        if args.v442_directory:
            report["artwork_upgrade"] = check_release_feed_profile(args.v442_directory.resolve(), folder, output, "4.4.2")
        if args.v443_directory:
            report["mal_upgrade"] = check_release_feed_profile(args.v443_directory.resolve(), folder, output, "4.4.3")
        if args.v444_directory:
            report["bleach_upgrade"] = check_release_feed_profile(args.v444_directory.resolve(), folder, output, "4.4.4")
        if args.v445_directory:
            report["season_upgrade"] = check_release_feed_profile(args.v445_directory.resolve(), folder, output, "4.4.5")
    (output / "verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
