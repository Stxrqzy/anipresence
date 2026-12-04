"""Versioned, credential-free backups and additive conflict-preserving restoration."""
import copy
import json
import math
import os
import re
import tempfile
import time
import zipfile
from dataclasses import asdict
from pathlib import Path

from .. import __version__
from ..config import Config
from ..credentials import redact_credentials, SECRET_FIELDS
from .private_store import PrivateStore
from .media import MediaKey, ReadingPosition

MAX_BYTES = 100_000_000
PREFERENCES = {
    "theme", "artwork_theme", "accent", "font_family", "compact", "ui_layout", "sidebar_hidden", "sidebar_mode",
    "sidebar_order", "sidebar_hidden_pages", "performance_profile", "tv_mode", "controller_navigation",
    "dashboard_order", "dashboard_hidden", "dashboard_layouts", "dashboard_migrated", "spoiler_profiles",
    "spoiler_protection", "spoiler_synopsis", "spoiler_episode_titles", "spoiler_episode_images", "spoiler_episode_descriptions",
    "taste_profiles", "franchise_orders", "mini_companion", "smooth_animations", "glass_effects",
    "hotkey_toggle", "hotkey_pause", "hotkey_clear", "hotkey_next", "hotkey_bookmark",
    "hotkey_incognito", "touch_mode", "incognito_profiles", "episode_views", "spoiler_arc_names",
    "spoiler_arc_artwork", "spoiler_arc_descriptions", "tmdb_arc_airing_hours",
    "tmdb_arc_completed_days", "tmdb_arc_negative_hours",
}
COLLECTIONS = {
    "reading", "journal", "bookmarks", "collections", "guides", "guides_revisions", "guide_progress",
    "queue", "queue_controls", "library_meta", "workspace", "franchise_routes", "notifications",
    "evidence", "library_filters", "taste",
    "arcs", "integrations",
}
HISTORY_NAME = re.compile(r"(?:watchlog|recent)(?:-[\w]+)?\.json", re.UNICODE)


def scrub(value):
    if isinstance(value, str):
        return redact_credentials(value)
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k not in SECRET_FIELDS and k != "protected_credentials"}
    return value


def create_backup(cfg, directory, target):
    directory, target = Path(directory), Path(target)
    with cfg._lock:
        preferences = {k: copy.deepcopy(getattr(cfg.data, k)) for k in PREFERENCES}
        accounts = list(dict.fromkeys([*cfg.data.anilist_accounts, cfg.data.anilist_username]))
    store = PrivateStore(directory / "private.sqlite3", "")
    with store.connect() as db:
        db.execute("BEGIN")
        documents = [dict(row, body=json.loads(row["body"])) for row in db.execute("SELECT * FROM documents")
                     if row["collection"] in COLLECTIONS]
        sessions = [dict(row) for row in db.execute("SELECT * FROM reading_sessions")]
    histories = {}
    for path in directory.glob("*.json"):
        if HISTORY_NAME.fullmatch(path.name):
            histories[path.name] = json.loads(path.read_text(encoding="utf-8"))
    manifest = scrub({"schema": 1, "app_version": __version__, "created": time.time(),
                      "preferences": preferences, "accounts": accounts, "documents": documents,
                      "reading_sessions": sessions, "histories": histories})
    raw = json.dumps(manifest, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise ValueError("Backup exceeds the 100 MB uncompressed limit")
    validate_backup(manifest)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".tmp") as stream:
            temporary = Path(stream.name)
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("backup.json", raw)
        os.replace(temporary, target)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    return summary(manifest)


def summary(manifest):
    return {"documents": len(manifest["documents"]), "sessions": len(manifest["reading_sessions"]),
            "histories": len(manifest["histories"]), "accounts": len([a for a in manifest["accounts"] if a])}


def valid_owner(owner):
    return owner == "local" or isinstance(owner, str) and bool(re.fullmatch(r"[a-f0-9]{64}", owner))


