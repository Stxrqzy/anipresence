"""Portable anime import boundaries and recovery durability on isolated profiles."""
import copy
import json
import zipfile
from pathlib import Path

import pytest

from src.config import ConfigManager
from src.core.backup import BackupContents, read_backup, restore_backup, validate_backup
from src.core.migrations.backup_file import ACTIVE, LEGACY, read_bundle
from src.core.migrations.backup_v2 import split_legacy_backup, recover_legacy_backup
from src.core.private_store import PrivateStore
from legacy_data import sessions


def row(collection, identity, body):
    return {"owner": "local", "collection": collection, "identity": identity, "revision": 1,
            "updated": 100, "body": body}


def native():
    return {"schema": 2, "preferences": {}, "accounts": [], "documents": [], "histories": {}}


def legacy():
    return {"schema": 1, "preferences": {"dashboard_order": ["hero", "reading", "watching"]},
            "accounts": ["Alice"], "histories": {"recent-alice.json": [{"title": "Anime"}]},
            "documents": [
                row("collections", "a"*32, {"name": "Mixed", "mode": "manual",
                    "members": ["anilist:ANIME:1", "anilist:MANGA:1"]}),
                row("journal", "anilist:ANIME:1:2", {"media": "anilist:ANIME:1", "note": "About manga artists"}),
                row("reading", "anilist:MANGA:1", {"anilist_id": 1, "chapter": "12.50", "volume": ""})],
            "reading_sessions": [{"owner": "local", "session": "old", "media": "anilist:MANGA:1",
                "chapter": "12.50", "volume": "", "started": 10, "ended": 20, "seconds": 10,
                "completed": 1, "provenance": "measured", "history_visible": 0, "statistics_visible": 1}]}


def write(path, active, archived=None):
    with zipfile.ZipFile(path, "w") as zipped:
        zipped.writestr(ACTIVE, json.dumps(active))
        if archived is not None:
            zipped.writestr(LEGACY, json.dumps(archived))


def test_native_schema2_without_archive_imports_and_preserves_existing_sync(tmp_path):
    source = native()
    source["documents"] = [row("journal", "anilist:ANIME:1:2",
                                {"media": "anilist:ANIME:1", "unit": "2", "note": "Keep"})]
    path = tmp_path / "native.anipresence"
    write(path, source)
    target = tmp_path / "target"
    cfg = ConfigManager(target / "config.json")
    store = PrivateStore(target / "private.sqlite3", "")
    store.put("queue", "anilist:ANIME:2:3", {"title": "Existing"}, enqueue={"episode": 3})
    pending = store.pending()
    result = restore_backup(cfg, target, read_backup(path))
    assert result["inserted"] == 1 and result["recovery_archive"] is None
    assert store.pending() == pending
    assert store.get("journal", "anilist:ANIME:1:2")["body"]["note"] == "Keep"


@pytest.mark.parametrize("document", [
    row("reading", "anilist:MANGA:1", {"anilist_id": 1}),
    row("journal", "note", {"media": "anilist:MANGA:1"}),
    row("queue", "anilist:MANGA:1:12.50", {}),
    row("franchise_routes", "route", {"entries": [{"media_type": "MANGA", "anilist_id": 1}]}),
    row("collections", "a"*32, {"name": "Bad", "members": ["anilist:MANGA:1"]}),
    row("collections", "a"*32, {"name": "Bad", "rule": {"field": "media_type", "op": "ne", "value": "MANGA"}}),
    row("workspace", "queue", {"reading_minutes": 20}),
    row("notifications", "old", {"action": "reading"}),
    row("taste", "MANGA", {}),
])
def test_schema2_cannot_smuggle_legacy_records_into_profile(tmp_path, document):
    value = native()
    value["documents"] = [document]
    cfg = ConfigManager(tmp_path / "config.json")
    with pytest.raises(ValueError):
        restore_backup(cfg, tmp_path, value)
    assert not (tmp_path / "private.sqlite3").exists()
    assert not cfg.path.exists()


