import pytest

from src.core.organization import (Organization, backlog, generate_queue, library_snapshot,
                                   normalize, plan_session, queue_rules)
from src.core.private_store import PrivateStore
from src.core.collections import Collections, collection_entries, validate_collection, validate_rule
from src.core.decision import decide


def anime(identity=1, **values):
    return normalize(dict({"anilist_id": identity, "title": f"Title {identity}", "media_type": "ANIME",
        "status": "CURRENT", "progress": 2, "episodes": 12, "duration": 24,
        "genres": ["Action"], "mean_score": 80}, **values))


def manga(identity=1, **values):
    return dict({"anilist_id": identity, "title": f"Read {identity}", "media_type": "MANGA",
        "list_status": "CURRENT", "chapter": "12.50", "progress": 12, "chapters": 30}, **values)


def test_queue_resume_known_runtime_airing_and_duplicates():
    entry = anime()
    history = [{"anilist_id": 1, "episode": 3, "current_time": 600, "duration": 1440, "last_watched": 100}]
    queue = generate_queue([entry, entry], history, now=200)
    assert len(queue) == 1
    assert queue[0]["unit"] == "3"
    assert queue[0]["minutes"] == 14
    assert queue[0]["reasons"][0] == "Resume a partially watched episode"
    assert not generate_queue([anime(next_airing_episode=3, next_airing_at=300)], now=200)
    released = generate_queue([anime(next_airing_episode=3, next_airing_at=150)], now=200)
    assert "has aired" in released[0]["reasons"][0]
    assert not generate_queue([anime(progress=12)], now=200)
    assert not generate_queue([anime(status="COMPLETED")])
    assert generate_queue([anime(status="COMPLETED")], rules={"rewatch": True})[0]["unit"] == "1"


def test_legacy_reading_cannot_become_anime_queue_or_plan(tmp_path):
    legacy = manga()
    with pytest.raises(ValueError, match="anime"):
        normalize(legacy)
    with pytest.raises(ValueError, match="anime"):
        Organization(PrivateStore(tmp_path / "p.db", "Alice")).add(legacy, "12")
    assert not generate_queue([legacy], manual=[dict(legacy, queue_id="anilist:MANGA:1:12.50")])
    assert library_snapshot([anime(), legacy]) == [anime()]
    assert not backlog([legacy])
    assert not plan_session([dict(legacy, minutes=10)], 30)["entries"]
    # A legacy typed reference cannot bypass the boundary by omitting media_type.
    assert not library_snapshot([{"anilist_id": 1, "media_key": "anilist:MANGA:1"}])
    assert not library_snapshot([anime()], {"anilist:ANIME:1": {"media_type": "MANGA"}})
    assert "reading_minutes" not in queue_rules({"reading_minutes": 12})


def test_manual_queue_controls_account_restart_and_session_plan(tmp_path):
    path = tmp_path / "private.sqlite3"
    service = Organization(PrivateStore(path, "Alice"))
    identity = service.add(anime(), "3")
    service.store.put("workspace", "queue", queue_rules({"mode": "manual"}))
    service.control(identity, pinned=True, priority=3)
    reopened = Organization(PrivateStore(path, "Alice"))
    rows = generate_queue([anime()], manual=list(reopened.mapping("queue").values()),
                          rules=reopened.rules(), controls=reopened.mapping("queue_controls"))
    assert len(rows) == 1 and rows[0]["pinned"] and not rows[0]["automatic"]
    assert not Organization(PrivateStore(path, "Bob")).mapping("queue")
    assert plan_session(rows, 30)["minutes"] == 24
    assert not plan_session(rows, 15)["entries"]
    service.control(identity, done=True)
    assert not generate_queue([anime()], controls=service.mapping("queue_controls"))
    service.add(anime(), "3")
    assert generate_queue([anime()], controls=service.mapping("queue_controls"))


