"""A single foreground, account-bound review for file and protocol installs."""
from pathlib import Path
import sqlite3
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QFileDialog, QMessageBox, QProgressDialog

from anipresence_sdk.community import MARKETPLACE
from anipresence_sdk.validation import version
from ..core.integrations import IntegrationManager
from ..core.marketplace import (
    CONTENT_SOURCE, activate_extension, creative_store, latest, parse_link, read_import, resolve,
)
from .tasks import LatestTask


def report_installation(review):
    import requests
    item = review.item
    try:
        with requests.post(MARKETPLACE+"/api/installed", json={
            "kind": review.kind, "id": item["id"], "version": item["version"], "sha256": review.sha256,
        }, allow_redirects=False, timeout=(3, 5), stream=True):
            pass
    except requests.RequestException:
        pass  # Statistics are optional. Do not queue identifiable retries.


class MarketplaceInstaller(QObject):
    finished = Signal()

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.task = LatestTask(self)
        self.task.completed.connect(self.ready)
        self.busy = False
        self.dialog = None
        self.cancel = threading.Event()

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(self.owner, "Import verified Marketplace package", "",
                                              "Marketplace (*.apext *.apcontent)")
        if path:
            self.request(path=Path(path))

    def current(self):
        c = self.owner.controller
        return (not self.cancel.is_set() and c._account_generation == self.generation and
                c.active_anilist_account == self.account and not self.owner._quitting)

    def invalidate(self):
        if self.busy and not self.current():
            self.cancel.set()
            if self.dialog:
                self.dialog.reject()

    def request(self, link=None, *, path=None):
        if self.busy:
            return
        self.busy = True
        self.cancel = threading.Event()
        c = self.owner.controller
        self.account, self.generation = c.active_anilist_account, c._account_generation
        account, cancel, database = self.account, self.cancel, c.private_path
        bridge_version = c.integrations.extension_version
        self.dialog = progress = QProgressDialog("Verifying Marketplace item…", "Cancel", 0, 0, self.owner)
        progress.setWindowTitle("AniPresence Marketplace")
        progress.setWindowModality(Qt.WindowModal)
        progress.canceled.connect(cancel.set)
        progress.show()

        def prepare():
            kind, identity, raw = read_import(path) if path else (*parse_link(link), None)
            manager = IntegrationManager(database, account, extension_version=bridge_version)
            return {"review": resolve(manager, kind, identity, raw, cancel), "manager": manager}

        self.task.submit(self.generation, prepare)

    def prompt(self, title, text, action, *, opt_in=False):
        self.dialog = box = QMessageBox(self.owner)
        box.setWindowTitle("AniPresence Marketplace")
        box.setTextFormat(Qt.PlainText)
        box.setText(title)
        box.setInformativeText(text)
        accept = box.addButton(action, QMessageBox.AcceptRole)
        cancel = box.addButton("Cancel" if opt_in else "Done", QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        report = QCheckBox("Share installation count (item, version and package digest)")
        if opt_in and not self.owner.controller.privacy.active() and not self.owner.cfg.data.privacy_mode:
            box.setCheckBox(report)
        box.exec()
        result = box.clickedButton() is accept, report.isChecked()
        box.deleteLater()
        self.dialog = None
        return result

    def ready(self, generation, result):
        if self.dialog:
            self.dialog.hide()
            self.dialog.deleteLater()
            self.dialog = None
        try:
            if not self.current() or generation != self.generation:
                return
            if "error" in result:
                raise ValueError(result["error"] or "Registry unavailable. Check your connection and try again.")
            self.review(result["review"], result["manager"])
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, sqlite3.Error) as exc:
            box = QMessageBox(QMessageBox.Warning, "AniPresence Marketplace", "", QMessageBox.Ok, self.owner)
            box.setTextFormat(Qt.PlainText)
            box.setText(str(exc)[:500] if isinstance(exc, ValueError) else "Could not save the item. Please retry.")
            box.exec()
            box.deleteLater()
        finally:
            self.busy = False
            self.finished.emit()

    def review(self, review, manager):
        owner, item, kind = self.owner, review.item, review.kind
        name, identity = item["name"], item["id"]
        extension = kind == "extension"
        installed = review.installed and review.enabled
        if not extension:
            from . import creative
            previous = next((p for p in creative.list_installed(owner)
                             if (p["kind"], p["id"]) == (kind, identity)), None)
            installed = bool(previous and previous["digest"] == review.sha256)
            if installed:
                try:
                    creative.installed_package(owner, kind, identity)
                except ValueError:
                    installed = False  # A damaged copy can be repaired from verified bytes.
            if previous and previous["digest"] != review.sha256 and version(previous["version"]) >= version(item["version"]):
                raise ValueError("This item already has the same or a newer version.")
        status = "Already installed"
        if not installed:
            action = "Enable" if review.installed else "Restore" if extension and review.bundled else "Install"
            source = "Bundled with AniPresence" if review.bundled else "Signed registry"
            approved, share = self.prompt(f"{action} {name} {item['version']}?",
                f"{source} · @{review.publisher}\nAccount: {self.account or 'Local profile'}\n\n"
                f"{review.permissions()}\n\nSHA-256: {review.sha256[:16]}…", action, opt_in=True)
            if not approved or not self.current():
                return
            if extension:
                if owner.controller.integrations.extension_version != manager.extension_version:
                    raise ValueError("Bridge changed during review. Open the item again.")
                defer = manager.update_preferences()["defer_playback"] and owner.controller._current is not None
                status = activate_extension(manager, review, defer=defer, cancel=self.cancel)
                owner.controller.integrations.checked = 0
            else:
                if not review.bundled:
                    record = latest(creative_store(manager.remote), CONTENT_SOURCE, kind+"-"+identity)
                    if (record["sha256"], record["publisher"]) != (review.sha256, review.publisher):
                        raise ValueError("The item changed. Please review it again.")
                creative.install(owner, item, review.sha256)
                status = "Installed"
            if (share and status == "Installed" and self.current() and not owner.controller.privacy.active()
                    and not owner.cfg.data.privacy_mode and not (extension and review.bundled)):
                threading.Thread(target=report_installation, args=(review,), daemon=True).start()
        if not self.current():
            return
        label = {"extension": "Manage Extension", "theme": "Apply Theme",
                 "preset": "Open Presence Designer", "layout": "Apply Layout"}[kind]
        proceed, _ = self.prompt(f"{name} · {status}", f"{self.account or 'Local profile'} · {item['version']}", label)
        if proceed and self.current():
            if extension:
                owner._open_extensions()
                owner._extensions.open_identity(identity)
            elif kind == "preset":
                owner._open_presence_designer(preset=identity)
            else:
                creative.apply(owner, kind, identity)
                if kind == "layout":
                    owner._navigate(0)
