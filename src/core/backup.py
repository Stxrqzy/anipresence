"""Versioned, credential-free backups and additive conflict-preserving restoration."""
import copy
import json
import os
import re
import tempfile
import time
import zipfile
import hashlib
import io
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from .. import __version__
from ..credentials import credential_values, redact_credentials, SECRET_FIELDS
from .private_store import PrivateStore
from .backup_schema import validate_backup, COLLECTIONS as ACTIVE_COLLECTIONS
from .migrations.backup_v2 import split_legacy_backup, recover_legacy_backup
from .migrations.backup_file import read_bundle, _write_new, ACTIVE, LEGACY, MAX_BUNDLE

MAX_BYTES = 100_000_000
PREFERENCES = {
    "theme", "artwork_theme", "accent", "font_family", "compact", "ui_layout", "sidebar_hidden", "sidebar_mode",
    "day_start", "night_start", "text_scale", "interface_radius", "panel_opacity",
    "navigation_layout", "sidebar_order", "sidebar_hidden_pages", "performance_profile", "tv_mode", "controller_navigation",
    "dashboard_order", "dashboard_hidden", "dashboard_layouts", "dashboard_migrated", "spoiler_profiles",
    "spoiler_protection", "spoiler_synopsis", "spoiler_episode_titles", "spoiler_episode_images", "spoiler_episode_descriptions",
    "taste_profiles", "franchise_orders", "mini_companion", "smooth_animations", "glass_effects",
    "hotkey_toggle", "hotkey_pause", "hotkey_clear", "hotkey_next", "hotkey_bookmark",
    "hotkey_incognito", "touch_mode", "incognito_profiles", "shortcuts",
}
COLLECTIONS = {
    "reading", "journal", "bookmarks", "collections", "guides", "guides_revisions", "guide_progress",
    "queue", "queue_controls", "library_meta", "workspace", "franchise_routes", "notifications",
    "evidence", "library_filters", "taste",
    "arcs", "integrations",
}
HISTORY_NAME = re.compile(r"(?:watchlog|recent)(?:-[\w]+)?\.json", re.UNICODE)


@dataclass(frozen=True)
class BackupContents:
    manifest: dict
    legacy: dict | None = None
    recoveries: dict = field(default_factory=dict)


def contents(value):
    """Validate before touching any profile; raw schema-1 input is split offline."""
    if isinstance(value, BackupContents):
        bundle = copy.deepcopy(value)
    elif isinstance(value, dict) and value.get("schema") == 1:
        bundle = BackupContents(*split_legacy_backup(value))
    else:
        bundle = BackupContents(copy.deepcopy(value))
    validate_backup(bundle.manifest)
    if bundle.legacy is not None:
        recover_legacy_backup(bundle.manifest, bundle.legacy)
    elif "legacy_archive" in bundle.manifest:
        raise ValueError("The referenced recovery archive is missing")
    if list(bundle.recoveries) != bundle.manifest.get("recovery_archives", []):
        raise ValueError("Recovery archive references do not match members")
    encoded_sizes = [len(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())
                     for value in (bundle.manifest, bundle.legacy) if value is not None]
    if any(size > MAX_BYTES for size in encoded_sizes) or sum(encoded_sizes) > MAX_BUNDLE:
        raise ValueError("Backup exceeds the expanded size limit")
    budget = [MAX_BUNDLE-sum(encoded_sizes)]
    for digest, raw in bundle.recoveries.items():
        if not isinstance(raw, bytes) or len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Invalid recovery archive bytes")
        budget[0] -= len(raw)
        active, legacy = read_bundle(io.BytesIO(raw), _budget=budget, _nested=True)
        if active.get("schema") != 2 or legacy is None:
            raise ValueError("Recovery archive must be a converted legacy backup")
    return bundle


def recovery_bytes(active, legacy):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in ((ACTIVE, active), (LEGACY, legacy)):
            # Stable timestamps make repeated exports deduplicate the same archive.
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, json.dumps(value, ensure_ascii=False, allow_nan=False,
                                             sort_keys=True, separators=(",", ":")).encode())
    raw = stream.getvalue()
    read_bundle(io.BytesIO(raw))
    return raw


