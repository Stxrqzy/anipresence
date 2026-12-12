import json
import uuid
import pytest

from src.core.migrations.legacy_guides import validate_guide, decode_guide


def guide():
    return {"schema": 1, "title": "Mixed route", "entries": [
        {"id": uuid.uuid4().hex, "media": "anilist:ANIME:20", "title": "Anime", "start": "1", "end": "12"},
        {"id": uuid.uuid4().hex, "media": "anilist:MANGA:30012", "title": "Manga", "start": "12.5", "end": "20.5"},
    ]}


def test_archived_guide_decimal_ranges_are_exact():
    route = validate_guide(guide())
    assert route["entries"][1]["start"] == "12.5"
    assert route["entries"][1]["end"] == "20.5"


@pytest.mark.parametrize("change", [
    {"schema": 99}, {"entries": "not a list"}, {"source": "javascript:alert(1)"},
    {"title": "x"*201},
])
def test_import_validation(change):
    with pytest.raises(ValueError):
        decode_guide(json.dumps(dict(guide(), **change)).encode())
