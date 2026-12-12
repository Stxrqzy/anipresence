"""Synthetic schema-4 rows for migration tests, never a runtime reading service."""
from pathlib import Path
from src.core.private_store import PrivateStore, account_key


class LegacyStore(PrivateStore):
    """Create the historical schema explicitly; production never uses this class."""
    def __init__(self, path, account):
        self.path, self.account, self.owner = Path(path), account, account_key(account)
        self.privacy_epoch = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    owner TEXT NOT NULL, collection TEXT NOT NULL, identity TEXT NOT NULL,
                    revision INTEGER NOT NULL, updated REAL NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY(owner, collection, identity));
                CREATE TABLE IF NOT EXISTS reading_sessions (
                    owner TEXT NOT NULL, session TEXT NOT NULL, media TEXT NOT NULL,
                    chapter TEXT NOT NULL, volume TEXT NOT NULL, started REAL NOT NULL,
                    ended REAL NOT NULL, seconds REAL NOT NULL, completed INTEGER NOT NULL,
                    provenance TEXT NOT NULL, history_visible INTEGER NOT NULL DEFAULT 1,
                    statistics_visible INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(owner, session));
                CREATE INDEX IF NOT EXISTS reading_dates ON reading_sessions(owner, started);
                CREATE TABLE IF NOT EXISTS outbox (
                    owner TEXT NOT NULL, identity TEXT NOT NULL, revision INTEGER NOT NULL,
                    body TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                    retry_at REAL NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY(owner, identity));
                CREATE TABLE IF NOT EXISTS sync_leases (
                    owner TEXT PRIMARY KEY, token TEXT NOT NULL, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS anime_sync (
                    owner TEXT NOT NULL, identity INTEGER NOT NULL, revision INTEGER NOT NULL,
                    body TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0, retry_at REAL NOT NULL DEFAULT 0,
                    error TEXT NOT NULL DEFAULT '', PRIMARY KEY(owner, identity));
                PRAGMA user_version=4;
            """)


def add_session(store, session="old", *, media="anilist:MANGA:1", chapter="12.50", volume="",
                started=10, ended=40, seconds=30, history=1, statistics=1):
    with store.connect() as db:
        db.execute("INSERT INTO reading_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   (store.owner, session, media, chapter, volume, started, ended, seconds, 1,
                    "measured", history, statistics))


def sessions(store):
    with store.connect() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='reading_sessions'").fetchone():
            return []
        return [dict(row) for row in db.execute("SELECT * FROM reading_sessions WHERE owner=?", (store.owner,))]