def profile_recoveries(cfg, store, accounts):
    """Carry verified archival data forward without restoring it into active data."""
    from .migrations.startup import prepare_database, prepare_preferences
    from .migrations.preferences_v1 import _read, _verify_archive
    recoveries = {}
    budget = [MAX_BUNDLE]
    for path in sorted((store.path.parent / "legacy/imports").glob("*.anipresence")):
        if len(recoveries) >= 1000 or path.stat().st_size > min(MAX_BYTES, budget[0]):
            raise ValueError("Too many or oversized recovery archives")
        raw = path.read_bytes()
        budget[0] -= len(raw)
        active, legacy = read_bundle(io.BytesIO(raw), _budget=budget, _nested=True)
        if active.get("schema") != 2 or legacy is None:
            raise ValueError("Invalid imported recovery archive")
        recoveries[hashlib.sha256(raw).hexdigest()] = raw
    migration = prepare_database(store.path)
    documents, sessions, preferences = [], [], {}
    archived_size = 0
    if migration:
        from .migrations.reading_v1 import sqlite_uri
        with closing(sqlite3.connect(sqlite_uri(migration["archive"]), uri=True)) as db:
            for table, original in db.execute("SELECT table_name,original FROM records ORDER BY table_name,row_key"):
                row = json.loads(original)
                if table == "documents" and row["collection"] in COLLECTIONS:
                    archived_size += len(original.encode())
                    documents.append(dict(row, body=json.loads(row["body"])))
                elif table == "reading_sessions":
                    archived_size += len(original.encode())
                    sessions.append(row)
                if archived_size > MAX_BYTES:
                    raise ValueError("Archived profile data exceeds the backup size limit")
    preference_archive = prepare_preferences(cfg.path)
    if preference_archive:
        _, receipt = _read(preference_archive["archive"])
        _verify_archive(receipt)
        preferences = {key: value for key, value in receipt["fields"].items() if key in PREFERENCES}
    if documents or sessions or preferences:
        original = scrub({"schema": 1, "app_version": __version__, "created": 0, "accounts": accounts,
                          "preferences": preferences, "documents": documents, "reading_sessions": sessions, "histories": {}},
                         credential_values(cfg.data))
        raw = recovery_bytes(*split_legacy_backup(original))
        budget[0] -= len(raw)
        read_bundle(io.BytesIO(raw), _budget=budget, _nested=True)
        recoveries[hashlib.sha256(raw).hexdigest()] = raw
    if len(recoveries) > 1000:
        raise ValueError("Too many recovery archives")
    return dict(sorted(recoveries.items()))


def scrub(value, credentials=None):
    # Do not rewrite unrelated profile data using secrets remembered by a
    # previously opened configuration (e.g. a password equal to a cycle name).
    if isinstance(value, str):
        return redact_credentials(value, credentials=credentials)
    if isinstance(value, list):
        return [scrub(v, credentials) for v in value]
    if isinstance(value, dict):
        return {k: scrub(v, credentials) for k, v in value.items() if k not in SECRET_FIELDS and k != "protected_credentials"}
    return value


def portable_body(row):
    body = dict(row["body"])
    if row["collection"] == "integrations":
        body.pop("pending", None)
        if body.get("origin") == "development":
            body["enabled"] = False
    elif row["collection"] == "workspace" and row["identity"] == "extension_preferences":
        body.pop("developer", None)
    return body


def create_backup(cfg, directory, target):
    directory, target = Path(directory), Path(target)
    with cfg._lock:
        credentials = credential_values(cfg.data)
        preferences = {k: copy.deepcopy(getattr(cfg.data, k)) for k in PREFERENCES}
        accounts = list(dict.fromkeys([*cfg.data.anilist_accounts, cfg.data.anilist_username]))
    store = PrivateStore(directory / "private.sqlite3", "")
    with store.connect() as db:
        db.execute("BEGIN")
        documents, document_bytes = [], 0
        for row in db.execute("SELECT * FROM documents"):
            if row["collection"] not in ACTIVE_COLLECTIONS:
                continue
            document_bytes += len(row["body"].encode())
            if document_bytes > MAX_BYTES or len(documents) >= 500000:
                raise ValueError("Profile documents exceed the backup size limit")
            document = dict(row, body=json.loads(row["body"]))
            document["body"] = portable_body(document)
            documents.append(document)
    histories, history_bytes = {}, 0
    for path in directory.glob("*.json"):
        if HISTORY_NAME.fullmatch(path.name):
            remaining = MAX_BYTES-document_bytes-history_bytes
            if path.stat().st_size > remaining:
                raise ValueError("Profile history exceeds the backup size limit")
            with path.open("rb") as stream:
                raw = stream.read(remaining+1)
            history_bytes += len(raw)
            if len(raw) > remaining:
                raise ValueError("Profile history exceeds the backup size limit")
            histories[path.name] = json.loads(raw)
    manifest = scrub({"schema": 2, "app_version": __version__, "created": time.time(),
                      "preferences": preferences, "accounts": accounts, "documents": documents,
                      "histories": histories}, credentials)
    recoveries = profile_recoveries(cfg, store, accounts)
    if recoveries:
        manifest["recovery_archives"] = list(recoveries)
    bundle = contents(BackupContents(manifest, recoveries=recoveries))
    members = {ACTIVE: bundle.manifest}
    raw = {name: json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
           for name, value in members.items()}
    raw.update({"legacy/recovery-"+digest+".anipresence": data for digest, data in recoveries.items()})
    if any(len(value) > MAX_BYTES for value in raw.values()):
        raise ValueError("Backup member exceeds the 100 MB uncompressed limit")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".tmp") as stream:
            temporary = Path(stream.name)
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, value in raw.items():
                archive.writestr(name, value)
        read_bundle(temporary, include_recoveries=True)
        os.replace(temporary, target)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    return summary(bundle)


