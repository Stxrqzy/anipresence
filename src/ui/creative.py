"""Account-scoped creative package library and Settings entry points."""
import copy
import hashlib
import re
import sqlite3
import webbrowser
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QWidget)

from anipresence_sdk.community import MARKETPLACE
from anipresence_sdk.packages import atomic_write
from anipresence_sdk.validation import version as parse_version
from ..config import Config
from ..core import creative, dashboard, presence
from ..core.private_store import PrivateStore, account_key
from . import theme_portable
from .theme_art import theme_art, theme_definition
from .workspace_widgets import AccountDialog

_URL = MARKETPLACE + "/#/"
_LABELS = {"theme": "Themes", "preset": "Presence presets", "layout": "Dashboard layouts"}
_SETTINGS = ("artwork_theme", "custom_themes", "accent", "auto_accent", "presence_design")
_ERRORS = (ValueError, OSError, sqlite3.Error)


def _store(owner):
    return PrivateStore(owner.controller.private_path, owner.controller.active_anilist_account)


@contextmanager
def _library(store):
    # An embedded image can exceed the 512 KB document limit. Keep the complete
    # package and receipt in one atomic row, outside portable profile backups.
    with store.connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS creative_packages (
            owner TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, version TEXT NOT NULL,
            name TEXT NOT NULL, publisher TEXT NOT NULL, digest TEXT NOT NULL, raw BLOB NOT NULL,
            PRIMARY KEY(owner, kind, id))""")
        yield db


def install(owner, package, digest):
    """Install a verified canonical package without activating its content."""
    raw = creative.encode(package)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Creative package digest mismatch")
    store = _store(owner)
    with _library(store) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT publisher,version,digest FROM creative_packages WHERE owner=? AND kind=? AND id=?",
                         (store.owner, package["kind"], package["id"])).fetchone()
        if row and row["publisher"] != package["publisher"]:
            raise ValueError("Another publisher already owns this installed package ID")
        if package["publisher"] != "local":
            if row and row["digest"] != digest and parse_version(row["version"]) >= parse_version(package["version"]):
                raise ValueError("The installed version changed. Review the latest package again.")
            _check_revocation(db, package, digest)
        db.execute("INSERT OR REPLACE INTO creative_packages VALUES(?,?,?,?,?,?,?,?)",
                   (store.owner, package["kind"], package["id"], package["version"],
                    package["name"], package["publisher"], digest, raw))
    if package["kind"] == "theme" and hasattr(owner, "_theme_settings"):
        owner._theme_settings.reload_installed()


def list_installed(owner):
    store = _store(owner)
    with _library(store) as db:
        return [dict(row) for row in db.execute(
            "SELECT kind,id,version,digest FROM creative_packages WHERE owner=? ORDER BY kind,id",
            (store.owner,)) if (row["kind"], row["id"]) != ("preset", "spoiler-free")]


def installed_choices(owner, kind):
    store = _store(owner)
    with _library(store) as db:
        return [dict(row) for row in db.execute("""SELECT id, name, publisher FROM creative_packages
            WHERE owner=? AND kind=? ORDER BY name,id""", (store.owner, kind))
            if (kind, row["id"]) != ("preset", "spoiler-free")]


def _check_revocation(db, package, digest):
    from ..core.marketplace import CONTENT_SOURCE
    from ..core.extension_registry import RegistryStore
    if package["publisher"] == "local" or any(
            (p["kind"], p["id"]) == (package["kind"], package["id"]) for p in creative.builtins()):
        return
    key = package["kind"] + "-" + package["id"]
    RegistryStore._revoked(db, CONTENT_SOURCE, key, package["version"])
    expected = db.execute("SELECT digest FROM extension_versions WHERE source=? AND identity=? AND version=?",
                          (CONTENT_SOURCE, key, package["version"])).fetchone()
    if not expected or expected["digest"] != digest:
        raise ValueError("No matching signed version. Reinstall from Marketplace.")


def installed_package(owner, kind, identity):
    store = _store(owner)
    with _library(store) as db:
        row = db.execute("SELECT raw,digest FROM creative_packages WHERE owner=? AND kind=? AND id=?",
                         (store.owner, kind, identity)).fetchone()
    if not row or hashlib.sha256(row["raw"]).hexdigest() != row["digest"]:
        raise ValueError("Package missing or damaged. Reinstall it from Marketplace.")
    package = creative.decode(row["raw"])
    if (kind, identity) != (package["kind"], package["id"]):
        raise ValueError("Installed identity mismatch")
    with store.connect() as db:
        _check_revocation(db, package, row["digest"])
    return package


def uninstall(owner, kind, identity):
    """Applied designs are editable copies; removal only affects the library."""
    store = _store(owner)
    with _library(store) as db:
        db.execute("DELETE FROM creative_packages WHERE owner=? AND kind=? AND id=?",
                   (store.owner, kind, identity))
    if kind == "theme" and hasattr(owner, "_theme_settings"):
        owner._theme_settings.reload_installed()


def account_changed(owner):
    """Move the existing editors' live preferences with their owning profile."""
    previous = getattr(owner, "_creative_store", None)
    account = owner.controller.active_anilist_account
    if previous is not None and previous.owner == account_key(account):
        return
    store = _store(owner)
    cfg = owner.cfg
    # Live fields persist with config.json, including ordinary edits after Apply.
    # A marker distinguishes a restart on that account from opening another one.
    session = PrivateStore(store.path, "")
    marker = session.get("creative", "live")
    switching = previous is not None or (marker is not None and marker["body"]["owner"] != store.owner)
    if previous is not None:
        previous.put("creative", "preferences", {key: getattr(cfg.data, key) for key in _SETTINGS})
        if not cfg.data.dashboard_migrated:
            dashboard.layout_for(cfg, previous.account)
    if switching:
        saved = store.get("creative", "preferences")
        defaults = Config()
        fields = {key: saved["body"][key] if saved else getattr(defaults, key) for key in _SETTINGS}
        layout = dashboard.layout_for(cfg, account)
        cfg.set(**fields, dashboard_order=layout["order"], dashboard_hidden=layout["hidden"])
        owner.controller._last_sent = None
    if not marker or switching:
        session.put("creative", "live", {"owner": store.owner})
    owner._creative_store = store
    if switching and previous is not None and hasattr(owner, "_theme_settings"):
        owner._theme_settings.reload_installed()
        with QSignalBlocker(owner.auto_accent_check):
            owner.auto_accent_check.setChecked(cfg.data.auto_accent)
        owner._sync_accent_combo()
        owner._apply_stylesheet()


