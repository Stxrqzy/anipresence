import copy
import pytest
from src.core.arcs import bundled, validate, groups, episodes, progress, ArcRepository


def test_source_ranges_numbering_and_discontinuous_arcs():
    rows = bundled()
    assert set(rows) == {21, 269, 11061}
    assert sum(len(episodes(a)) for a in rows[11061]["arcs"]) == 148
    assert sum(len(episodes(a)) for a in rows[269]["arcs"]) == 366
    loguetown = next(a for a in rows[21]["arcs"] if a["id"] == "loguetown")
    assert episodes(loguetown) == [45, 48, 49, 50, 51, 52, 53]
    classified = groups(rows[21], 1200)
    assert classified[-1]["episodes"] == list(range(1156, 1201))
    assert sum(len(r["episodes"]) for r in classified) == 1200
    assert rows[21]["source"]["license"] == "CC-BY-SA-4.0"


def test_no_offset_inference_or_fabricated_metadata(tmp_path):
    repo = ArcRepository(tmp_path / "private.sqlite3", "Alice")
    assert repo.get(999999) is None
    assert groups(None, 3)[0]["episodes"] == [1, 2, 3]
    assert repo.get(116674) is None  # Bleach TYBW is not original Bleach.


@pytest.mark.parametrize("change", ["overlap", "negative", "float", "numbering", "source", "duplicate"])
def test_reject_ambiguous_or_invalid_corrections(change):
    doc = copy.deepcopy(bundled()[11061])
    if change == "overlap": doc["arcs"][1]["ranges"] = [[25, 38]]
    if change == "negative": doc["arcs"][0]["ranges"] = [[0, 26]]
    if change == "float": doc["arcs"][0]["ranges"] = [[1.5, 26]]
    if change == "numbering": doc["numbering"] = "absolute-assumed"
    if change == "source": doc.pop("source")
    if change == "duplicate": doc["arcs"][1]["id"] = doc["arcs"][0]["id"]
    with pytest.raises(ValueError): validate(doc)


def test_manual_override_is_account_scoped_and_resettable(tmp_path):
    path = tmp_path / "private.sqlite3"
    alice, bob = ArcRepository(path, "Alice"), ArcRepository(path, "Bob")
    doc = alice.get(11061); doc["arcs"][0]["name"] = "My correction"
    alice.save(11061, doc)
    assert alice.get(11061)["arcs"][0]["name"] == "My correction"
    assert bob.get(11061)["arcs"][0]["name"] == "Hunter Exam"
    alice.reset(11061)
    assert alice.get(11061) == bob.get(11061)
    assert progress([1, 2, 3], {"progress": 2, "episodes": {2: {"fraction": .4}, 3: {"watched": True}}}) == 2
