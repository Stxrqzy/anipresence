import copy

import pytest

from src.anime.details import entry_from_media
from src.core.bookmarks import Bookmarks
from src.core.collections import Collections, collection_entries
from src.core.migrations.reading_v1 import transform_document
from src.core.organization import normalize
from src.core.private_store import PrivateStore
from src.core.workspace import build_workspace


def test_legacy_bookmarks_cannot_hide_anime_by_filling_first_page(tmp_path):
    store = PrivateStore(tmp_path / "private.sqlite3", "Alice")
    service = Bookmarks(store)
    saved = service.save({"media": "anilist:ANIME:1", "unit": "12.50", "title": "Anime"})
    with store.connect() as db:
        db.executemany("INSERT INTO documents VALUES(?,?,?,?,?,?)", [
            (store.owner, "bookmarks", f"{i:032x}", 1, 1e20, '{"media":"anilist:MANGA:1","title":"Legacy","unit":"2"}')
            for i in range(501)])
    assert service.records(limit=1) == [saved]
    assert service.records(query="Legacy") == []
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM documents WHERE collection='bookmarks'").fetchone()[0] == 502


def test_active_bookmark_rejects_reading_and_archiver_preserves_original_fields(tmp_path):
    store = PrivateStore(tmp_path / "private.sqlite3", "Alice")
    service = Bookmarks(store)
    for body in ({"media": "anilist:MANGA:1"}, {"media": "anilist:ANIME:1", "page": "Extra"},
                 {"media": "anilist:ANIME:1", "volume": "3"}):
        with pytest.raises(ValueError):
            service.save(body)
    assert not service.records()
    original = {"media": "anilist:ANIME:1", "unit": "Special A", "volume": "Old annotation", "page": "12"}
    before = copy.deepcopy(original)
    clean = transform_document("bookmarks", "a"*32, original)
    assert clean == {"media": "anilist:ANIME:1", "unit": "Special A"} and original == before


def test_mixed_collection_projection_keeps_anime_without_rewriting_legacy(tmp_path):
    store = PrivateStore(tmp_path / "private.sqlite3", "")
    body = {"name": "Both", "mode": "manual", "members": ["anilist:ANIME:1", "anilist:MANGA:1"]}
    store.put("collections", "a"*32, body)
    anime = normalize({"anilist_id": 1, "title": "Anime"})
    legacy = {"media_type": "MANGA", "media_key": "anilist:MANGA:1", "title": "Legacy"}
    assert collection_entries(body, [anime, legacy]) == [anime]
    assert store.get("collections", "a"*32)["body"] == body
    with pytest.raises(ValueError):
        Collections(store).save(body)
    assert len(store.list("collections")) == 1


def test_cached_mixed_franchise_routes_cannot_break_anime_queue(tmp_path):
    store = PrivateStore(tmp_path / "private.sqlite3", "")
    store.put("franchise_routes", "1", {"entries": [
        {"media_type": "ANIME", "anilist_id": 1, "title": "Anime", "episodes": 12},
        {"media_type": "MANGA", "anilist_id": 2, "title": "Legacy"}]})
    result = build_workspace(store, [{"anilist_id": 3, "title": "Current"}], sections={"queue"})
    assert [entry["anilist_id"] for entry in result["queue"]] == [3]
    assert len(store.get("franchise_routes", "1")["body"]["entries"]) == 2


def test_catalogue_mapper_rejects_non_anime_without_relabeling():
    with pytest.raises(ValueError, match="anime"):
        entry_from_media({"id": 1, "type": "MANGA", "title": {"english": "Legacy"}})