def apply(owner, kind, identity):
    account_changed(owner)
    _activate(owner, installed_package(owner, kind, identity))


def _activate(owner, package):
    kind, data = package["kind"], package["data"]
    if kind == "layout":
        dashboard.save_layout(owner.cfg, owner.controller.active_anilist_account, data)
        overview = getattr(owner, "_cinema_overview", None)
        if overview is not None:
            overview.refresh()
    elif kind == "preset":
        owner.cfg.set(presence_design=data)
        owner.controller._last_sent = None
    else:
        base = data["base"]
        changes = {"artwork_theme": base}
        if (data["images"] or data.get("colors") or data.get("transparency")
                or package["name"] != base or data["accent"] != theme_portable.PALETTES[base]):
            directory = owner.cfg.path.parent / "creative" / owner._creative_store.owner
            definition = theme_portable.save_theme(dict(data, schema=1, name=package["name"]), directory)
            key = "custom:creative-" + package["id"]
            changes.update(artwork_theme=key, custom_themes={**owner.cfg.data.custom_themes, key: definition})
        owner.cfg.set(**changes, accent=data["accent"], auto_accent=False)
        if hasattr(owner, "_apply_accent"):
            owner._apply_accent(data["accent"])


def _current(owner, kind):
    cfg = owner.cfg
    if kind == "layout":
        layout = dashboard.layout_for(cfg, owner.controller.active_anilist_account)
        layout["hidden"].extend(["journals", "bookmarks"])
        return dashboard.validate_layout(layout, portable=True)
    if kind == "preset":
        design = creative.design_defaults()
        saved = cfg.data.presence_design
        design["enabled"] = False  # The live renderer is opt-in for a new profile.
        for key in design:
            if key == "profiles":
                for mode, profile in design[key].items():
                    profile.update(saved.get(key, {}).get(mode, {}))
            elif key in saved:
                design[key] = copy.deepcopy(saved[key])
        return design
    definition = dict(theme_definition(cfg.data), accent=cfg.data.accent)
    manifest = theme_portable.portable_theme(definition)
    return {key: value for key, value in manifest.items() if key not in ("schema", "name")}


