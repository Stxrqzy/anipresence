import json
import uuid
import pytest

from src.core.guides import GuideStore, validate_guide, decode_guide, guide_progress
from src.core.private_store import RevisionConflict


def guide():
    return {"schema": 1, "title": "Mixed route", "entries": [
        {"id": uuid.uuid4().hex, "media": "anilist:ANIME:20", "title": "Anime", "start": "1", "end": "12"},
        {"id": uuid.uuid4().hex, "media": "anilist:MANGA:30012", "title": "Manga", "start": "12.5", "end": "20.5"},
    ]}


def test_revisions_forks_and_portable_import(tmp_path):
    store = GuideStore(tmp_path / "private.sqlite3", "Alice")
    identity = uuid.uuid4().hex
    original = guide()
    store.save(identity, original)
    changed = dict(original, title="New title")
    store.save(identity, changed, expected=1)
    assert store.store.get("guides_revisions", identity+":1")["body"]["title"] == "Mixed route"
    with pytest.raises(RevisionConflict):
        store.save(identity, original, expected=1)
    fork = store.fork(identity)
    assert store.store.get("guides", fork)["body"]["forked_from"] == identity+"@2"
    export = tmp_path / "guide.json"
    store.export_file(identity, export)
    other = GuideStore(store.store.path, "Bob")
    imported = other.import_file(export)
    assert imported != identity
    assert other.store.get("guides", identity) is None
    assert other.store.get("guides", imported)["body"]["title"] == "New title"


def test_guide_progress_skip_is_not_watched_and_decimal_ranges_are_exact():
    route = validate_guide(guide())
    anime = [{"anilist_id": 20, "progress": 12}]
    reading = [{"anilist_id": 30012, "chapter": "20"}]
    progress = guide_progress(route, anime, reading)
    assert progress["completed"] == 1
    assert progress["next"]["media"] == "anilist:MANGA:30012"
    progress = guide_progress(route, anime, reading, {route["entries"][0]["id"]: "skip"})
    assert progress["completed"] == 0
    assert anime[0]["progress"] == 12


@pytest.mark.parametrize("change", [
    {"schema": 99}, {"entries": "not a list"}, {"source": "javascript:alert(1)"},
    {"title": "x"*201},
])
def test_import_validation(change):
    with pytest.raises(ValueError):
        decode_guide(json.dumps(dict(guide(), **change)).encode())