def test_order_snooze_and_unknown_estimates(tmp_path):
    service = Organization(PrivateStore(tmp_path / "p.db", "Alice"))
    entries = [anime(1), anime(2), anime(3, duration=10)]
    rows = generate_queue(entries)
    service.reorder([rows[2]["queue_id"], rows[0]["queue_id"], rows[1]["queue_id"]])
    reordered = generate_queue(entries, controls=service.mapping("queue_controls"))
    assert reordered[0]["queue_id"] == rows[2]["queue_id"]
    service.control(reordered[0]["queue_id"], snoozed_until=500)
    assert len(generate_queue(entries, controls=service.mapping("queue_controls"), now=200)) == 2
    assert len(generate_queue(entries, controls=service.mapping("queue_controls"), now=501)) == 3
    short = next(row for row in rows if row["anilist_id"] == 3)
    plan = plan_session([dict(rows[0], minutes=None), short], 15)
    assert plan["unknown"] == 1 and not plan["estimated"] and plan["minutes"] == 10
    with pytest.raises(ValueError):
        plan_session(rows, float("nan"))


def test_backlog_is_read_only_and_uses_known_activity():
    entries = [anime(progress=11, last_activity=100), anime(2, status="PLANNING", progress=0, last_activity=None),
               anime(3, status="PAUSED", snoozed_until=100*86400), anime(4, excluded=True)]
    rows = backlog(entries, now=40*86400)
    assert len(rows) == 1
    assert rows[0]["backlog_reasons"][0] == "Close to completion"
    assert entries[0]["status"] == "CURRENT"


def test_collections_boolean_exclusions_unknowns_and_live_membership(tmp_path):
    rule = {"group": "all", "rules": [
        {"group": "any", "rules": [{"field": "genres", "op": "contains", "value": "action"},
                                  {"field": "score", "op": "gte", "value": 90}]},
        {"group": "not", "rules": [{"field": "status", "op": "eq", "value": "COMPLETED"}]},
        {"field": "remaining_minutes", "op": "lte", "value": 60}]}
    body = validate_collection({"name": "Tonight", "rule": rule, "pinned": True, "color": "#7c5cff"})
    entries = [anime(1, progress=11), anime(2, duration=None), anime(3, status="COMPLETED")]
    assert [e["anilist_id"] for e in collection_entries(body, entries)] == [1]
    entries[0]["status"] = "COMPLETED"
    assert not collection_entries(body, entries)
    store = PrivateStore(tmp_path / "p.db", "a")
    identity = Collections(store).save(body)
    assert store.get("collections", identity)["body"]["pinned"]
    with pytest.raises(ValueError):
        validate_rule({"field": "__class__", "op": "eq", "value": "unsafe"})
    with pytest.raises(ValueError):
        validate_rule({"field": "score", "op": "gte", "value": float("inf")})
    assert collection_entries({"name": "Manual", "mode": "manual", "members": [entries[1]["media_key"]]}, entries) == [entries[1]]


def test_decision_filters_feedback_mood_and_deterministic_surprise():
    library = [anime(9, status="COMPLETED", score=90)]
    pool = [anime(1), anime(2, duration=60), anime(3, duration=None), anime(4, genres=["Drama"], mean_score=95)]
    result = decide(pool, library, minutes=30, mood="Exciting", minimum_score=80)
    assert [e["anilist_id"] for e in result] == [1, 4]
    assert result[0]["decision_reasons"][0] == "Mood match: Action"
    assert decide(pool, library, surprise="same") == decide(pool, library, surprise="same")
    assert not decide(pool, library, year_from=2000)
    assert not decide([manga()], [], minutes=15)


def test_queue_ignores_retired_rules_and_preserves_saved_preferences(tmp_path):
    service = Organization(PrivateStore(tmp_path / "private.sqlite3", "Alice"))
    saved = {"planned": False, "franchise": True, "guides": True, "rewatch": True}
    service.store.put("workspace", "queue", saved)
    rules = service.rules()
    assert rules == queue_rules({"planned": False, "rewatch": True})
    assert "franchise" not in rules and "guides" not in rules
    entries = [anime(1, status="COMPLETED"), anime(2, status="PLANNING", progress=0)]
    assert [row["queue_id"] for row in generate_queue(entries, rules=rules)] == ["anilist:ANIME:1:1"]
    assert service.store.get("workspace", "queue")["body"] == saved
