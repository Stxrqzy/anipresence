from dataclasses import replace

import pytest

from src.browser.detectors import VideoState
from src.core.media import MediaKey
from src.core.private_store import PrivateStore
from src.core.timeline import Timeline, coverage, measured_span


def player(position, **kwargs):
    return VideoState(has_video=True, current_time=position, duration=100, paused=False, ready_state=3, **kwargs)


def test_sampler_distinguishes_elapsed_time_speed_seeks_stalls_and_gaps():
    previous, span = measured_span(None, player(0, playback_rate=2), 10)
    assert span is None
    sample, span = measured_span(previous, player(20, playback_rate=2), 20)
    assert span == (0, 20, 10)
    for video, at in ((player(80, playback_rate=2), 30), (player(20, playback_rate=2), 30),
                      (player(40, playback_rate=2, seeking=True), 30),
                      (player(40, playback_rate=2, seek_generation=1), 30),
                      (replace(player(40, playback_rate=2), paused=True), 30),
                      (player(40, playback_rate=2, src="other"), 30),
                      (player(40, playback_rate=2), 60)):
        assert measured_span(sample, video, at)[1] is None
    assert measured_span(sample, player(float("nan")), 30) == (None, None)


def test_specials_remain_separate_from_numbered_progress_and_estimates(tmp_path):
    from src.core.playback import resume_entry, playback_state
    from src.core.watchlog import WatchLog
    log = WatchLog(tmp_path / "watchlog.json")
    entry = {"title": "Example", "anilist_id": 42, "status": "CURRENT", "progress": 12}
    log.set_anilist_sections({"Watching": [entry]})
    for unit in ("12", "12.0", "12.50", "SP1"):
        log.add("Example", unit, "Fixture", "", "", 10, media_id=42)
        recent = dict(entry, episode=unit, current_time=99, duration=100, coverage=.1)
        state = playback_state(recent, [recent], [entry])
        if unit != "12":
            assert not state["episodes"]
            assert resume_entry(recent, state)["episode"] == unit
    assert log.analytics()["unique_episode_total"] == 15


def test_coverage_is_union_and_rewatches_accounts_and_specials_are_independent(tmp_path):
    media = MediaKey("ANIME", 20)
    store = PrivateStore(tmp_path / "private.sqlite3", "Alice")
    service = Timeline(store)
    service.record(media, "12.5", 100, (0, 20, 10))
    body = service.record(media, "12.5", 100, (10, 30, 10))
    assert body["intervals"] == [[0, 30]] and body["elapsed"] == 20
    assert coverage(body) == .3
    assert service.episode(media, "SP1") is None
    cycle = service.start_cycle(media)
    assert service.episode(media, "12.5") is None
    service.record(media, "12.5", 100, (50, 70, 10))
    assert coverage(service.episode(media, "12.5", "first")) == .3
    assert coverage(service.episode(media, "12.5", cycle)) == .2
    assert Timeline(PrivateStore(store.path, "Bob")).episode(media, "12.5") is None
    assert Timeline(PrivateStore(store.path, "Alice")).cycles(media)["current"] == cycle


def test_changed_cut_does_not_inherit_coverage_and_invalid_spans_never_write(tmp_path):
    media = MediaKey("ANIME", 20)
    service = Timeline(PrivateStore(tmp_path / "private.sqlite3", ""))
    service.record(media, "1", 100, (0, 20, 10))
    assert service.record(media, "1", 120, (80, 100, 10))["intervals"] == [[80, 100]]
    for span in ((-1, 20, 10), (30, 20, 10), (0, 121, 10), (0, 20, 21)):
        with pytest.raises(ValueError):
            service.record(media, "1", 120, span)
    assert service.episode(media, "1")["intervals"] == [[80, 100]]


def test_timeline_survives_anime_backup_without_activating_reading(tmp_path):
    from src.config import ConfigManager
    from src.core.backup import create_backup, read_backup, restore_backup
    source, target = tmp_path / "source", tmp_path / "target"
    cfg = ConfigManager(source / "config.json")
    service = Timeline(PrivateStore(source / "private.sqlite3", ""))
    media = MediaKey("ANIME", 20)
    cycle = service.start_cycle(media)
    service.record(media, "OVA", 100, (0, 20, 10))
    legacy = dict(media=media.key, kind="arc", unit="1", favorite=True, rating=8)
    service.store.put("reactions", media.key+":arc:1", legacy)
    with pytest.raises(ValueError):
        service.react(media, "arc", "1", 9, True, 1)
    service.react(media, "episode", "1", 7, True, 0)
    bundle = tmp_path / "profile.anipresence"
    create_backup(cfg, source, bundle)
    restore_backup(ConfigManager(target / "config.json"), target, read_backup(bundle))
    restored = Timeline(PrivateStore(target / "private.sqlite3", ""))
    assert restored.cycles(media)["current"] == cycle
    assert restored.episode(media, "OVA")["intervals"] == [[0, 20]]
    assert restored.store.get("reactions", media.key+":arc:1")["body"] == legacy
    assert restored.reaction(media, "episode", "1")["body"]["rating"] == 7
