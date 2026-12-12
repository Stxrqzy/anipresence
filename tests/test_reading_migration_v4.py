"""Offline migration tests use synthetic data; never open the user's profile."""
import copy
import json
import sqlite3
import subprocess
import sys

import pytest

from src.core.collections import matches
from src.core.migrations.reading_v1 import (
    MigrationError, archive_reading, recover_legacy, transform_document,
)
from legacy_data import LegacyStore as PrivateStore


def snapshot(path):
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        return {table: [dict(row) for row in db.execute("SELECT * FROM "+table+" ORDER BY 1,2")]
                for table in ("documents", "outbox", "anime_sync")}


def fixture(tmp_path):
    path = tmp_path / "private.sqlite3"
    for account in ("Alice", "Bob", ""):
        store = PrivateStore(path, account)
        store.put("reading", "anilist:MANGA:11",
                  {"anilist_id": 11, "chapter": "12.50", "volume": "Special", "note": "Private"})
        store.put("journal", "anilist:ANIME:11:2",
                  {"media": "anilist:ANIME:11", "unit": "2", "note": "A manga-inspired anime"})
        store.put("journal", "anilist:MANGA:11:12.50",
                  {"media": "anilist:MANGA:11", "unit": "12.50", "note": "Reading journal"})
        store.put("bookmarks", "a"*32, {"media": "anilist:ANIME:11", "unit": "2", "timestamp": 20})
        store.put("bookmarks", "b"*32, {"media": "anilist:MANGA:11", "unit": "12.50"})
        store.put("collections", "c"*32, {
            "name": "Both", "members": ["anilist:ANIME:11", "anilist:MANGA:11"],
            "rule": {"group": "not", "rules": [{"field": "media_type", "op": "eq", "value": "MANGA"}]}})
        store.put("library_undo_parts", "undo:0", {"entries": [
            {"identity": "anilist:MANGA:11", "before": {"favorite": True}, "expected": 1},
            {"identity": "anilist:ANIME:11", "before": {"favorite": True}, "expected": 1}]})
        store.put("franchise_routes", "11", {"entries": [
            {"media_type": "MANGA", "anilist_id": 11},
            {"media_type": "ANIME", "anilist_id": 11}]})
        store.put("workspace", "queue", {"mode": "manual", "reading_minutes": 17, "rewatch": True})
        store.put("integrations", "reader", {"package": {"kind": "reading-query"}, "enabled": False})
        store.put("integrations", "anime", {"package": {"kind": "anime-title"}, "enabled": False,
                                          "settings": {"user": "keep"}})
        store.put("library_edits", "library:anilist:MANGA:11",
                  {"media": "anilist:MANGA:11", "changes": {"remove": True}},
                  enqueue={"media": "anilist:MANGA:11", "changes": {"remove": True}})
        store.put("library_edits", "library:anilist:ANIME:11",
                  {"media": "anilist:ANIME:11", "changes": {"score": 80}},
                  enqueue={"media": "anilist:ANIME:11", "changes": {"score": 80}})
        with store.connect() as db:
            db.execute("INSERT INTO reading_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (store.owner, "session", "anilist:MANGA:11", "12.50", "Special", 10, 30, 20, 1, "measured", 0, 1))
            db.execute("INSERT INTO anime_sync VALUES(?,?,?,?,?,?,?,?)",
                       (store.owner, 11, 1, '{"episode":2}', "pending", 1, 30, "retry"))
    return path


def test_mixed_accounts_archive_preserves_anime_and_recovery_is_lossless(tmp_path):
    path = fixture(tmp_path)
    before = snapshot(path)
    result = archive_reading(path)
    assert result["records"] == 33 and not result["already_applied"]
    after = snapshot(path)
    assert after["anime_sync"] == before["anime_sync"]
    assert len(after["outbox"]) == 3
    assert all("ANIME" in row["identity"] for row in after["outbox"])
    untouched = [row for row in before["documents"] if row["collection"] == "integrations" and row["identity"] == "anime"
                 or row["identity"] in {"anilist:ANIME:11:2", "a"*32, "library:anilist:ANIME:11"}]
    assert all(row in after["documents"] for row in untouched)
    for row in after["documents"]:
        body = json.loads(row["body"])
        if row["collection"] == "collections":
            assert body["members"] == ["anilist:ANIME:11"]
            assert matches({"media_type": "ANIME"}, body["rule"])
        if row["collection"] == "library_undo_parts":
            assert len(body["entries"]) == 1 and body["entries"][0]["identity"] == "anilist:ANIME:11"
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='reading_sessions'").fetchone()
    assert archive_reading(path)["already_applied"]
    assert snapshot(path) == after
    recovered = tmp_path / "recovery.sqlite3"
    recover_legacy(path, result["archive"], recovered)
    assert snapshot(recovered) == before
    with sqlite3.connect(recovered) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        assert db.execute("SELECT count(*) FROM reading_sessions WHERE chapter='12.50' AND history_visible=0").fetchone()[0] == 3
    assert snapshot(path) == after
    with pytest.raises(MigrationError, match="new destination"):
        recover_legacy(path, result["archive"], recovered)
    from src.core.private_store import PrivateStore as AnimeStore
    assert not AnimeStore(path, "Alice").list("reading")


@pytest.mark.parametrize("stage", ["archived", "before_commit"])
def test_interruption_leaves_all_source_rows_and_version_retryable(tmp_path, stage):
    path = fixture(tmp_path)
    before = snapshot(path)
    def stop(current):
        if current == stage:
            raise OSError("simulated disk failure")
    with pytest.raises(OSError):
        archive_reading(path, checkpoint=stop)
    assert snapshot(path) == before
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        assert db.execute("SELECT count(*) FROM reading_sessions").fetchone()[0] == 3
    assert not archive_reading(path)["already_applied"]


def test_malformed_document_fails_closed_without_discarding_other_accounts(tmp_path):
    path = fixture(tmp_path)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE documents SET body='not JSON' WHERE collection='journal'")
    before = snapshot(path)
    with pytest.raises(MigrationError, match="Invalid legacy document"):
        archive_reading(path)
    assert snapshot(path) == before


@pytest.mark.parametrize("table,field", [("records", "original"), ("manifest", "source_schema")])
def test_archive_tampering_blocks_recovery_and_repeated_migration(tmp_path, table, field):
    path = fixture(tmp_path)
    result = archive_reading(path)
    with sqlite3.connect(result["archive"]) as db:
        db.execute(f"UPDATE {table} SET {field}='tampered'")
    before = snapshot(path)
    with pytest.raises(MigrationError, match="integrity"):
        archive_reading(path)
    target = tmp_path / "recovered.sqlite3"
    with pytest.raises(MigrationError, match="integrity"):
        recover_legacy(path, result["archive"], target)
    assert not target.exists() and snapshot(path) == before


def test_keyset_batches_do_not_skip_deletions_or_shared_records(tmp_path):
    path = fixture(tmp_path)
    store = PrivateStore(path, "Bulk")
    with store.connect() as db:
        db.executemany("INSERT INTO documents VALUES(?,?,?,?,?,?)",
                       [(store.owner, "journal", f"anilist:{kind}:{i}", 1, 123,
                         json.dumps({"media": f"anilist:{kind}:{i}", "note": "keep"}))
                        for i in range(1, 401) for kind in ("ANIME", "MANGA")])
    archive_reading(path)
    with sqlite3.connect(path) as db:
        rows = db.execute("SELECT identity FROM documents WHERE owner=?", (store.owner,)).fetchall()
    assert len(rows) == 400 and all(":ANIME:" in row[0] for row in rows)


@pytest.mark.parametrize("op,value", [("eq", "MANGA"), ("ne", "MANGA"), ("contains", "mang"), ("exists", True)])
@pytest.mark.parametrize("group", ["all", "any", "not"])
def test_rule_restriction_preserves_anime_truth_through_negation(group, op, value):
    rule = {"group": group, "rules": [{"field": "media_type", "op": op, "value": value}]}
    body = {"members": [], "rule": rule}
    clean = transform_document("collections", "collection", body)
    assert matches({"media_type": "ANIME"}, rule) == matches({"media_type": "ANIME"}, clean["rule"])
    assert body["rule"] == rule


def test_prose_and_unknown_anime_documents_are_not_mistaken_for_typed_reading(tmp_path):
    body = {"media": "anilist:ANIME:1", "title": "MANGA", "note": "anilist:MANGA:2",
            "custom": {"notes": "reading"}}
    original = copy.deepcopy(body)
    assert transform_document("journal", "note", body) == original
    assert body == original
    assert transform_document("custom_user_data", "anything", body) == original


def test_archive_destination_is_not_overwritten(tmp_path):
    path = fixture(tmp_path)
    archive = tmp_path / "user.sqlite3"
    with sqlite3.connect(archive) as db:
        db.execute("CREATE TABLE personal(value TEXT)")
    with pytest.raises(MigrationError, match="not empty"):
        archive_reading(path, archive)
    with sqlite3.connect(archive) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchone()[0] == "personal"


def test_wal_database_requires_explicit_offline_transition(tmp_path):
    path = fixture(tmp_path)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
    with pytest.raises(MigrationError, match="rollback-journal"):
        archive_reading(path)


@pytest.mark.parametrize("version,optional", [(1, []), (2, ["history_visible"]),
                                            (3, ["history_visible", "statistics_visible"])])
def test_older_session_schema_is_recovered_without_guessing_columns(tmp_path, version, optional):
    path = fixture(tmp_path)
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE reading_sessions")
        extra = "".join(","+name+" INTEGER NOT NULL DEFAULT 1" for name in optional)
        db.execute("""CREATE TABLE reading_sessions (
            owner TEXT NOT NULL,session TEXT NOT NULL,media TEXT NOT NULL,chapter TEXT NOT NULL,
            volume TEXT NOT NULL,started REAL NOT NULL,ended REAL NOT NULL,seconds REAL NOT NULL,
            completed INTEGER NOT NULL,provenance TEXT NOT NULL"""+extra+",PRIMARY KEY(owner,session))")
        db.execute("INSERT INTO reading_sessions(owner,session,media,chapter,volume,started,ended,seconds,completed,provenance)"
                   " VALUES('local','old','anilist:MANGA:1','Extra 1','','1','2','1',0,'manual')")
        db.execute("PRAGMA user_version="+str(version))
    result = archive_reading(path)
    recovered = tmp_path / "old-copy.sqlite3"
    recover_legacy(path, result["archive"], recovered)
    with sqlite3.connect(recovered) as db:
        columns = [row[1] for row in db.execute("PRAGMA table_info(reading_sessions)")]
        assert columns[10:] == optional
        assert db.execute("SELECT chapter FROM reading_sessions").fetchone()[0] == "Extra 1"


def test_process_termination_before_commit_recovers_both_journals(tmp_path):
    path = fixture(tmp_path)
    before = snapshot(path)
    code = """import os, sys
from src.core.migrations.reading_v1 import archive_reading
def stop(stage):
    if stage == 'before_commit':
        os._exit(71)
archive_reading(sys.argv[1], checkpoint=stop)
"""
    process = subprocess.run([sys.executable, "-c", code, str(path)], capture_output=True, timeout=20)
    assert process.returncode == 71
    assert snapshot(path) == before
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
    assert not archive_reading(path)["already_applied"]
