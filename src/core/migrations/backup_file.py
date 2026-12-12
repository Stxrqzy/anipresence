"""Offline conversion/recovery of portable backups; never opens an active profile.

Usage: python -m src.core.migrations.backup_file convert|recover SOURCE NEW_OUTPUT
"""
import argparse
import json
import os
import stat
import tempfile
import zipfile
import hashlib
import io
from pathlib import Path

from .backup_v2 import recover_legacy_backup, split_legacy_backup
from .reading_v1 import MigrationError, encode

ACTIVE = "backup.json"
LEGACY = "legacy/reading-v1.json"
MAX_SOURCE = 100_000_000
# Mixed documents can appear once cleaned and once in the recovery archive.
MAX_BUNDLE = 2*MAX_SOURCE


def read_bundle(path, *, include_recoveries=False, _budget=None, _nested=False):
    """Read exact bounded ZIP members without extracting paths onto disk."""
    from anipresence_sdk.validation import read_json
    budget = [MAX_BUNDLE] if _budget is None else _budget
    recoveries = {}
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            names = [entry.filename for entry in entries]
            if not names or names[0] != ACTIVE or len(names) > 1001 or len(set(names)) != len(names):
                raise MigrationError("Unsupported backup member list")
            expanded = sum(entry.file_size for entry in entries)
            if expanded > budget[0]:
                raise MigrationError("Backup bundle exceeds the expanded size limit")
            budget[0] -= expanded
            values = {}
            for entry in entries:
                if (entry.orig_filename != entry.filename or entry.flag_bits & 1
                        or stat.S_ISLNK(entry.external_attr >> 16)
                        or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        or entry.file_size > MAX_SOURCE):
                    raise MigrationError("Unsafe or oversized backup member")
                with archive.open(entry) as stream:
                    raw = stream.read(MAX_SOURCE+1)
                if len(raw) != entry.file_size:
                    raise MigrationError("Backup member size mismatch")
                if entry.filename in {ACTIVE, LEGACY}:
                    values[entry.filename] = read_json(raw, MAX_SOURCE)
                else:
                    digest = hashlib.sha256(raw).hexdigest()
                    if _nested or entry.filename != "legacy/recovery-"+digest+".anipresence":
                        raise MigrationError("Unsupported backup member list")
                    nested, recovery = read_bundle(io.BytesIO(raw), _budget=budget, _nested=True)
                    if nested.get("schema") != 2 or recovery is None or "recovery_archives" in nested:
                        raise MigrationError("Recovery member must be a converted legacy backup")
                    recoveries[digest] = raw
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise MigrationError("Could not validate the backup bundle: "+str(exc)[:200]) from exc
    active = values[ACTIVE]
    if LEGACY in values:
        recover_legacy_backup(active, values[LEGACY])
    elif isinstance(active, dict) and active.get("schema") == 2:
        from ..backup_schema import validate_backup
        validate_backup(active)
        if "legacy_archive" in active:
            raise MigrationError("The referenced recovery archive is missing")
    else:
        from .backup_v1 import validate_backup
        validate_backup(active)
    expected = [ACTIVE]
    if LEGACY in values:
        expected.append(LEGACY)
    digests = active.get("recovery_archives", [])
    if digests != list(recoveries):
        raise MigrationError("Recovery archive references do not match members")
    expected.extend("legacy/recovery-"+digest+".anipresence" for digest in digests)
    if names != expected:
        raise MigrationError("Unsupported backup member list")
    if include_recoveries:
        return active, values.get(LEGACY), recoveries
    if recoveries:
        raise MigrationError("This operation requires a single converted backup, not a profile bundle")
    return active, values.get(LEGACY)


def _write_new(path, members, *, checkpoint=None):
    path = Path(path).resolve()
    if path.exists():
        raise MigrationError("Backup conversion/recovery requires a new destination")
    raw = {name: (encode(value)+"\n").encode("utf-8") for name, value in members.items()}
    if any(len(value) > MAX_SOURCE for value in raw.values()) or sum(map(len, raw.values())) > MAX_BUNDLE:
        raise MigrationError("Converted backup exceeds the expanded size limit")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    signal = checkpoint or (lambda _: None)
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".backup-migration-", delete=False) as stream:
            temporary = Path(stream.name)
            with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, value in raw.items():
                    archive.writestr(name, value)
            stream.flush(); os.fsync(stream.fileno())
        # Verify the complete staged bundle before exposing it. Hard-linking the
        # same-volume temporary file fails rather than replacing a concurrent file.
        read_bundle(temporary)
        signal("staged")
        os.link(temporary, path)
        signal("published")
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    return str(path)


def convert(source, destination, *, checkpoint=None):
    active, existing = read_bundle(source)
    if existing is not None or active.get("schema") == 2:
        raise MigrationError("Backup is already converted")
    cleaned, legacy = split_legacy_backup(active)
    output = _write_new(destination, {ACTIVE: cleaned, LEGACY: legacy}, checkpoint=checkpoint)
    return {"path": output, "schema": 2, "documents": len(cleaned["documents"]),
            "archived_documents": len(legacy["documents"]), "archived_sessions": len(legacy["reading_sessions"]),
            "source_sha256": legacy["source_sha256"], "profile_modified": False}


def recover(source, destination, *, checkpoint=None):
    active, legacy = read_bundle(source)
    if legacy is None:
        raise MigrationError("Recovery requires a converted backup with its legacy archive")
    original = recover_legacy_backup(active, legacy)
    output = _write_new(destination, {ACTIVE: original}, checkpoint=checkpoint)
    return {"path": output, "schema": 1, "documents": len(original["documents"]),
            "source_sha256": legacy["source_sha256"], "profile_modified": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("convert", "recover"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps((convert if args.command == "convert" else recover)(args.source, args.destination)))
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc)+"\n")
