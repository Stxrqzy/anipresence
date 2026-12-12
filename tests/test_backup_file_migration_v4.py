import copy
import json
import zipfile

import pytest

from src.core.migrations.backup_file import ACTIVE, LEGACY, convert, read_bundle, recover
from src.core.migrations.reading_v1 import MigrationError
from src.core.private_store import account_key


def legacy_backup():
    alice, bob = account_key("Alice"), account_key("Bob")
    return {"schema": 1, "app_version": "3.6.2", "created": 1000, "accounts": ["Alice", "Bob"],
        "preferences": {"theme": "light", "dashboard_order": ["hero", "reading", "watching"]},
        "documents": [
            {"owner": alice, "collection": "reading", "identity": "anilist:MANGA:7", "revision": 4,
             "updated": 10, "body": {"anilist_id": 7, "chapter": "12.50", "volume": "Special"}},
            {"owner": alice, "collection": "collections", "identity": "a"*32, "revision": 3,
             "updated": 12, "body": {"name": "Favorites", "mode": "manual",
                 "members": ["anilist:ANIME:20", "anilist:MANGA:7"]}},
            {"owner": bob, "collection": "journal", "identity": "anilist:ANIME:20:1", "revision": 5,
             "updated": 20, "body": {"media": "anilist:ANIME:20", "note": "Anime about manga artists"}},
        ],
        "reading_sessions": [{"owner": alice, "session": "s"*32, "media": "anilist:MANGA:7",
            "chapter": "12.50", "volume": "", "started": 100, "ended": 150, "seconds": 30,
            "completed": 1, "provenance": "measured", "history_visible": 0, "statistics_visible": 1}],
        "histories": {"recent-Alice.json": [{"title": "Anime", "episode": 1}], "watchlog-Bob.json": {"days": {"2026-01-01": 60}}}}


def write(path, value, extra=None):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(ACTIVE, json.dumps(value))
        if extra:
            for name, content in extra.items():
                archive.writestr(name, content)


def test_portable_conversion_roundtrip_preserves_all_original_data_and_source(tmp_path):
    source, converted, restored = (tmp_path / name for name in ("old.apbackup", "anime.apbackup", "recovered.apbackup"))
    original = legacy_backup(); write(source, original)
    before = source.read_bytes()
    report = convert(source, converted)
    active, archived = read_bundle(converted)
    assert report["schema"] == 2 and not report["profile_modified"]
    assert report["archived_sessions"] == 1 and report["archived_documents"] == 2
    assert "reading_sessions" not in active and len(active["documents"]) == 2
    assert active["documents"][0]["body"]["members"] == ["anilist:ANIME:20"]
    assert active["documents"][1] == original["documents"][2]
    assert archived["reading_sessions"] == original["reading_sessions"]
    recover(converted, restored)
    assert read_bundle(restored) == (original, None)
    assert source.read_bytes() == before
    with pytest.raises(MigrationError, match="new destination"):
        recover(converted, source)
    assert source.read_bytes() == before
    assert not (tmp_path / "private.sqlite3").exists()


@pytest.mark.parametrize("stage", ["staged", "published"])
def test_interruption_never_exposes_partial_backup_or_changes_source(tmp_path, stage):
    source, destination = tmp_path / "old.zip", tmp_path / "new.zip"
    original = legacy_backup(); write(source, original)
    before = source.read_bytes()
    def interrupt(point):
        if point == stage:
            raise RuntimeError("Synthetic interruption")
    with pytest.raises(RuntimeError):
        convert(source, destination, checkpoint=interrupt)
    assert source.read_bytes() == before
    assert not list(tmp_path.glob(".backup-migration-*"))
    if stage == "staged":
        assert not destination.exists()
        convert(source, destination)
    assert read_bundle(destination)[0]["schema"] == 2


def test_concurrent_destination_and_corrupt_archive_are_preserved(tmp_path):
    source, destination = tmp_path / "old.zip", tmp_path / "new.zip"
    write(source, legacy_backup())
    def concurrent(stage):
        if stage == "staged":
            destination.write_bytes(b"another writer")
    with pytest.raises(FileExistsError):
        convert(source, destination, checkpoint=concurrent)
    assert destination.read_bytes() == b"another writer"
    converted = tmp_path / "converted.zip"; convert(source, converted)
    active, legacy = read_bundle(converted)
    damaged = copy.deepcopy(legacy); damaged["documents"][0]["body"]["chapter"] = "999"
    tampered = tmp_path / "tampered.zip"
    write(tampered, active, {LEGACY: json.dumps(damaged)})
    with pytest.raises(MigrationError, match="integrity"):
        recover(tampered, tmp_path / "recovered.zip")
    assert not (tmp_path / "recovered.zip").exists()


@pytest.mark.parametrize("extra", [
    {"../escape.json": "{}"}, {ACTIVE: "{}"}, {"legacy/unknown.json": "{}"},
])
def test_unexpected_or_duplicate_members_are_not_extracted(tmp_path, extra):
    source = tmp_path / "bad.zip"
    if ACTIVE in extra:
        with pytest.warns(UserWarning, match="Duplicate name"):
            write(source, legacy_backup(), extra)
    else:
        write(source, legacy_backup(), extra)
    with pytest.raises(MigrationError, match="member list"):
        convert(source, tmp_path / "out.zip")
    assert not (tmp_path / "out.zip").exists()


def test_duplicate_json_keys_fail_closed(tmp_path):
    source = tmp_path / "bad.zip"
    with zipfile.ZipFile(source, "w") as archive:
        raw = json.dumps(legacy_backup())
        archive.writestr(ACTIVE, raw[:-1]+', "schema":1}')
    with pytest.raises(MigrationError, match="Duplicate JSON"):
        read_bundle(source)


def test_legacy_backup_validation_is_independent_of_live_mixed_media_models(tmp_path, monkeypatch):
    from src.core.migrations.backup_v1 import validate_backup
    def unavailable(*args, **kwargs):
        raise AssertionError("Legacy validation called a live mixed-media validator")
    monkeypatch.setattr("src.core.media.MediaKey", unavailable)
    assert not hasattr(__import__("src.core.media", fromlist=["ReadingPosition"]), "ReadingPosition")
    monkeypatch.setattr("src.core.dashboard.validate_layout", unavailable)
    monkeypatch.setattr("src.core.collections.validate_collection", unavailable)
    monkeypatch.setattr("src.core.bookmarks.validate_bookmark", unavailable)
    original = legacy_backup()
    original["preferences"]["dashboard_layouts"] = {"alice": {"order": ["reading", "watching"], "hidden": []}}
    original["documents"].append({"owner": "local", "collection": "bookmarks", "identity": "b"*32,
        "revision": 1, "updated": 1, "body": {"media": "anilist:MANGA:7", "unit": "12.50", "title": "Book"}})
    assert validate_backup(original) == original
    source, converted, recovered = (tmp_path / name for name in ("source.zip", "converted.zip", "recovered.zip"))
    write(source, original); convert(source, converted); recover(converted, recovered)
    assert read_bundle(recovered)[0] == original
