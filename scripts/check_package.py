"""Check an extracted installer/bundle and launch it with disposable app data.

Requires the existing PyInstaller build dependency. On Windows, verifies V1/V2/V3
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
        "src.ui.home_sections", "src.ui.notifications", "src.ui.mini_companion", "src.ui.bookmarks",
        "src.ui.backup", "src.ui.rewind", "src.ui.notification_service", "src.ui.spoilers",
        "src.anime.music", "src.anime.people", "src.anime.reading",
        "src.anime.skip", "src.anime.smart_search", "src.browser.readers", "src.browser.sites",
        "src.core.legacy_evidence", "src.core.legacy_guides", "src.core.insights", "src.core.journal",
        "src.core.media", "src.core.overlay", "src.core.private_store", "src.core.reading",
        "src.core.reading_session", "src.core.reading_tracker", "src.ui.controller_navigation",
        "src.ui.dashboard", "src.ui.dialogs", "src.ui.experience", "src.ui.sidebar", "src.ui.account_transition",
        "src.ui.insights", "src.ui.journal", "src.ui.music", "src.ui.people",
        "src.ui.reading", "src.ui.smart_search", "src.ui.theme_portable", "sqlite3",
        "src.core.privacy", "src.core.arcs", "src.core.integrations",
        "src.ui.incognito", "src.ui.arcs", "src.ui.marketplace", "src.ui.touch",
        "src.anime.details", "src.ui.details", "src.ui.cinema_details", "src.anime.tmdb_arcs",
    }
    assert expected <= set(archive.toc), f"Missing frozen modules: {expected-set(archive.toc)}"
    assert not {"src.core.guides", "src.ui.guides", "src.core.evidence", "src.ui.evidence"} & set(archive.toc), "Removed feature in package"
    assert __version__ in archive.extract("src").co_consts, "Frozen version mismatch"
    for module in ("src.anime.details", "src.ui.details", "src.ui.cinema_details", "src.ui.arcs",
                   "src.anime.tmdb_arcs", "src.anime.tmdb", "src.core.arcs", "src.core.artwork",
                   "src.core.presence", "src.core.spoilers", "src.core.controller", "src.config",
                   "src.ui.presence_designer", "src.ui.app"):
        frozen = archive.extract(module)
        source = (ROOT / (module.replace(".", "/") + ".py")).read_text(encoding="utf-8")
        assert frozen == compile(source, frozen.co_filename, "exec"), f"Frozen details code mismatch: {module}"
    assert not (folder / "_internal/assets/arcs.json").exists(), "Legacy bundled arc source in package"
    for relative in ("assets/integrations/LICENSE.txt",
                     *[str(p.relative_to(ROOT)) for p in (ROOT / "assets/integrations").glob("*.json")]):
        assert (folder / "_internal" / relative).read_bytes() == (ROOT / relative).read_bytes(), f"Data mismatch: {relative}"
    return {"version": __version__, "frozen_modules": len(expected),
            "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest()}


def launch(folder, output, layout, tab):
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    profile = output / layout
    profile.mkdir()
    config = profile / "test-config.json"
    config.write_text(json.dumps({
        "onboarding_complete": True, "start_windows": False, "chrome_auto_launch": False,
        "detection_enabled": False, "extension_enabled": False, "rpc_enabled": False,
        "auto_check_updates": False, "minimize_to_tray": False, "smooth_animations": False,
        "hotkey_toggle": "", "hotkey_pause": "", "hotkey_clear": "", "hotkey_next": "", "hotkey_bookmark": "", "hotkey_incognito": "",
        "ui_layout": layout, "current_tab": tab, "navigation_version": 2,
    }), encoding="utf-8")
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
                    if title.value == f"AniPresence {__version__}":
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
        return {"layout": layout, "tab": tab, "visible_startup_seconds": startup, "exit_code": 0}
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    folder, output = args.directory.resolve(), args.output.resolve()
    assert not output.exists() or not any(output.iterdir()), "Use an empty verification output folder"
    output.mkdir(parents=True, exist_ok=True)
    report = verify_files(folder)
    if sys.platform == "win32":
        report["launches"] = [launch(folder, output, layout, tab)
                              for layout, tab in (("cinema", 7), ("modern", 3), ("classic", 7))]
    (output / "verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