def validate_backup(value):
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise ValueError("Unsupported backup schema")
    prefs = value.get("preferences")
    if not isinstance(prefs, dict) or set(prefs)-PREFERENCES:
        raise ValueError("Unsupported or credential-bearing backup preferences")
    defaults = asdict(Config())
    for key, setting in prefs.items():
        if type(setting) is not type(defaults[key]):
            raise ValueError(f"Invalid preference: {key}")
    from .dashboard import validate_layout
    for layout in prefs.get("dashboard_layouts", {}).values():
        validate_layout(layout)
    if any(level not in {"off", "standard", "strict"} for level in prefs.get("spoiler_profiles", {}).values()):
        raise ValueError("Invalid spoiler settings")
    accounts = value.get("accounts")
    if (not isinstance(accounts, list) or len(accounts) > 500
            or any(not isinstance(a, str) or len(a) > 100 or any(ord(c) < 32 for c in a) for a in accounts)):
        raise ValueError("Invalid backup accounts")
    documents, sessions, histories = value.get("documents"), value.get("reading_sessions"), value.get("histories")
    if not isinstance(documents, list) or not isinstance(sessions, list) or len(documents)+len(sessions) > 500000:
        raise ValueError("Invalid backup records")
    seen = set()
    for row in documents:
        if not isinstance(row, dict):
            raise ValueError("Invalid document")
        owner, collection, identity, body = (row.get(k) for k in ("owner", "collection", "identity", "body"))
        if (not valid_owner(owner) or collection not in COLLECTIONS or not isinstance(identity, str)
                or not 1 <= len(identity) <= 200 or not isinstance(body, dict)
                or type(row.get("revision")) is not int or row["revision"] < 1
                or type(row.get("updated")) not in (int, float) or not math.isfinite(row["updated"])):
            raise ValueError("Invalid document boundary")
        key = owner, collection, identity
        if key in seen:
            raise ValueError("Duplicate backup document")
        seen.add(key); PrivateStore._encode(body)
        if collection == "arcs":
            from .arcs import validate
            validate(body)
            if identity != str(body["anilist_id"]):
                raise ValueError("Invalid arc correction identity")
        elif collection == "integrations":
            from .integrations import validate
            package = validate(body.get("package"))
            if identity != package["id"] or type(body.get("enabled")) is not bool:
                raise ValueError("Invalid installed integration")
            if body.get("previous"):
                validate(body["previous"])
        elif collection == "bookmarks":
            from .bookmarks import validate_bookmark
            validate_bookmark(body)
        elif collection == "collections":
            from .collections import validate_collection
            validate_collection(body)
        elif collection in {"guides", "guides_revisions"}:
            from .legacy_guides import validate_guide
            validate_guide(body)
        elif collection == "evidence":
            from .legacy_evidence import validate_span
            spans = body.get("spans", [])
            if not isinstance(spans, list) or len(spans) > 1000:
                raise ValueError("Invalid archived evidence")
            for span in spans:
                validate_span(span)
        elif collection == "reading":
            MediaKey("MANGA", body.get("anilist_id")); ReadingPosition(body.get("chapter", ""), body.get("volume", ""))
    for row in sessions:
        if not isinstance(row, dict) or not valid_owner(row.get("owner")):
            raise ValueError("Invalid reading session owner")
        if any(row.get(key, 1) not in (0, 1) for key in ("history_visible", "statistics_visible")):
            raise ValueError("Invalid reading privacy flags")
        if MediaKey.parse(row.get("media", "")).kind.value != "MANGA":
            raise ValueError("Invalid reading session media")
        ReadingPosition(row.get("chapter", ""), row.get("volume", ""))
        if (not isinstance(row.get("session"), str) or not 1 <= len(row["session"]) <= 100
                or row.get("provenance") not in {"measured", "manual"} or row.get("completed") not in (0, 1)
                or any(type(row.get(k)) not in (float, int) or not math.isfinite(row[k]) for k in ("started", "ended", "seconds"))
                or not 0 <= row["seconds"] <= row["ended"]-row["started"] or row["started"] < 0):
            raise ValueError("Invalid reading session")
    if not isinstance(histories, dict) or len(histories) > 1000:
        raise ValueError("Invalid history bundle")
    for name, data in histories.items():
        if not HISTORY_NAME.fullmatch(name) or "/" in name or "\\" in name:
            raise ValueError("Invalid history filename")
        if name.startswith("recent"):
            if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
                raise ValueError("Invalid recent history")
        else:
            if not isinstance(data, dict):
                raise ValueError("Invalid watch history")
            for field in ("days", "titles", "activity", "sections", "local_episodes", "progress_edits"):
                if field in data and not isinstance(data[field], dict):
                    raise ValueError("Invalid watch history field")
            if any(type(n) not in (float, int) or not math.isfinite(n) or n < 0 for n in data.get("days", {}).values()):
                raise ValueError("Invalid playback time")
    return value


def read_backup(path):
    with zipfile.ZipFile(path) as archive:
        if archive.namelist() != ["backup.json"] or archive.getinfo("backup.json").file_size > MAX_BYTES:
            raise ValueError("Invalid backup archive or size")
        with archive.open("backup.json") as stream:
            raw = stream.read(MAX_BYTES+1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Backup is too large")
    return validate_backup(json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid number"))))


def restore_backup(cfg, directory, manifest, restore_preferences=True):
    """Insert absent identities only. Existing records/files and all sync jobs win."""
    validate_backup(manifest)
    directory = Path(directory); store = PrivateStore(directory / "private.sqlite3", "")
    inserted = skipped = 0
    created = []
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            for row in manifest["documents"]:
                changed = db.execute("INSERT OR IGNORE INTO documents VALUES(?,?,?,?,?,?)",
                    (row["owner"], row["collection"], row["identity"], row["revision"], row["updated"], store._encode(row["body"]))).rowcount
                inserted += changed; skipped += not changed
            fields = ("owner", "session", "media", "chapter", "volume", "started", "ended", "seconds", "completed", "provenance")
            for row in manifest["reading_sessions"]:
                changed = db.execute("INSERT OR IGNORE INTO reading_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                                     (*tuple(row[k] for k in fields), row.get("history_visible", 1),
                                      row.get("statistics_visible", 1))).rowcount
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
            cfg.set(**(manifest["preferences"] if restore_preferences else {}), anilist_accounts=accounts)
        except Exception:
            for path in created:
                path.unlink(missing_ok=True)
            raise
    return {"inserted": inserted, "skipped": skipped, "histories": len(created)}
