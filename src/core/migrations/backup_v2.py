"""Pure schema-1 backup conversion/recovery, also used by the anime-only importer.

Legacy data stays outside active schema 2. These functions never open a profile
or contact AniList.
"""
import copy
import hashlib

from .preferences_v1 import transform_preferences
from .reading_v1 import MigrationError, encode, transform_document


def split_legacy_backup(manifest):
    from .backup_v1 import validate_backup
    validate_backup(manifest)
    if "legacy_archive" in manifest:
        raise MigrationError("Legacy backup contains reserved migration metadata")
    active = copy.deepcopy(manifest)
    active["schema"] = 2
    sessions = active.pop("reading_sessions")
    active["preferences"], preferences = transform_preferences(active["preferences"])
    documents, archived, positions = [], [], []
    for index, original in enumerate(active["documents"]):
        clean = transform_document(original["collection"], original["identity"], original["body"])
        if clean != original["body"]:
            archived.append(copy.deepcopy(original))
            positions.append(index)
        if clean is not None:
            row = dict(original, body=clean)
            if clean != original["body"]:
                row["revision"] += 1
            documents.append(row)
    active["documents"] = documents
    legacy = {"schema": 1, "migration": "anime-only-backup-v1", "source_schema": manifest["schema"],
              "source_sha256": hashlib.sha256(encode(manifest).encode()).hexdigest(),
              "documents": archived, "document_positions": positions,
              "reading_sessions": sessions, "preferences": preferences}
    legacy["sha256"] = hashlib.sha256(encode(legacy).encode()).hexdigest()
    active["legacy_archive"] = {"migration": legacy["migration"], "sha256": legacy["sha256"]}
    return active, legacy


def _recover_legacy_backup(active, legacy):
    """Reconstruct the mixed backup in memory, leaving both inputs untouched."""
    if not isinstance(active, dict) or active.get("schema") != 2 or not isinstance(legacy, dict):
        raise MigrationError("Invalid anime-only backup or archive")
    fields = {"schema", "migration", "source_schema", "source_sha256", "documents",
              "document_positions", "reading_sessions", "preferences", "sha256"}
    if (set(legacy) != fields or legacy["schema"] != 1 or legacy["source_schema"] != 1
            or not isinstance(legacy["documents"], list) or not isinstance(legacy["reading_sessions"], list)
            or not isinstance(legacy["preferences"], dict)
            or not isinstance(active.get("documents"), list) or not isinstance(active.get("preferences"), dict)
            or any(not isinstance(row, dict) or not {"owner", "collection", "identity"} <= set(row)
                   for row in legacy["documents"] + active["documents"])):
        raise MigrationError("Invalid backup archive structure")
    digest = hashlib.sha256(encode({key: value for key, value in legacy.items() if key != "sha256"}).encode()).hexdigest()
    if (legacy.get("migration") != "anime-only-backup-v1" or digest != legacy.get("sha256")
            or active.get("legacy_archive") != {"migration": legacy["migration"], "sha256": digest}):
        raise MigrationError("Backup archive integrity check failed")
    result = copy.deepcopy(active)
    result.pop("legacy_archive")
    result["schema"] = legacy["source_schema"]
    result["reading_sessions"] = copy.deepcopy(legacy["reading_sessions"])
    result["preferences"].update(copy.deepcopy(legacy["preferences"]))
    restored = {(row["owner"], row["collection"], row["identity"]): copy.deepcopy(row) for row in legacy["documents"]}
    rows = []
    for row in result["documents"]:
        key = row["owner"], row["collection"], row["identity"]
        rows.append(restored.pop(key, row))
    positions = legacy.get("document_positions")
    if (not isinstance(positions, list) or len(positions) != len(legacy["documents"])
            or any(type(index) is not int or index < 0 for index in positions)
            or sorted(set(positions)) != positions):
        raise MigrationError("Invalid archived backup positions")
    for index, row in zip(positions, legacy["documents"]):
        key = row["owner"], row["collection"], row["identity"]
        if key in restored:
            if index > len(rows):
                raise MigrationError("Invalid archived backup position")
            rows.insert(index, restored.pop(key))
    result["documents"] = rows
    from .backup_v1 import validate_backup
    validate_backup(result)
    if hashlib.sha256(encode(result).encode()).hexdigest() != legacy["source_sha256"]:
        raise MigrationError("Backup data differs from the archived source")
    return result


def recover_legacy_backup(active, legacy):
    """Validate all archived shapes before reconstructing the original manifest."""
    try:
        original = _recover_legacy_backup(active, legacy)
        expected_active, expected_legacy = split_legacy_backup(original)
        if active != expected_active or legacy != expected_legacy:
            raise MigrationError("Backup differs from its canonical converted source")
        return original
    except (TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
        raise MigrationError("Malformed backup recovery data") from exc