def test_old_and_converted_imports_keep_exact_recovery_outside_active_database(tmp_path):
    original = legacy()
    for name, source in (("old", original), ("converted", BackupContents(*split_legacy_backup(original)))):
        target = tmp_path / name
        cfg = ConfigManager(target / "config.json")
        result = restore_backup(cfg, target, source)
        store = PrivateStore(target / "private.sqlite3", "")
        assert not store.list("reading") and not store.pending() and not sessions(store)
        assert store.get("collections", "a"*32)["body"]["members"] == ["anilist:ANIME:1"]
        assert cfg.data.dashboard_order == ["hero", "watching"]
        assert recover_legacy_backup(*read_bundle(result["recovery_archive"])) == original
        assert restore_backup(cfg, target, source)["recovery_archive"] == result["recovery_archive"]


def test_archive_failure_precedes_profile_and_preference_writes(tmp_path, monkeypatch):
    cfg = ConfigManager(tmp_path / "config.json")
    monkeypatch.setattr("src.core.backup._write_new", lambda *a, **k: (_ for _ in ()).throw(OSError("Full disk")))
    with pytest.raises(OSError, match="Full disk"):
        restore_backup(cfg, tmp_path, legacy())
    assert not (tmp_path / "private.sqlite3").exists() and not cfg.path.exists()


def test_restore_failure_retains_verified_recovery_but_rolls_back_anime(tmp_path, monkeypatch):
    cfg = ConfigManager(tmp_path / "config.json")
    monkeypatch.setattr(cfg, "set", lambda **k: (_ for _ in ()).throw(OSError("Full disk")))
    with pytest.raises(OSError):
        restore_backup(cfg, tmp_path, legacy())
    archives = list((tmp_path / "legacy/imports").glob("*.anipresence"))
    assert len(archives) == 1 and recover_legacy_backup(*read_bundle(archives[0])) == legacy()
    assert not PrivateStore(tmp_path / "private.sqlite3", "").list("collections")
    assert not (tmp_path / "recent-alice.json").exists()


def test_missing_mismatched_and_noncanonical_recovery_never_imports(tmp_path):
    active, archived = split_legacy_backup(legacy())
    with pytest.raises(ValueError, match="missing"):
        restore_backup(ConfigManager(tmp_path / "config.json"), tmp_path, active)
    path = tmp_path / "missing.anipresence"
    write(path, active)
    with pytest.raises(ValueError, match="missing"):
        read_backup(path)
    changed = copy.deepcopy(active)
    changed["documents"][0]["body"]["members"] = ["anilist:ANIME:999"]
    with pytest.raises(ValueError, match="canonical"):
        recover_legacy_backup(changed, archived)
    archived["reading_sessions"][0]["seconds"] = 0
    write(path, active, archived)
    with pytest.raises(ValueError, match="integrity"):
        read_backup(path)
    assert not (tmp_path / "private.sqlite3").exists()


def test_schema2_rejects_legacy_fields_and_credential_preferences():
    for fields in ({"reading_sessions": []}, {"preferences": {"anilist_sessions": {}}},
                   {"preferences": {"dashboard_order": ["reading"]}},
                   {"preferences": {"sidebar_order": [7]}}, {"created": float("inf")}):
        with pytest.raises(ValueError):
            validate_backup(dict(native(), **fields))


def test_reexport_preserves_recovery_and_current_anime_edits_across_two_restores(tmp_path):
    from src.core.backup import create_backup
    source = tmp_path / "source"
    cfg = ConfigManager(source / "config.json")
    initial = restore_backup(cfg, source, legacy())
    store = PrivateStore(source / "private.sqlite3", "")
    store.put("journal", "anilist:ANIME:1:2", {"media": "anilist:ANIME:1", "note": "Newer anime edit"})
    original_archive = Path(initial["recovery_archive"]).read_bytes()
    path = tmp_path / "reexport.anipresence"
    counts = create_backup(cfg, source, path)
    assert counts["archived_sessions"] == 1 and counts["recovery_archives"] == 1
    value = read_backup(path)
    assert "reading_sessions" not in value.manifest and value.legacy is None
    assert list(value.recoveries.values()) == [original_archive]
    target = tmp_path / "target"
    result = restore_backup(ConfigManager(target / "config.json"), target, value)
    restored = PrivateStore(target / "private.sqlite3", "")
    assert restored.get("journal", "anilist:ANIME:1:2")["body"]["note"] == "Newer anime edit"
    assert not restored.list("reading") and not restored.pending()
    assert recover_legacy_backup(*read_bundle(result["recovery_archive"])) == legacy()


