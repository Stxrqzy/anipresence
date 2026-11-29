from src.browser.readers import ReaderRegistry


def test_saved_chapter_association_preserves_decimals_and_rejects_other_hosts():
    entries = [{"anilist_id": 1, "url": "https://reader.example/book/chapter-12.5", "chapter": "12.5"}]
    registry = ReaderRegistry()
    assert registry.detect("https://reader.example/book/chapter-13.50", entries)[1].chapter == "13.50"
    assert registry.detect("https://reader.example/other/chapter-13.5", entries) is None
    assert registry.detect("https://reader.example.evil/book/chapter-13.5", entries) is None
    assert registry.detect("https://reader.example/book/chapter-13.5", entries * 2) is None


def test_opaque_reader_urls_only_match_the_saved_page():
    entries = [{"anilist_id": 1, "url": "https://reader.example/chapter/uuid",
                "chapter": "Extra 2"}]
    registry = ReaderRegistry()
    assert registry.detect(entries[0]["url"], entries)[1].chapter == "Extra 2"
    assert registry.detect("https://reader.example/chapter/other-uuid", entries) is None


def test_large_reader_library_indexes_saved_routes_without_ignoring_late_entries():
    entries = [{"anilist_id": i, "url": f"https://reader.example/title-{i}/chapter-1"} for i in range(1, 2001)]
    registry = ReaderRegistry()
    match = registry.detect("https://reader.example/title-2000/chapter-4.5", entries)
    assert match[0]["anilist_id"] == 2000 and match[1].chapter == "4.5"
    assert len(registry._index[registry.association_key("https://reader.example/title-2000/chapter-4.5")]) == 1
    # Rebinding after an explicit association edit must discard the old route.
    replacement = [dict(e) for e in entries]
    replacement[-1]["url"] = "https://reader.example/replacement/chapter-1"
    assert registry.detect("https://reader.example/title-2000/chapter-4.5", replacement) is None
