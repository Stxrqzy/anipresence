from types import SimpleNamespace
import pytest

from src.core import local_players as players


@pytest.mark.parametrize("name,expected", [
    (r"C:\Private\Alice\[Group] Example Anime - 03 [1080p].mkv", ("Example Anime", 3)),
    ("Example.Anime.S02E05.mp4", ("Example Anime Season 2", 5)),
    ("Example - 12.50.mkv", ("Example", "12.50")),
    ("Example - OVA2.mkv", ("Example", "OVA2")),
    ("Example - 2025.mp4", None), ("Example.mkv", None), ("https://invalid/Example-3.mkv", None)
])
def test_filename_never_includes_path_or_guesses_ambiguous_files(name, expected):
    assert players.parse_filename(name) == expected


def test_local_sources_are_opt_in_and_fall_back_to_playing_player(monkeypatch):
    calls = []
    def mpv():
        calls.append("mpv")
        return players.detection("mpv", "Example - 02.mkv", 10, 100, True)
    def vlc(password):
        calls.append("vlc")
        return players.detection("VLC", r"C:\Private\Example - 01.mkv", 15, 100, False, 2)
    monkeypatch.setattr(players, "mpv", mpv)
    monkeypatch.setattr(players, "vlc", vlc)
    cfg = SimpleNamespace(mpv_enabled=False, vlc_enabled=False, vlc_password="private")
    assert not players.active(cfg) and not calls
    cfg.mpv_enabled = cfg.vlc_enabled = True
    item = players.active(cfg)
    assert item.website == "VLC" and item.video.playback_rate == 2
    assert item.url == "" and "Private" not in repr(item)
    assert players.detection("mpv", "Example - 01.mkv", float("nan"), 100, False) is None