def summary(value):
    bundle = contents(value)
    manifest, legacy = bundle.manifest, bundle.legacy or {}
    documents = len(legacy.get("documents", []))
    sessions = len(legacy.get("reading_sessions", []))
    for raw in bundle.recoveries.values():
        _, archive = read_bundle(io.BytesIO(raw))
        documents += len(archive["documents"])
        sessions += len(archive["reading_sessions"])
    return {"documents": len(manifest["documents"]),
            "archived_documents": documents,
            "archived_sessions": sessions,
            "recovery_archives": len(bundle.recoveries) + int(bundle.legacy is not None),
            "histories": len(manifest["histories"]), "accounts": len([a for a in manifest["accounts"] if a])}


def read_backup(path):
    manifest, legacy, recoveries = read_bundle(path, include_recoveries=True)
    return contents(manifest if manifest.get("schema") == 1 else BackupContents(manifest, legacy, recoveries))


def preserve_recovery(directory, bundle):
    """Persist a complete reconstructable import before any active writes.

    Digest-addressed bundles are deliberately outside private.sqlite3. Repeated
    imports verify/reuse them; a failed restore may leave this harmless recovery
    copy, but never installs its documents, sessions or synchronization jobs.
    """
    paths = []
    from .migrations.preferences_v1 import _new_file
    for digest, raw in bundle.recoveries.items():
        path = Path(directory) / "legacy" / "imports" / (digest+".anipresence")
        if not path.exists():
            try:
                _new_file(path, raw)
            except FileExistsError:
                pass
        if path.stat().st_size != len(raw) or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Recovery destination contains different data")
        paths.append(str(path))
    if bundle.legacy is None:
        return paths
    path = Path(directory) / "legacy" / "imports" / (bundle.legacy["sha256"]+".anipresence")
    if not path.exists():
        try:
            _write_new(path, {ACTIVE: bundle.manifest, LEGACY: bundle.legacy})
        except FileExistsError:
            pass
    active, legacy = read_bundle(path)
    if active != bundle.manifest or legacy != bundle.legacy:
        raise ValueError("Recovery destination contains different data")
    return [*paths, str(path)]


def restore_backup(cfg, directory, manifest, restore_preferences=True):
    """Insert absent identities only. Existing records/files and all sync jobs win."""
    bundle = contents(manifest)
    recovery = preserve_recovery(directory, bundle)
    manifest = bundle.manifest
    directory = Path(directory); store = PrivateStore(directory / "private.sqlite3", "")
    inserted = skipped = 0
    created = []
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            for row in manifest["documents"]:
                changed = db.execute("INSERT OR IGNORE INTO documents VALUES(?,?,?,?,?,?)",
                    (row["owner"], row["collection"], row["identity"], row["revision"], row["updated"], store._encode(portable_body(row)))).rowcount
                inserted += changed; skipped += not changed
            for name, data in manifest["histories"].items():
                path = directory / name
                try:
                    with path.open("x", encoding="utf-8") as stream:
                        created.append(path)
                        json.dump(data, stream, ensure_ascii=False, allow_nan=False)
                except FileExistsError:
                    skipped += 1
            accounts = list(dict.fromkeys([*cfg.data.anilist_accounts, *(a for a in manifest["accounts"] if a)]))
            # Older archives can contain validated preferences retired from Config.
            preferences = {k: v for k, v in manifest["preferences"].items() if k in PREFERENCES}
            cfg.set(**(preferences if restore_preferences else {}), anilist_accounts=accounts)
        except Exception:
            for path in created:
                path.unlink(missing_ok=True)
            raise
    return {"inserted": inserted, "skipped": skipped, "histories": len(created),
            "recovery_archive": recovery[0] if recovery else None, "recovery_archives": recovery}
