"""Recoverable schema-4 -> schema-5 reading archival.

Run before workers start, with the application stopped. Both databases use
SQLite's rollback journals and FULL synchronization: the attached archive,
rewrites, removals and version marker commit in one multi-database transaction.
No configuration credentials, history JSON or remote service is accessed.
"""
import copy
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

MIGRATION = "anime-only-reading-v1"
SOURCE_VERSIONS = {1, 2, 3, 4}
TARGET_VERSION = 5
ARCHIVE_VERSION = 1
READING_KEY = re.compile(r"^(?:library:)?anilist:MANGA:[1-9]\d*(?::.*)?$")
REFERENCE_FIELDS = ("media", "media_key", "target", "identity", "queue_id")
READING_COLLECTIONS = {"reading", "reading_revisions"}
MAX_DOCUMENT_BYTES = 2_000_000


class MigrationError(ValueError):
    pass


def reading_key(value):
    return isinstance(value, str) and bool(READING_KEY.fullmatch(value))


def reading_record(body):
    """Match typed references, never an arbitrary word in a title/private note."""
    return isinstance(body, dict) and (
        body.get("media_type") == "MANGA"
        or any(reading_key(body.get(key)) for key in REFERENCE_FIELDS))


def decode(raw):
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise MigrationError("Legacy document exceeds the migration limit")
    try:
        value = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError, RecursionError) as exc:
        raise MigrationError("Invalid legacy document; original data retained") from exc
    if not isinstance(value, dict):
        raise MigrationError("Legacy document must be an object; original data retained")
    return value


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _anime_rule(rule, depth=0):
    """Restrict a smart rule to anime without broadening negations/disjunctions."""
    if not isinstance(rule, dict) or depth > 8:
        raise MigrationError("Invalid legacy collection rule")
    if rule.get("group") in {"all", "any", "not"}:
        rules = rule.get("rules")
        if not isinstance(rules, list) or len(rules) > 100:
            raise MigrationError("Invalid legacy collection conditions")
        return dict(rule, rules=[_anime_rule(child, depth+1) for child in rules])
    if rule.get("field") != "media_type":
        return rule
    op, value = rule.get("op"), rule.get("value")
    if op == "exists" and type(value) is bool:
        matches = value
    elif op in {"eq", "ne", "contains"} and isinstance(value, str):
        matches = ("anime" != value.casefold() if op == "ne" else
                   value.casefold() in "anime" if op == "contains" else "anime" == value.casefold())
    else:
        raise MigrationError("Unsupported legacy media-type condition")
    return {"group": "all" if matches else "any", "rules": []}


def transform_document(collection, identity, body):
    """Return None for archival, or a copy retaining the anime portion.

    Every changed row is archived in full, including revision and raw JSON.
    Unknown document collections remain untouched unless explicitly typed as
    reading. Unknown mixed layouts fail closed rather than guessing.
    """
    if collection in READING_COLLECTIONS or reading_key(identity) or reading_record(body):
        return None
    if collection == "taste" and identity == "MANGA":
        return None
    result = copy.deepcopy(body)
    if collection == "bookmarks":
        result.pop("volume", None)
        result.pop("page", None)
    elif collection == "integrations":
        package = result.get("package")
        if isinstance(package, dict) and package.get("kind") == "reading-query":
            return None
        previous = result.get("previous")
        if isinstance(previous, dict) and previous.get("kind") == "reading-query":
            result["previous"] = None
    elif collection == "notifications" and result.get("action") == "reading":
        return None
    elif collection == "collections":
        members = result.get("members", [])
        if not isinstance(members, list):
            raise MigrationError("Invalid legacy collection membership")
        if any(reading_key(member) for member in members):
            result["members"] = [member for member in members if not reading_key(member)]
        if "rule" in result:
            result["rule"] = _anime_rule(result["rule"])
    elif collection in {"guides", "guides_revisions", "franchise_routes", "library_undo_parts"}:
        entries = result.get("entries", [])
        if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
            raise MigrationError("Invalid mixed legacy entries")
        if any(reading_record(entry) for entry in entries):
            result["entries"] = [entry for entry in entries if not reading_record(entry)]
    elif collection == "evidence":
        spans = result.get("spans", [])
        if not isinstance(spans, list) or any(not isinstance(span, dict) for span in spans):
            raise MigrationError("Invalid legacy evidence spans")
        if any(span.get("kind") == "adaptation" or reading_record(span) for span in spans):
            result["spans"] = [span for span in spans
                               if span.get("kind") != "adaptation" and not reading_record(span)]
    elif collection == "workspace" and identity == "queue":
        result.pop("reading_minutes", None)
    elif collection == "workspace" and identity == "palette":
        commands = result.get("commands", [])
        if not isinstance(commands, list):
            raise MigrationError("Invalid legacy command history")
        result["commands"] = [command for command in commands if not (
            isinstance(command, str) and command.strip().lower().split(" ", 1)[0] == "reading")]
    elif collection == "library_filters":
        if result.get("kind") == "MANGA":
            return None
        if result.get("kind") == "Combined":
            result["kind"] = "ANIME"
    return result


