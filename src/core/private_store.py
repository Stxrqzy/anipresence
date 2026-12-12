"""Additive, transactional local data. Every operation is bound to one account.

No credentials or existing anime JSON files are copied into this database.
Connections are short-lived so workers never share SQLite thread ownership.
"""
import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from contextlib import nullcontext
from functools import wraps
from pathlib import Path

SCHEMA_VERSION = 5
MAX_DOCUMENT_BYTES = 512_000


def account_key(account):
    if not isinstance(account, str):
        raise ValueError("Invalid account")
    name = account.strip().casefold()
    return hashlib.sha256(name.encode("utf-8")).hexdigest() if name else "local"


class RevisionConflict(ValueError):
    pass


def privacy_atomic(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        from .privacy import service_for
        target = self if hasattr(self, "path") else self.store
        service = service_for(target.path)
        with service.lock if service else nullcontext():
            return method(self, *args, **kwargs)
    return call


class PrivateStore:
    def __init__(self, path, account):
        self.path = Path(path)
        self.account = account
        self.owner = account_key(account)
        from .privacy import service_for
        service = service_for(path)
        self.privacy_epoch = service.epoch if service else None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        from .migrations.startup import prepare_database
        prepare_database(self.path, verify_archive=False)
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ValueError("This private data was created by a newer AniPresence version")
            if version == SCHEMA_VERSION:
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if {"documents", "outbox", "sync_leases", "anime_sync"} <= tables:
                    return
            db.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    owner TEXT NOT NULL, collection TEXT NOT NULL, identity TEXT NOT NULL,
                    revision INTEGER NOT NULL, updated REAL NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY(owner, collection, identity));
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
            """)
            if version != SCHEMA_VERSION:
                db.execute("BEGIN IMMEDIATE")
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _encode(body):
        encoded = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > MAX_DOCUMENT_BYTES:
            raise ValueError("Document is too large")
        return encoded

    def get(self, collection, identity):
        with self.connect() as db:
            row = db.execute("SELECT body,revision FROM documents WHERE owner=? AND collection=? AND identity=?",
                             (self.owner, collection, identity)).fetchone()
            return {"body": json.loads(row["body"]), "revision": row["revision"]} if row else None

    def list(self, collection, limit=200, offset=0):
        with self.connect() as db:
            rows = db.execute("""SELECT identity,body,revision FROM documents
                WHERE owner=? AND collection=? ORDER BY updated DESC,identity LIMIT ? OFFSET ?""",
                              (self.owner, collection, max(1, min(500, int(limit))), max(0, int(offset)))).fetchall()
            return [{"identity": r["identity"], "body": json.loads(r["body"]),
                     "revision": r["revision"]} for r in rows]

    def allowed(self, capability):
        from .privacy import service_for
        service = service_for(self.path)
        return not service or ((self.privacy_epoch is None or self.privacy_epoch == service.epoch)
                               and not service.blocked(capability, self.account))

    @privacy_atomic
    def put(self, collection, identity, body, expected=None, enqueue=None, cancel_pending=False, keep_revision=False, attached=None):
        """Write data and optional sync intent atomically; old acknowledgements cannot erase new edits."""
        if collection in {"journal", "bookmarks", "playback", "viewing_cycles", "reactions", "soundtracks"} and not self.allowed("history"):
            raise ValueError("Incognito prevents saving activity, or the privacy state changed.")
        if collection == "notifications" and not self.allowed("notifications"):
            raise ValueError("Notifications suppressed by privacy settings.")
        if enqueue is not None and not self.allowed("sync"):
            raise ValueError("Incognito prevents creating synchronization jobs.")
        if not collection or not identity or len(collection) > 50 or len(identity) > 200:
            raise ValueError("Invalid document identity")
        encoded = self._encode(body)
        pending = self._encode(enqueue) if enqueue is not None else None
        attachments = {}
        for name, value in (attached or {}).items():
            if not isinstance(name, str) or not name or len(name) > 50 or name == collection:
                raise ValueError("Invalid attached document collection")
            attachments[name] = self._encode(value)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT revision,body FROM documents WHERE owner=? AND collection=? AND identity=?",
                             (self.owner, collection, identity)).fetchone()
            revision = row["revision"] if row else 0
            if expected is not None and expected != revision:
                raise RevisionConflict("This record changed. Reload before saving.")
            if keep_revision and row:
                db.execute("INSERT OR IGNORE INTO documents VALUES(?,?,?,?,?,?)",
                           (self.owner, collection+"_revisions", identity+":"+str(revision),
                            revision, time.time(), row["body"]))
            revision += 1
            db.execute("INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?,?)",
                       (self.owner, collection, identity, revision, time.time(), encoded))
            if pending is not None:
                db.execute("INSERT OR REPLACE INTO outbox(owner,identity,revision,body) VALUES(?,?,?,?)",
                           (self.owner, identity, revision, pending))
            elif cancel_pending:
                db.execute("DELETE FROM outbox WHERE owner=? AND identity=?", (self.owner, identity))
            for name, value in attachments.items():
                db.execute("""INSERT INTO documents VALUES(?,?,?,?,?,?)
                    ON CONFLICT(owner,collection,identity) DO UPDATE
                    SET revision=revision+1,updated=excluded.updated,body=excluded.body""",
                           (self.owner, name, identity, 1, time.time(), value))
            return revision

    def delete(self, collection, identity, expected):
        with self.connect() as db:
            result = db.execute("DELETE FROM documents WHERE owner=? AND collection=? AND identity=? AND revision=?",
                                (self.owner, collection, identity, expected))
            if not result.rowcount:
                raise RevisionConflict("This record changed. Reload before deleting.")

    def pending(self, now=None, prefix=None):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM outbox WHERE owner=? AND retry_at<=?"+
                              (" AND substr(identity,1,?)=?" if prefix is not None else "")+
                              " ORDER BY retry_at LIMIT 20",
                              (self.owner, time.time() if now is None else now,
                               *((len(prefix), prefix) if prefix is not None else ()))).fetchall()
            return [dict(r, body=json.loads(r["body"])) for r in rows]

    def acquire_sync(self):
        """Serialize account sync across workers and processes; crashed workers expire."""
        token, now = uuid.uuid4().hex, time.time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM sync_leases WHERE owner=? AND expires<?", (self.owner, now))
            result = db.execute("INSERT OR IGNORE INTO sync_leases VALUES(?,?,?)",
                                (self.owner, token, now+180))
            return token if result.rowcount else None

    def sync_current(self, token, identity, revision):
        if not self.allowed("sync"):
            return False
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            result = db.execute("UPDATE sync_leases SET expires=? WHERE owner=? AND token=? AND expires>?",
                                (time.time()+180, self.owner, token, time.time()))
            return bool(result.rowcount and db.execute(
                "SELECT 1 FROM outbox WHERE owner=? AND identity=? AND revision=?",
                (self.owner, identity, revision)).fetchone())

    def release_sync(self, token):
        with self.connect() as db:
            db.execute("DELETE FROM sync_leases WHERE owner=? AND token=?", (self.owner, token))

    def has_pending(self, identity):
        with self.connect() as db:
            return bool(db.execute("SELECT 1 FROM outbox WHERE owner=? AND identity=?",
                                   (self.owner, identity)).fetchone())

    def acknowledge(self, identity, revision):
        with self.connect() as db:
            db.execute("DELETE FROM outbox WHERE owner=? AND identity=? AND revision=?",
                       (self.owner, identity, revision))

    def retry(self, identity, revision, error):
        with self.connect() as db:
            db.execute("""UPDATE outbox SET attempts=attempts+1,
                retry_at=?+min(3600,30*(1 << min(attempts,7))),error=?
                WHERE owner=? AND identity=? AND revision=?""",
                        (time.time(), str(error)[:500], self.owner, identity, revision))
