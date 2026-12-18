"""Opt-in Windows protocol smoke test against live Pages, with a disposable profile.

Exercise the real entry point, foreground review dialogs and second processes.
No registry writes, installation statistics, account credentials or real user data.
"""
import json
import os
from pathlib import Path
import site
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def primary():
    if not Path(os.environ["APPDATA"]).name.startswith("ap-activation-"):
        raise RuntimeError("Run without arguments to create a disposable profile.")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox
    import main
    from src.ui.app import MainWindow
    from src.ui.marketplace_install import MarketplaceInstaller

    profile = Path(os.environ["APPDATA"]) / "AniPresence"
    started = time.monotonic()
    errors, approvals = [], []
    original = MarketplaceInstaller.prompt
    pending = [("Install", "Manage Extension"), ("Install", "Apply Theme"),
               ("Install", "Apply Layout"), ("Install", "Open Presence Designer")]
    children = []
    app = QApplication([sys.argv[0]])

    def finish(window):
        window._quitting = True
        window.close()
        app.quit()

    def prompt(self, title, text, action, *, opt_in=False):
        owner = self.owner
        def confirm():
            box = self.dialog
            if not isinstance(box, QMessageBox):
                errors.append("Missing review")
                return
            if not owner.isVisible() or owner.isMinimized():
                errors.append("Did not restore desktop")
            if box.checkBox() and box.checkBox().isChecked():
                errors.append("Reporting checked by default")
            if not pending or action != pending[0][int(not opt_in)]:
                errors.append("Unexpected action: " + action)
            if opt_in and ("Account: Local profile" not in text or "SHA-256" not in text):
                errors.append("Incomplete review")
            if opt_in and len(pending) == 4 and ("reanime.cz" not in text or "anime.detect" not in text):
                errors.append("Missing signed permissions")
            approvals.append(action)
            role = QMessageBox.AcceptRole if opt_in and not errors else QMessageBox.RejectRole
            next(b for b in box.buttons() if box.buttonRole(b) == role).click()
        QTimer.singleShot(100, confirm)
        return original(self, title, text, action, opt_in=opt_in)

    MarketplaceInstaller.prompt = prompt
    old_init = MainWindow.__init__
    def init(window, *args):
        old_init(window, *args)
        def next_request():
            if len(approvals) != 2 * (5-len(pending)):
                errors.append("Review incomplete")
            pending.pop(0)
            if not pending or errors:
                QTimer.singleShot(300, lambda: finish(window))
                return
            link = {3: "theme/ocean-depths", 2: "layout/minimal", 1: "preset/quiet-mode"}[len(pending)]
            if len(pending) == 2:
                window._animated_hide_to_tray()
            elif len(pending) == 1:
                window.showMinimized()
            def launch():
                if len(pending) == 2 and window.isVisible():
                    errors.append("Tray transition failed")
                children.append(subprocess.Popen([sys.executable, "main.py", "--marketplace",
                                                  "anipresence://install/"+link]))
            QTimer.singleShot(500, launch)
        window.marketplace.finished.connect(next_request)
        def watchdog():
            if time.monotonic() - started > 85:
                errors.append("Timeout")
                finish(window)
            elif isinstance(app.activeModalWidget(), QMessageBox) and window.marketplace.dialog is None:
                errors.append(app.activeModalWidget().text()[:180])
                app.activeModalWidget().reject()
        timer = QTimer(window)
        timer.timeout.connect(watchdog)
        timer.start(250)
    MainWindow.__init__ = init
    sys.argv = ["main.py", "--marketplace", "anipresence://install/extension/reanime"]
    try:
        main.main()
    except SystemExit as exc:
        assert not exc.code
    for child in children:
        if child.poll() is None:
            try:
                child.wait(timeout=4)
            except subprocess.TimeoutExpired:
                child.kill()
                errors.append("Second desktop did not exit")
    assert not errors and not pending and len(children) == 3 and all(c.returncode == 0 for c in children), (errors, approvals)
    with sqlite3.connect(profile/"private.sqlite3") as db:
        assert db.execute("SELECT count(*) FROM extension_receipts WHERE owner='local' AND identity='reanime'").fetchone()[0] == 1
        assert db.execute("SELECT kind,id FROM creative_packages WHERE owner='local' ORDER BY kind").fetchall() == [
            ("layout", "minimal"), ("preset", "quiet-mode"), ("theme", "ocean-depths")]
    print("Verified cold, running, tray and minimized installs, signed ReAnime and three creative receipts.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--isolated"]:
        primary()
    else:
        with tempfile.TemporaryDirectory(prefix="ap-activation-") as temp:
            profile = Path(temp)/"AniPresence"
            profile.mkdir()
            (profile/"config.json").write_text(json.dumps(dict(
                onboarding_complete=True, start_windows=False, chrome_auto_launch=False,
                detection_enabled=False, extension_enabled=False, auto_check_updates=False,
                rpc_enabled=False, minimize_to_tray=False, smooth_animations=False)))
            subprocess.run([sys.executable, str(Path(__file__).resolve()), "--isolated"], cwd=ROOT,
                           env=dict(os.environ, APPDATA=temp, LOCALAPPDATA=temp, PYTHONUSERBASE=site.getuserbase()),
                           timeout=110, check=True)
