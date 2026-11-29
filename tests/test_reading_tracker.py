from types import SimpleNamespace

import pytest

from src.core import reading_tracker
from src.core.reading import ReadingLibrary
from src.core.reading_tracker import ReadingTracker


@pytest.fixture
def tracking(tmp_path, monkeypatch):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(reading_tracker, "time", SimpleNamespace(
        monotonic=lambda: clock.now, time=lambda: 1700000000+clock.now))
    path = tmp_path / "private.sqlite3"
    for account, identity in (("Alice", 1), ("Bob", 2)):
        ReadingLibrary(path, account).save(
            {"anilist_id": identity, "title": account}, chapter="1",
            url="https://reader.example/story/chapter-1")
    return ReadingTracker(path), clock, path


def tabs(stamp="one", document="doc", age=0, focused=True):
    return [("tab", {"url": "https://reader.example/story/chapter-2.50",
                     "visibility": "visible", "focused": focused,
                     "reading": {"sample": stamp, "document": document,
                                 "interactionAge": age, "fraction": .5}})]


def total(path, account):
    return sum(row["seconds"] for row in ReadingLibrary(path, account).store.sessions())


def test_heartbeats_reloads_and_disable_do_not_duplicate_reading(tracking):
    tracker, clock, path = tracking
    tracker.update(tabs(), "Alice", 1, True)
    clock.now += 5
    assert tracker.update(tabs("two"), "Alice", 1, True)["seconds"] == 5
    clock.now += 5
    assert tracker.update(tabs("two"), "Alice", 1, True)["seconds"] == 5
    tracker.flush()
    tracker.flush()
    assert total(path, "Alice") == 5
    # Reloading the same URL starts a distinct measurement, with no bridging time.
    assert tracker.update(tabs("three", "new-doc"), "Alice", 1, True)["seconds"] == 0
    clock.now += 4
    tracker.update(tabs("four", "new-doc"), "Alice", 1, True)
    tracker.update(tabs("five", "new-doc"), "Alice", 1, False)
    assert total(path, "Alice") == 9


def test_account_switch_flushes_only_to_original_owner(tracking):
    tracker, clock, path = tracking
    tracker.update(tabs(), "Alice", 1, True)
    clock.now += 6
    tracker.update(tabs("two"), "Alice", 1, True)
    state = tracker.update(tabs("three"), "Bob", 2, True)
    assert state["entry"]["anilist_id"] == 2 and state["seconds"] == 0
    clock.now += 3
    tracker.update(tabs("four"), "Bob", 2, True)
    tracker.reset()
    assert total(path, "Alice") == 6
    assert total(path, "Bob") == 3


def test_extension_numeric_sample_ids_measure_once(tracking):
    tracker, clock, path = tracking
    tracker.update(tabs(1700000000000), "Alice", 1, True)
    clock.now += 3
    assert tracker.update(tabs(1700000003000), "Alice", 1, True)["seconds"] == 3
    clock.now += 3
    assert tracker.update(tabs(1700000003000), "Alice", 1, True)["seconds"] == 3
    tracker.reset()
    assert total(path, "Alice") == 3


@pytest.mark.parametrize("invalid", [
    tabs(age=91), tabs(age=float("nan")), tabs(age=float("inf")),
    tabs(focused=False), tabs(stamp=""), tabs(document=""), [],
])
def test_invalid_or_inactive_samples_end_measurement_without_bridging(tracking, invalid):
    tracker, clock, path = tracking
    tracker.update(tabs(), "Alice", 1, True)
    clock.now += 5
    tracker.update(tabs("two"), "Alice", 1, True)
    clock.now += 5
    assert tracker.update(invalid, "Alice", 1, True) is None
    clock.now += 5
    assert tracker.update(tabs("three"), "Alice", 1, True)["seconds"] == 0
    assert total(path, "Alice") == 5


def test_stale_reports_and_multiple_focused_tabs_cannot_extend_measurement(tracking):
    tracker, clock, path = tracking
    tracker.update(tabs(), "Alice", 1, True)
    clock.now += 5
    tracker.update(tabs("two"), "Alice", 1, True)
    clock.now += 16
    assert tracker.update(tabs("two"), "Alice", 1, True) is None
    assert tracker.update(tabs("three") + [("other", tabs("three")[0][1])], "Alice", 1, True) is None
    assert total(path, "Alice") == 5
