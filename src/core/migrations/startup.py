"""Restartable profile preparation, completed before configuration/UI workers."""
import hashlib
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

from .reading_v1 import MigrationError, SOURCE_VERSIONS, TARGET_VERSION, archive_reading, sqlite_uri
from .preferences_v1 import archive_preferences, _read, transform_preferences

_lock = threading.RLock()


def prepare_preferences(path):
    path = Path(path)
    if not path.exists():
        return None
    # Explicit configurations in the same directory must not share a receipt.
    name = ("preferences-v1.json" if path.name == "config.json" else
            "preferences-"+hashlib.sha256(path.name.encode()).hexdigest()[:16]+"-v1.json")
    with _lock:
        archive = path.parent / "legacy" / name
        if not archive.exists():
            _, original = _read(path)
            _, changes = transform_preferences(original)
            if not changes:
                return None
        return archive_preferences(path, archive)


def prepare_database(path, *, verify_archive=True):
    path = Path(path).resolve()
    if not path.exists():
        return None
    with _lock:
        with closing(sqlite3.connect(sqlite_uri(path), uri=True)) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            marker = (db.execute("SELECT archive FROM schema_migrations WHERE migration='anime-only-reading-v1'").fetchone()
                      if "schema_migrations" in tables else None)
        if version in SOURCE_VERSIONS:
            return archive_reading(path)
        if version > TARGET_VERSION:
            raise MigrationError("This private data was created by a newer AniPresence version")
        if version == TARGET_VERSION:
            if "reading_sessions" in tables:
                raise MigrationError("Anime-only database contains an unexpected legacy table")
            if verify_archive and marker:
                return archive_reading(path, marker[0])
            return None
        if version == 0 and not tables:
            return None
        raise MigrationError("Unsupported private database schema; original data retained")


def prepare_profile(config_path, database_path, *, checkpoint=None):
    """Each phase is durable/restartable; neither phase starts clients or workers."""
    signal = checkpoint or (lambda _: None)
    database = prepare_database(database_path)
    signal("database")
    preferences = prepare_preferences(config_path)
    signal("preferences")
    return {"database": database, "preferences": preferences}
