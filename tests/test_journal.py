import pytest
from src.core.journal import Journal
from src.core.media import MediaKey
from src.core.private_store import RevisionConflict


def test_journal_scopes_media_units_accounts_and_revisions(tmp_path):
    path = tmp_path / "private.sqlite3"
    journal = Journal(path, "Alice")
    anime, other = MediaKey("ANIME", 1), MediaKey("ANIME", 2)
    journal.save(anime, "5", "A thought", ["favorite"], 8, 23.5, expected=0)
    assert journal.get(other, "5") is None
    assert journal.get(anime, "6") is None
    assert Journal(path, "Bob").get(anime, "5") is None
    assert journal.get(anime, "5")["body"]["bookmark"] == 23.5
    with pytest.raises(RevisionConflict):
        journal.save(anime, "5", "Stale edit", [], expected=0)
    with pytest.raises(ValueError):
        journal.save(anime, "5", "", [], float("nan"))