class CreativeSettings(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 6, 0, 6)
        for row, kind in enumerate(creative.KINDS):
            label = _LABELS[kind]
            grid.addWidget(QLabel(label), row, 0)
            manage = QPushButton("Manage…")
            manage.setAccessibleName("Manage " + label.lower())
            manage.clicked.connect(lambda checked=False, k=kind: self.manage(k))
            grid.addWidget(manage, row, 1)
            browse = QPushButton("Browse Marketplace")
            browse.setAccessibleName("Browse Marketplace · " + label)
            browse.clicked.connect(lambda checked=False, k=kind: webbrowser.open(_URL + k + "s"))
            grid.addWidget(browse, row, 2)
        grid.setColumnStretch(0, 1)

    def manage(self, kind):
        dialog = LibraryDialog(self.owner, kind)
        dialog.exec()
        dialog.deleteLater()


class LibraryDialog(AccountDialog):
    def __init__(self, owner, kind):
        super().__init__(owner, _LABELS[kind])
        self.kind = kind
        self.defaults = {p["id"]: p for p in creative.builtins() if p["kind"] == kind}
        self.notice.setText("Installed for this account. Applying a package copies its settings into your editor.")
        self.choice = QComboBox()
        self.choice.setAccessibleName("Installed and built-in " + _LABELS[kind].lower())
        self.choice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.choice.currentIndexChanged.connect(self.preview)
        self.body.addWidget(self.choice)
        self.summary, self.image, self.example = QLabel(), QLabel(), QLabel()
        for label in (self.summary, self.image, self.example):
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            self.body.addWidget(label)
        self.body.addStretch()
        actions = QHBoxLayout()
        self.use = self.button("Apply", self.activate)
        self.use.setObjectName("primaryAction")
        self.export = self.button("Export…", self.export_file)
        self.update_package = self.button("Update / reinstall", self.request)
        self.remove = self.button("Remove", self.delete)
        for button in (self.use, self.export, self.update_package, self.remove):
            actions.addWidget(button)
        self.body.addLayout(actions)
        self.body.addWidget(QLabel("Create from your current settings"))
        grid = QGridLayout()
        for i, (label, action) in enumerate((("Customize…", self.edit), ("Save current as package…", self.create),
                                             ("Import local…", self.import_local), ("Import verified…", self.verified))):
            grid.addWidget(self.button(label, action), *divmod(i, 2))
        self.body.addLayout(grid)
        self.reload()

    def reload(self, select=None):
        if not self.current_account():
            return
        with QSignalBlocker(self.choice):
            self.choice.clear()
            for row in installed_choices(self.owner, self.kind):
                source = "Local" if row["publisher"] == "local" else "Installed"
                self.choice.addItem(source + " · " + row["name"], row["id"])
            for key, package in self.defaults.items():
                self.choice.addItem("Built-in · " + package["name"], ":" + key)
            self.choice.setCurrentIndex(max(0, self.choice.findData(select)) if select else 0)
        self.preview()

    def preview(self, *_):
        if not self.current_account():
            return
        identity = self.choice.currentData()
        builtin = identity.startswith(":")
        self.remove.setEnabled(not builtin)
        self.update_package.setEnabled(False)
        self.use.setEnabled(False)
        self.export.setEnabled(False)
        self.summary.clear()
        self.image.clear()
        self.example.clear()
        try:
            p = self.defaults[identity[1:]] if builtin else installed_package(self.owner, self.kind, identity)
            self.summary.setText(f"{p['name']} · v{p['version']} · {p['publisher']}\n{p['description']}")
            self.show_example(p["data"])
            self.update_package.setEnabled(not builtin and p["publisher"] != "local")
            self.use.setEnabled(True)
            self.export.setEnabled(True)
            self.package = p
        except _ERRORS as exc:
            self.summary.setText(str(exc))

    def show_example(self, data):
        if self.kind == "theme":
            from .v3_widgets import illustrated_surface
            images = theme_portable.decode_images(data["images"])
            preview = QPixmap(420, 112)
            preview.fill(QColor(data["accent"]))
            with QPainter(preview) as painter:
                for role, left, width in (("sidebar", 0, 68), ("top_banner", 72, 348)):
                    sidebar = role == "sidebar"
                    art = (QPixmap.fromImage(images[role]) if role in images
                           else theme_art(data["base"], sidebar=sidebar))
                    surface = illustrated_surface(QSize(width, 112), 1, data["base"], data["accent"],
                                                  self.owner._applied_theme, art, sidebar, data)
                    painter.drawPixmap(left, 0, surface)
            self.image.setPixmap(preview)
            self.example.setText(f"Base: {data['base']} · Accent: {data['accent']} · "
                                 f"{len(images)} custom images")
        elif self.kind == "preset":
            sample = dict(title="Sample Anime", episode=4, episodes_total=12, episode_title="An adventure",
                          website="Streaming site", arc_name="First arc", arc_episode=4, arc_total=6)
            payload = presence.build_presence(sample, self.owner.cfg.data, data)
            self.example.setText(f"{payload['details']}\n{payload['state']}\n\nTimer: {data['timing']} · "
                                 f"{len(data['artwork'])} artwork overrides · "
                                 + ("Design enabled" if data["enabled"] else "Design disabled"))
        else:
            data = dashboard.validate_layout(data)
            order = sorted(data["order"], key=lambda k: k not in data["pinned"])
            self.example.setText(" → ".join(dashboard.SECTIONS[k] for k in order if k not in data["hidden"])
                                 or "All dashboard sections hidden")

    def activate(self):
        if not self.current_account():
            return
        try:
            if self.choice.currentData().startswith(":"):
                _activate(self.owner, self.package)
            else:
                apply(self.owner, self.kind, self.choice.currentData())
            self.refresh_style()
            self.notice.setText({"theme": "Theme applied.", "layout": "Applied to the dashboard.",
                                 "preset": "Applied. Discord updates on the next detection."}[self.kind])
        except _ERRORS as exc:
            self.notice.setText(str(exc))

    def request(self):
        if self.current_account():
            self.accept()
            self.owner.marketplace.request("anipresence://install/" + self.kind + "/" + self.package["id"])

    def verified(self):
        if self.current_account():
            self.accept()
            self.owner.marketplace.import_file()

    def delete(self):
        if (QMessageBox.question(self, "Remove package", "Remove this package? Applied settings are kept.")
                != QMessageBox.Yes or not self.current_account()):
            return
        try:
            uninstall(self.owner, self.kind, self.choice.currentData())
            self.reload()
            self.notice.setText("Removed from this account.")
        except _ERRORS as exc:
            self.notice.setText(str(exc))

    def edit(self):
        if not self.current_account():
            return
        if self.kind == "theme":
            self.owner._theme_settings.edit()
        elif self.kind == "preset":
            self.owner._open_presence_designer()
        else:
            self.owner._cinema_overview.customize()
        self.refresh_style()

    def create(self):
        if not self.current_account():
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Save current as a local package")
        form = QFormLayout(dialog)
        name, description, version = QLineEdit(), QLineEdit(), QLineEdit("1.0.0")
        name.setMaxLength(60)
        description.setMaxLength(500)
        form.addRow("Name", name)
        form.addRow("Description", description)
        form.addRow("Version", version)
        if self.kind == "preset":
            form.addRow(QLabel("Includes your templates and public artwork overrides."))
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() and self.current_account():
            try:
                title = name.text().strip()
                slug = re.sub("[^a-z0-9]+", "-", title.lower())[:51].strip("-")
                identity = "local-" + (slug or hashlib.sha256(title.encode()).hexdigest()[:16])
                self.save_local(dict(schema=1, kind=self.kind, publisher="local", id=identity,
                                     version=version.text().strip(), name=title,
                                     description=description.text().strip(), data=_current(self.owner, self.kind)))
            except _ERRORS as exc:
                self.notice.setText(str(exc))
        dialog.deleteLater()

    def save_local(self, package):
        if package["publisher"] != "local" or not package["id"].startswith("local-"):
            raise ValueError("Use Import verified for Marketplace files.")
        if package["kind"] != self.kind:
            raise ValueError("Open Manage under " + _LABELS[package["kind"]] + " to import this file.")
        raw = creative.encode(package)
        if self.choice.findData(package["id"]) >= 0 and QMessageBox.question(
                self, "Replace package", "Replace the installed local package with this ID?") != QMessageBox.Yes:
            return
        if self.current_account():
            install(self.owner, package, hashlib.sha256(raw).hexdigest())
            self.reload(package["id"])
            self.notice.setText("Saved locally. Select Apply to use it, or Export to share it.")

    def import_local(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import local package", "", "AniPresence (*.apcontent)")
        if path and self.current_account():
            try:
                with Path(path).open("rb") as stream:
                    self.save_local(creative.decode(stream.read(creative.MAX_FILE + 1)))
            except _ERRORS as exc:
                self.notice.setText(str(exc))

    def export_file(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export package", self.package["id"] + ".apcontent",
                                              "AniPresence (*.apcontent)")
        if path and self.current_account():
            try:
                atomic_write(path, creative.encode(self.package))
                self.notice.setText("Exported package.")
            except _ERRORS as exc:
                self.notice.setText(str(exc))
