import copy
import json

import pytest

from src.core.migrations.preferences_v1 import archive_preferences, recover_preferences, transform_preferences
from src.core.migrations.backup_v2 import split_legacy_backup, recover_legacy_backup
from src.core.migrations.reading_v1 import MigrationError


def configuration():
    return {
        "navigation_version": 2, "current_tab": 7, "sidebar_order": [0, 3, 7, 5],
        "sidebar_hidden_pages": [2, 7], "reading_measurement_enabled": True, "reading_presence_enabled": False,
        "dashboard_order": ["hero", "reading", "watching", "chapters"], "dashboard_hidden": ["chapters", "statistics"],
        "dashboard_layouts": {"alice": {"order": ["reading", "queue", "watching"], "hidden": ["chapters"],
            "pinned": ["reading", "collections"], "sizes": {"reading": "large", "queue": "small"},
            "densities": {"chapters": "compact", "watching": "comfortable"}},
            "bob": {"order": ["hero", "watching"], "hidden": [], "pinned": [], "sizes": {}, "densities": {}}},
        "protected_credentials": {"ciphertext": "opaque-private-credential-envelope"},
        "anilist_sessions": {"alice": "legacy-private-token"},
        "theme": "light", "artwork_theme": "My manga-themed anime artwork", "font_family": "Figtree",
        "custom_themes": {"Example": {"background": "my-manga-wallpaper.png"}},
        "anilist_accounts": ["Alice", "Bob"], "anilist_username": "Alice"}


def test_preferences_are_archived_without_copying_credentials_and_recoverable(tmp_path):
    source, archive, recovered = tmp_path / "config.json", tmp_path / "legacy/preferences.json", tmp_path / "recovered.json"
    before = configuration(); source.write_text(json.dumps(before))
    result = archive_preferences(source, archive)
    after = json.loads(source.read_text())
    assert after["current_tab"] == 0 and after["sidebar_order"] == [0, 3, 5]
    assert after["dashboard_order"] == ["hero", "watching"]
    assert after["dashboard_layouts"]["alice"]["pinned"] == ["collections"]
    assert after["dashboard_layouts"]["bob"] == before["dashboard_layouts"]["bob"]
    assert after["protected_credentials"] == before["protected_credentials"]
    assert after["anilist_sessions"] == before["anilist_sessions"]
    assert "opaque-private-credential-envelope" not in archive.read_text()
    assert "legacy-private-token" not in archive.read_text()
    assert after["artwork_theme"] == before["artwork_theme"] and after["custom_themes"] == before["custom_themes"]
    assert result["fields"] == 8
    assert archive_preferences(source, archive)["already_applied"]
    recover_preferences(source, archive, recovered)
    assert json.loads(recovered.read_text()) == before
    with pytest.raises(MigrationError, match="new"):
        recover_preferences(source, archive, recovered)


@pytest.mark.parametrize("stage", ["archived", "replaced"])
def test_interrupted_preference_replacement_resumes_once(tmp_path, stage):
    source = tmp_path / "config.json"; source.write_text(json.dumps(configuration()))
    def fail(point):
        if point == stage:
            raise RuntimeError("Synthetic interruption")
    with pytest.raises(RuntimeError):
        archive_preferences(source, checkpoint=fail)
    archive_preferences(source)
    assert "reading_measurement_enabled" not in json.loads(source.read_text())
    assert archive_preferences(source)["already_applied"]


def test_concurrent_config_change_and_damaged_archive_fail_without_overwrite(tmp_path):
    source = tmp_path / "config.json"; before = configuration(); source.write_text(json.dumps(before))
    changed = dict(before, anilist_sessions={"alice": "new-token"})
    def concurrent(stage):
        if stage == "archived":
            source.write_text(json.dumps(changed))
    with pytest.raises(MigrationError, match="changed"):
        archive_preferences(source, checkpoint=concurrent)
    assert json.loads(source.read_text()) == changed
    archive = tmp_path / "legacy/preferences-v1.json"
    value = json.loads(archive.read_text()); value["fields"]["current_tab"] = 1
    archive.write_text(json.dumps(value))
    with pytest.raises(MigrationError, match="integrity"):
        archive_preferences(source)
    assert json.loads(source.read_text()) == changed


def test_malformed_layouts_do_not_silently_discard_preferences():
    value = configuration(); value["dashboard_layouts"]["alice"]["pinned"] = "reading"
    before = copy.deepcopy(value)
    with pytest.raises(MigrationError):
        transform_preferences(value)
    assert value == before


def test_old_backup_is_split_without_reintroducing_reading_and_recovers_exact_rows():
    from src.core.private_store import account_key
    owner = account_key("Alice")
    documents = [
        {"owner": owner, "collection": "reading", "identity": "anilist:MANGA:1", "revision": 1,
         "updated": 10, "body": {"anilist_id": 1, "chapter": "12.50", "volume": ""}},
        {"owner": owner, "collection": "workspace", "identity": "queue", "revision": 2,
         "updated": 11, "body": {"reading_minutes": 30, "watching_minutes": 70}},
        {"owner": owner, "collection": "library_meta", "identity": "anilist:ANIME:10", "revision": 3,
         "updated": 12, "body": {"notes": "An anime about manga artists"}},
    ]
    before = {"schema": 1, "app_version": "3.6.2", "created": 1000, "accounts": ["Alice"],
              "preferences": {"dashboard_order": ["hero", "reading", "watching"], "theme": "light"},
              "documents": documents, "reading_sessions": [], "histories": {}}
    active, archive = split_legacy_backup(before)
    assert before["schema"] == 1 and len(before["documents"]) == 3
    assert active["schema"] == 2 and "reading_sessions" not in active
    assert active["preferences"]["dashboard_order"] == ["hero", "watching"]
    assert len(active["documents"]) == 2 and active["documents"][1] == documents[2]
    assert active["documents"][0]["body"] == {"watching_minutes": 70}
    restored = recover_legacy_backup(active, archive)
    assert sorted(restored["documents"], key=lambda row: row["identity"]) == sorted(before["documents"], key=lambda row: row["identity"])
    assert restored["preferences"] == before["preferences"]
    archive["documents"][0]["body"]["chapter"] = "999"
    with pytest.raises(MigrationError, match="integrity"):
        recover_legacy_backup(active, archive)
