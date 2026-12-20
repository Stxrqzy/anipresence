import pytest
from src.config import Config
from src.core.presence import TOKENS, build_presence, validate_template, artwork_url, upgrade_template


def sample():
    return dict(title="Example",anilist_id=7,episode=3,episodes_total=12,episode_title="Secret reveal",
                website="Site",current_time=100,duration=1440,session_start=10,
                url="https://example.com/episode-3",anilist_url="https://anilist.co/anime/7",cover_url="https://example.com/cover.jpg")


def test_legacy_templates_drop_retired_clauses_even_with_old_metadata():
    import copy
    design = {"enabled": True, "profiles": {"watching": {
        "details": "{title}", "state": "{episode} · {arc_name} · Arc {arc_episode}/{arc_total} · {arc_progress}%"}}}
    original = copy.deepcopy(design)
    cfg = Config(presence_design=design)
    data = dict(sample(), arc_name="Future secret", arc_episode=2, arc_total=8, arc_progress=25, arc_start=2, progress=0)
    assert build_presence(data, cfg)["state"] == "Episode 3 of 12"
    assert build_presence(sample(), cfg)["state"] == "Episode 3 of 12"
    cfg.spoiler_protection = True
    state = build_presence(data, cfg)["state"]
    assert "Future" not in state and "Arc" not in state and "%" not in state
    assert build_presence(dict(data, progress=2), cfg)["state"] == "Episode 3 of 12"
    cfg.presence_design["spoiler_free"] = True
    assert "Future" not in build_presence(data, cfg)["state"]
    cfg.presence_design.pop("spoiler_free")
    assert design == original
    assert not any(t.startswith("arc_") for t in TOKENS)
    assert upgrade_template("{title} {arc_name} | Arc {arc_progress}% | {site}") == "{title} · {site}"
    assert upgrade_template("{{arc_name}}") == "{{arc_name}}"
    assert upgrade_template("{arc_name}") == ""
    for token in ("arc_name", "arc_episode", "arc_total", "arc_progress"):
        with pytest.raises(ValueError):
            validate_template("{" + token + "}")
    with pytest.raises(ValueError):
        upgrade_template("{title} · {unknown} {arc_name}")


def test_designer_profiles_match_live_payload_and_pause_removes_timestamps():
    config=Config(presence_design={"enabled":True,"profiles":{"watching":{"details":"{title} · {site}","state":"Episode {progress}/{total}"}}})
    payload=build_presence(sample(),config,now=1000)
    assert payload["details"] == "Example · Site"
    assert payload["state"] == "Episode 3/12"
    assert (payload["start"],payload["end"]) == (900,2340)
    paused=build_presence(dict(sample(),paused=True),config,now=1000)
    assert paused["state"].startswith("Paused")
    assert paused["start"] is None and paused["end"] is None
    assert build_presence(dict(sample(),rewatching=True),config)["state"].startswith("Rewatching")


def test_spoiler_mode_redacts_all_episode_channels_even_with_custom_templates():
    design={"enabled":True,"spoiler_free":True,"profiles":{"spoiler":{"details":"{title}","state":"{episode} · {episode_name} · {progress} · {total} · {airing}"}},
            "artwork":{"7":"https://example.com/spoiler.jpg"}}
    payload=build_presence(sample(),Config(presence_design=design),now=1000)
    assert payload["state"] == "Watching"
    assert payload["large_image"] is None and payload["start"] is None and payload["end"] is None
    assert payload["buttons"] == [{"label":"Open AniList","url":"https://anilist.co/anime/7"}]


def test_override_is_specific_and_respects_existing_cover_setting():
    design={"enabled":True,"artwork":{"7":"https://example.com/custom.png"},"watch_button":False,"timing":"hidden"}
    assert build_presence(sample(),Config(presence_design=design))["large_image"].endswith("custom.png")
    other=build_presence(dict(sample(),anilist_id=8),Config(presence_design=design))
    assert other["large_image"].endswith("cover.jpg") and other["start"] is None
    assert len(other["buttons"]) == 1
    assert build_presence(sample(),Config(presence_design=design,presence_cover_art=False))["large_image"] is None
    for invalid in ("file:///C:/image.png","http://example.com/a.png","https://user:secret@example.com/a.png"):
        assert not artwork_url(invalid)


@pytest.mark.parametrize("template",["{title.__class__}","{title!r}","{title:>200}","{unknown}","{"])
def test_unsafe_or_unknown_template_fields_are_rejected(template):
    with pytest.raises(ValueError):validate_template(template)