def test_profile_recovery_members_are_exact_digest_bound_and_not_recursively_expandable(tmp_path):
    import hashlib, io
    from src.core.backup import recovery_bytes
    raw = recovery_bytes(*split_legacy_backup(legacy()))
    digest = hashlib.sha256(raw).hexdigest()
    active = dict(native(), recovery_archives=[digest])
    path = tmp_path / "profile.anipresence"
    for name, payload in (("legacy/recovery-"+digest+".anipresence", raw+b"changed"),
                          ("../recovery-"+digest+".anipresence", raw)):
        with zipfile.ZipFile(path, "w") as zipped:
            zipped.writestr(ACTIVE, json.dumps(active))
            zipped.writestr(name, payload)
        with pytest.raises(ValueError):
            read_backup(path)
    # A nested profile bundle is never accepted as a single legacy recovery.
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as zipped:
        zipped.writestr(ACTIVE, json.dumps(active))
        zipped.writestr("legacy/recovery-"+digest+".anipresence", raw)
    nested = inner.getvalue()
    nested_digest = hashlib.sha256(nested).hexdigest()
    with zipfile.ZipFile(path, "w") as zipped:
        zipped.writestr(ACTIVE, json.dumps(dict(native(), recovery_archives=[nested_digest])))
        zipped.writestr("legacy/recovery-"+nested_digest+".anipresence", nested)
    with pytest.raises(ValueError):
        read_backup(path)
    with pytest.raises(ValueError, match="expanded size"):
        read_bundle(io.BytesIO(raw), _budget=[10])


def test_multiple_recoveries_roundtrip_and_share_expansion_budget(tmp_path, monkeypatch):
    import io
    from src.core import backup
    source = tmp_path / "source"
    cfg = ConfigManager(source / "config.json")
    originals = [legacy(), dict(legacy(), created=123)]
    for original in originals:
        restore_backup(cfg, source, original)
    path = tmp_path / "multiple.anipresence"
    assert backup.create_backup(cfg, source, path)["recovery_archives"] == 2
    bundle = read_backup(path)
    recovered = [recover_legacy_backup(*read_bundle(io.BytesIO(raw))) for raw in bundle.recoveries.values()]
    assert sorted(recovered, key=lambda value: value.get("created", 0)) == originals
    target = tmp_path / "target"
    result = restore_backup(ConfigManager(target / "config.json"), target, bundle)
    assert len(result["recovery_archives"]) == 2
    # Each archive fits alone; cumulative expansion must still be rejected.
    expanded = []
    for raw in bundle.recoveries.values():
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            expanded.append(len(raw) + sum(entry.file_size for entry in archive.infolist()))
    monkeypatch.setattr(backup, "MAX_BUNDLE", max(expanded) + 1)
    with pytest.raises(ValueError, match="expanded size"):
        backup.contents(bundle)
    with pytest.raises(ValueError, match="expanded size|oversized"):
        backup.profile_recoveries(cfg, PrivateStore(source / "private.sqlite3", ""), [])


def test_export_bounds_cumulative_histories_before_replacing_target(tmp_path, monkeypatch):
    from src.core import backup
    cfg = ConfigManager(tmp_path / "config.json")
    raw = json.dumps([{"title": "Example", "episode": 1}]).encode()
    for name in ("recent-alice.json", "recent-bob.json"):
        (tmp_path / name).write_bytes(raw)
    target = tmp_path / "existing.anipresence"
    target.write_bytes(b"previous export")
    monkeypatch.setattr(backup, "MAX_BYTES", len(raw) + 1)
    with pytest.raises(ValueError, match="history exceeds"):
        backup.create_backup(cfg, tmp_path, target)
    assert target.read_bytes() == b"previous export"
