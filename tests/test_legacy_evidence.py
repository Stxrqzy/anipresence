import pytest
from src.core.migrations.legacy_evidence import validate_span


def test_evidence_preserves_special_chapters_and_conflicting_claims(tmp_path):
    base = {"kind": "classification", "first": 12, "last": 14, "category": "filler",
            "source": "https://example.org/episode-notes", "note": "User-cited source"}
    rows = [base, dict(base, category="mixed"),
            dict(base, kind="adaptation", target="anilist:MANGA:12", chapter_start="12.50", chapter_end="Special 13")]
    loaded = [validate_span(row) for row in rows]
    assert len(loaded) == 3
    assert loaded[-1]["chapter_start"] == "12.50"
    for values in (dict(base, source=""), dict(base, source="javascript:alert(1)"), dict(base, first=15)):
        with pytest.raises(ValueError):
            validate_span(values)
