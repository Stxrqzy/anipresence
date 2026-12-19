"""Real entry-point smoke tests in disposable profiles, with external HTTP disabled."""
import json
import os
import subprocess
import sys
import site
from pathlib import Path

import pytest

from legacy_data import LegacyStore, add_session


@pytest.mark.parametrize("layout", ["classic", "modern", "cinema"])
def test_source_upgrade_starts_workers_only_after_archival_and_shuts_down(tmp_path, layout):
    profile = tmp_path / "AniPresence"
    profile.mkdir()
    (profile / "config.json").write_text(json.dumps({
        "ui_layout": layout, "navigation_version": 2, "current_tab": 7,
        "reading_measurement_enabled": True, "dashboard_order": ["hero", "reading", "watching"],
        "auto_check_updates": False, "chrome_auto_launch": False, "detection_enabled": False,
        "extension_enabled": False, "rpc_enabled": False, "onboarding_complete": True,
        "smooth_animations": False, "glass_effects": False, "start_windows": False,
    }))
    store = LegacyStore(profile / "private.sqlite3", "Alice")
    store.put("reading", "anilist:MANGA:1", {"anilist_id": 1, "chapter": "Special 2"},
              enqueue={"media": "anilist:MANGA:1", "changes": {"remove": True}})
    store.put("journal", "anilist:ANIME:1:2", {"media": "anilist:ANIME:1", "note": "Preserved"})
    add_session(store, chapter="Special 2")
    code = r'''
import json, os, sqlite3
from pathlib import Path
import requests
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from src.config import APP_DIR
from src.core.worker import ControllerWorker
from src.ui.app import MainWindow
from src.ui.instance import DesktopInstance
import main

network = []
def no_http(self, method, url, *args, **kwargs):
    network.append(url)
    raise RuntimeError("External HTTP disabled in startup smoke test")
requests.Session.request = no_http
for method in ("_build_tray", "_install_resize_filter", "_apply_native_window_styles", "_apply_backdrop"):
    setattr(MainWindow, method, lambda *args: None)
started = []
real_start = ControllerWorker.start
def start(self, *args, **kwargs):
    config = json.loads((APP_DIR / "config.json").read_text())
    assert "reading_measurement_enabled" not in config
    assert (APP_DIR / "legacy/preferences-v1.json").is_file()
    with sqlite3.connect(APP_DIR / "private.sqlite3") as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='reading_sessions'").fetchone()
        assert not db.execute("SELECT 1 FROM outbox").fetchone()
        assert not db.execute("SELECT 1 FROM documents WHERE collection='reading'").fetchone()
    started.append(True)
    return real_start(self, *args, **kwargs)
ControllerWorker.start = start
real_attach = DesktopInstance.attach
def attach(instance, window):
    # During the splash, main() pumps events before app.exec(). A shutdown
    # timer scheduled in __init__ can fire before the window is even shown.
    real_attach(instance, window)
    def finish():
        result = {"layout": window.cfg.data.ui_layout, "worker_started": bool(started), "http_requests": network}
        try:
            assert window.isVisible()
            assert window.grab().save(str(APP_DIR / "startup.png"))
            with sqlite3.connect(APP_DIR / "private.sqlite3") as db:
                result["journal"] = json.loads(db.execute("SELECT body FROM documents WHERE collection='journal'").fetchone()[0])
        except Exception as exc:
            result["error"] = repr(exc)
        (APP_DIR / "startup-result.json").write_text(json.dumps(result))
        window._quitting = True
        window.close()
        QApplication.instance().quit()
    QTimer.singleShot(1500, finish)
DesktopInstance.attach = attach
main.main()
'''
    result = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                            env=dict(os.environ, APPDATA=str(tmp_path), PYTHONUSERBASE=site.getuserbase(),
                                     QT_QPA_PLATFORM="offscreen"),
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((profile / "startup-result.json").read_text())
    assert "error" not in report
    assert report["layout"] == "cinema" and report["worker_started"]
    assert report["http_requests"] == []
    assert report["journal"]["note"] == "Preserved"
    assert (profile / "startup.png").stat().st_size > 1000