def sqlite_uri(path, mode="ro"):
    """Encode absolute local paths without loading the HTTP stack during startup."""
    path = Path(path)
    if not path.is_absolute():
        path = path.resolve()
    name = path.as_posix()
    if name.startswith("//"):
        return path.as_uri()+"?mode="+mode
    return "file:"+quote(name, safe="/:")+"?mode="+mode


def _connect(path, mode="rw"):
    db = sqlite3.connect(sqlite_uri(path, mode), uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def _tables(db, schema="main"):
    return {row[0] for row in db.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type='table'")}


def _archive_digest(db, schema="legacy"):
    digest = hashlib.sha256()
    for row in db.execute(f"SELECT migration,format,source_version,records,source_schema FROM {schema}.manifest ORDER BY migration"):
        digest.update(encode(list(row)).encode("utf-8"))
        digest.update(b"\n")
    for row in db.execute(f"SELECT table_name,row_key,original,action FROM {schema}.records ORDER BY table_name,row_key"):
        digest.update(encode(list(row)).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _rows(db, table, keys, batch_size=128):
    """Keyset batches allow writes without modifying an active SELECT cursor."""
    last = None
    while True:
        where = "" if last is None else f"WHERE ({','.join(keys)}) > ({','.join('?' for _ in keys)})"
        rows = db.execute(f"SELECT * FROM {table} {where} ORDER BY {','.join(keys)} LIMIT ?",
                          (*(() if last is None else last), batch_size)).fetchall()
        if not rows:
            return
        last = tuple(rows[-1][key] for key in keys)
        yield from rows


def _check_archive(db, marker, schema="legacy"):
    if not {"records", "manifest"} <= _tables(db, schema):
        raise MigrationError("Legacy archive is missing or incomplete")
    manifest = db.execute(f"SELECT * FROM {schema}.manifest WHERE migration=?", (MIGRATION,)).fetchone()
    if (not manifest or manifest["format"] != ARCHIVE_VERSION
            or manifest["sha256"] != marker["sha256"]
            or _archive_digest(db, schema) != marker["sha256"]
            or db.execute(f"SELECT count(*) FROM {schema}.records").fetchone()[0] != manifest["records"]):
        raise MigrationError("Legacy archive integrity check failed")
    return dict(manifest)


def archive_reading(path, archive_path=None, *, checkpoint=None):
    """Archive all accounts once. Returns counts; a failed operation rolls back.

    `checkpoint` is an optional fault-injection callback for migration tests.
    Startup and PrivateStore call this before upgrading an older database.
    """
    path = Path(path).resolve()
    archive = (Path(archive_path).resolve() if archive_path else
               path.parent / "legacy" / "reading-v1.sqlite3")
    if not path.is_file() or path == archive:
        raise MigrationError("An existing private database and separate archive are required")
    archive.parent.mkdir(parents=True, exist_ok=True)
    signal = checkpoint or (lambda stage: None)
    with closing(_connect(path)) as db:
        if db.execute("PRAGMA journal_mode").fetchone()[0].lower() != "delete":
            raise MigrationError("Stop the app and use rollback-journal mode before migration")
        db.execute("PRAGMA synchronous=FULL")
        current = db.execute("PRAGMA user_version").fetchone()[0]
        if current == TARGET_VERSION:
            if "schema_migrations" not in _tables(db):
                raise MigrationError("Schema 5 has no reading migration receipt")
            marker = db.execute("SELECT * FROM schema_migrations WHERE migration=?", (MIGRATION,)).fetchone()
            if not marker or Path(marker["archive"]).resolve() != archive or not archive.is_file():
                raise MigrationError("The committed legacy archive is unavailable")
            db.execute("ATTACH DATABASE ? AS legacy", (sqlite_uri(archive),))
            return dict(_check_archive(db, marker), already_applied=True, archive=str(archive))
        if current not in SOURCE_VERSIONS:
            raise MigrationError("Unsupported source database version")
        if not {"documents", "outbox", "reading_sessions"} <= _tables(db):
            raise MigrationError("Source database is missing required legacy tables")
        db.execute("ATTACH DATABASE ? AS legacy", (str(archive),))
        if db.execute("PRAGMA legacy.journal_mode").fetchone()[0].lower() != "delete":
            raise MigrationError("Archive must use rollback-journal mode")
        db.execute("PRAGMA legacy.synchronous=FULL")
        if _tables(db, "legacy"):
            raise MigrationError("Archive destination is not empty; choose a separate destination")
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE legacy.records (
                table_name TEXT NOT NULL,row_key TEXT NOT NULL,original TEXT NOT NULL,action TEXT NOT NULL,
                PRIMARY KEY(table_name,row_key))""")
            db.execute("""CREATE TABLE legacy.manifest (
                migration TEXT PRIMARY KEY,format INTEGER NOT NULL,source_version INTEGER NOT NULL,
                records INTEGER NOT NULL,sha256 TEXT NOT NULL,source_schema TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                migration TEXT PRIMARY KEY,archive TEXT NOT NULL,sha256 TEXT NOT NULL)""")
            source_schema = {
                "objects": [dict(row) for row in db.execute(
                    "SELECT type,name,sql FROM main.sqlite_master WHERE tbl_name='reading_sessions' AND sql IS NOT NULL")],
                "session_columns": [row["name"] for row in db.execute("PRAGMA table_info(reading_sessions)")]}
            count = 0

            def save(table, key, original, action):
                nonlocal count
                db.execute("INSERT INTO legacy.records VALUES(?,?,?,?)",
                           (table, encode(key), encode(dict(original)), action))
                count += 1

            for row in _rows(db, "documents", ("owner", "collection", "identity")):
                body = decode(row["body"])
                clean = transform_document(row["collection"], row["identity"], body)
                if clean == body:
                    continue
                key = (row["owner"], row["collection"], row["identity"])
                save("documents", key, row, "remove" if clean is None else "rewrite")
                if clean is None:
                    db.execute("DELETE FROM documents WHERE owner=? AND collection=? AND identity=?", key)
                else:
                    db.execute("UPDATE documents SET body=?,revision=revision+1 WHERE owner=? AND collection=? AND identity=?",
                               (encode(clean), *key))
            for row in _rows(db, "outbox", ("owner", "identity")):
                if reading_key(row["identity"]) or reading_record(decode(row["body"])):
                    key = (row["owner"], row["identity"])
                    save("outbox", key, row, "remove")
                    db.execute("DELETE FROM outbox WHERE owner=? AND identity=?", key)
            for row in db.execute("SELECT * FROM reading_sessions ORDER BY owner,session"):
                save("reading_sessions", (row["owner"], row["session"]), row, "remove")
            signal("archived")
            db.execute("DROP TABLE reading_sessions")
            db.execute("INSERT INTO legacy.manifest VALUES(?,?,?,?,?,?)",
                       (MIGRATION, ARCHIVE_VERSION, current, count, "", encode(source_schema)))
            sha256 = _archive_digest(db)
            db.execute("UPDATE legacy.manifest SET sha256=? WHERE migration=?", (sha256, MIGRATION))
            db.execute("INSERT INTO schema_migrations VALUES(?,?,?)", (MIGRATION, str(archive), sha256))
            db.execute(f"PRAGMA main.user_version={TARGET_VERSION}")
            db.execute(f"PRAGMA legacy.user_version={ARCHIVE_VERSION}")
            signal("before_commit")
            db.commit()
        except BaseException:
            db.rollback()
            raise
    return {"migration": MIGRATION, "records": count, "sha256": sha256,
            "archive": str(archive), "source_version": current, "already_applied": False}


def recover_legacy(path, archive_path, destination):
    """Reconstruct a legacy database into a NEW file; never mutate the live DB.

    Recovery is for export/inspection with an older app. Archived pending reading
    jobs are restored as historical rows; do not launch old sync workers against
    this copy unless intentionally resuming those jobs.
    """
    source, archive, destination = (Path(value).resolve() for value in (path, archive_path, destination))
    if destination.exists() or destination in {source, archive}:
        raise MigrationError("Recovery requires a new destination")
    if not source.is_file() or not archive.is_file():
        raise MigrationError("Source and legacy archive must both exist")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents an existing user's file from being overwritten.
    with destination.open("xb"):
        pass
    try:
        with closing(_connect(source, "ro")) as origin, closing(_connect(destination)) as db:
            origin.backup(db)
            marker = db.execute("SELECT * FROM schema_migrations WHERE migration=?", (MIGRATION,)).fetchone()
            if not marker:
                raise MigrationError("Source has no reading migration receipt")
            db.execute("ATTACH DATABASE ? AS legacy", (sqlite_uri(archive),))
            manifest = _check_archive(db, marker)
            db.execute("BEGIN IMMEDIATE")
            # Schema SQL is never executed from the archive. Recreate the known
            # historical schema, permitting recovery of old 10-column sessions.
            db.execute("""CREATE TABLE reading_sessions (
                owner TEXT NOT NULL,session TEXT NOT NULL,media TEXT NOT NULL,
                chapter TEXT NOT NULL,volume TEXT NOT NULL,started REAL NOT NULL,
                ended REAL NOT NULL,seconds REAL NOT NULL,completed INTEGER NOT NULL,
                provenance TEXT NOT NULL,PRIMARY KEY(owner,session))""")
            archived_columns = decode(manifest["source_schema"]).get("session_columns")
            base_columns = ["owner", "session", "media", "chapter", "volume", "started", "ended",
                            "seconds", "completed", "provenance"]
            optional_columns = ["history_visible", "statistics_visible"]
            if (not isinstance(archived_columns, list) or archived_columns[:10] != base_columns
                    or archived_columns[10:] not in ([], optional_columns[:1], optional_columns)):
                raise MigrationError("Unsupported legacy session schema")
            for column in archived_columns[10:]:
                db.execute(f"ALTER TABLE reading_sessions ADD COLUMN {column} INTEGER NOT NULL DEFAULT 1")
            db.execute("CREATE INDEX reading_dates ON reading_sessions(owner,started)")
            columns = {table: [r["name"] for r in db.execute(f"PRAGMA table_info({table})")]
                       for table in ("documents", "outbox", "reading_sessions")}
            for record in db.execute("SELECT table_name,original FROM legacy.records ORDER BY table_name,row_key"):
                table = record["table_name"]
                if table not in columns:
                    raise MigrationError("Unsupported archived table")
                row = decode(record["original"])
                fields = columns[table]
                if set(row) != set(fields):
                    raise MigrationError("Archived row does not match the legacy schema")
                db.execute(f"INSERT OR REPLACE INTO {table} ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})",
                           tuple(row[field] for field in fields))
            db.execute("DELETE FROM schema_migrations WHERE migration=?", (MIGRATION,))
            db.execute("PRAGMA user_version="+str(manifest["source_version"]))
            db.commit()
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return {"destination": str(destination), "restored_records": manifest["records"]}
