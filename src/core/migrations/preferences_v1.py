"""Offline reading-preference archival with restartable atomic JSON replacement.

The app must be stopped; development startup invokes this before configuration writers.
Only changed UI/reading preference fields enter the archive; credentials remain
in the configuration and are neither decrypted nor copied to the archive.
"""
import copy
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from .reading_v1 import MigrationError, encode

MIGRATION = "anime-only-preferences-v1"
REMOVED_SECTIONS = {"reading", "chapters"}
FLAGS = {"reading_measurement_enabled", "reading_presence_enabled"}
FIELDS = FLAGS | {"current_tab", "sidebar_order", "sidebar_hidden_pages",
                  "dashboard_order", "dashboard_hidden", "dashboard_layouts"}
MAX_CONFIG = 8_000_000


def _list(value, key):
    if not isinstance(value, list) or len(value) > 1000:
        raise MigrationError("Invalid legacy preference: "+key)
    return value


def transform_preferences(value):
    if not isinstance(value, dict):
        raise MigrationError("Configuration preferences must be an object")
    result = copy.deepcopy(value)
    for key in FLAGS:
        result.pop(key, None)
    # Reading was introduced after the navigation-v2 Browse insertion.
    navigation = result.get("navigation_version", 2)
    if type(navigation) is not int or navigation < 1:
        raise MigrationError("Invalid legacy navigation version")
    if navigation >= 2 and result.get("current_tab") == 7:
        result["current_tab"] = 0
    for key in ("sidebar_order", "sidebar_hidden_pages"):
        if key in result:
            items = _list(result[key], key)
            if any(type(item) is not int for item in items):
                raise MigrationError("Invalid legacy sidebar indices")
            result[key] = [item for item in items if item != 7]
    for key in ("dashboard_order", "dashboard_hidden"):
        if key in result:
            items = _list(result[key], key)
            if any(not isinstance(item, str) for item in items):
                raise MigrationError("Invalid legacy dashboard sections")
            result[key] = [item for item in items if item not in REMOVED_SECTIONS]
    if "dashboard_layouts" in result:
        layouts = result["dashboard_layouts"]
        if not isinstance(layouts, dict) or len(layouts) > 500:
            raise MigrationError("Invalid account dashboard layouts")
        for layout in layouts.values():
            if not isinstance(layout, dict):
                raise MigrationError("Invalid account dashboard layout")
            for key in ("order", "hidden", "pinned"):
                if key in layout:
                    items = _list(layout[key], key)
                    if any(not isinstance(item, str) for item in items):
                        raise MigrationError("Invalid legacy dashboard sections")
                    layout[key] = [item for item in items if item not in REMOVED_SECTIONS]
            for key in ("sizes", "densities"):
                if key in layout:
                    if not isinstance(layout[key], dict):
                        raise MigrationError("Invalid dashboard display preferences")
                    layout[key] = {name: setting for name, setting in layout[key].items() if name not in REMOVED_SECTIONS}
    changes = {key: copy.deepcopy(value[key]) for key in FIELDS
               if key in value and (key not in result or value[key] != result[key])}
    return result, changes


def _read(path):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_CONFIG:
        raise MigrationError("Configuration/archive is missing or oversized")
    raw = path.read_bytes()
    try:
        from anipresence_sdk.validation import read_json
        value = read_json(raw, MAX_CONFIG)
    except ValueError as exc:
        raise MigrationError("Invalid configuration/archive JSON") from exc
    if not isinstance(value, dict):
        raise MigrationError("Configuration/archive must be an object")
    return raw, value


def _new_file(path, raw):
    """Atomically expose a fully written file without overwriting any destination."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".migration-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.link(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def _verify_archive(value):
    if (set(value) != {"schema", "migration", "before", "after", "fields", "sha256"}
            or value["schema"] != 1 or value["migration"] != MIGRATION
            or not isinstance(value["fields"], dict) or set(value["fields"])-FIELDS
            or any(not isinstance(value[key], str) or not re.fullmatch(r"[a-f0-9]{64}", value[key])
                   for key in ("before", "after", "sha256"))):
        raise MigrationError("Invalid preference archive")
    content = {key: item for key, item in value.items() if key != "sha256"}
    if hashlib.sha256(encode(content).encode()).hexdigest() != value["sha256"]:
        raise MigrationError("Preference archive integrity check failed")
    return value


def archive_preferences(path, archive_path=None, *, checkpoint=None):
    path = Path(path).resolve()
    archive = Path(archive_path).resolve() if archive_path else path.parent / "legacy/preferences-v1.json"
    if path == archive:
        raise MigrationError("Preference archive must be separate from the active configuration")
    signal = checkpoint or (lambda _: None)
    original, value = _read(path)
    transformed, changes = transform_preferences(value)
    raw = (encode(transformed)+"\n").encode()
    before, after = hashlib.sha256(original).hexdigest(), hashlib.sha256(raw).hexdigest()
    if archive.exists():
        _, receipt = _read(archive)
        _verify_archive(receipt)
        if before == receipt["after"] or not changes:
            return {"archive": str(archive), "fields": len(receipt["fields"]), "already_applied": True}
        if before != receipt["before"] or after != receipt["after"]:
            raise MigrationError("Configuration changed since archival; original files retained")
    else:
        receipt = {"schema": 1, "migration": MIGRATION, "before": before, "after": after, "fields": changes}
        receipt["sha256"] = hashlib.sha256(encode(receipt).encode()).hexdigest()
        _new_file(archive, (encode(receipt)+"\n").encode())
    signal("archived")
    # The caller must stop writers. Detect an accidental concurrent update before
    # replacement rather than overwriting newly saved credentials/preferences.
    if hashlib.sha256(path.read_bytes()).hexdigest() != before:
        raise MigrationError("Configuration changed during migration; retry with the app stopped")
    from anipresence_sdk.packages import atomic_write
    atomic_write(path, raw)
    signal("replaced")
    return {"archive": str(archive), "fields": len(changes), "already_applied": False}


def recover_preferences(path, archive_path, destination):
    source, archive, destination = (Path(item).resolve() for item in (path, archive_path, destination))
    if destination.exists() or destination in {source, archive}:
        raise MigrationError("Recovery requires a new configuration destination")
    _, value = _read(source)
    _, receipt = _read(archive)
    _verify_archive(receipt)
    # Preserve the caller's current anime preferences and credential envelope.
    value.update(copy.deepcopy(receipt["fields"]))
    _new_file(destination, (encode(value)+"\n").encode())
    return {"destination": str(destination), "restored_fields": len(receipt["fields"])}
