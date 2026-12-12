"""Synthetic source-parity evidence, not live website certification."""
import copy
from dataclasses import asdict

import pytest

from src.browser.detectors import DetectorRegistry, PageContext
from src.browser.official import CUSTOM_ID, packages, steps
from src.core.integrations import IntegrationManager, IntegrationRuntime, digest, registry, validate


CASES = [
    ("https://www.crunchyroll.com/watch/1/example", "Watch Example Episode 5 on Crunchyroll", {}),
    ("https://www.hidive.com/stream/example/season-1/5", "", {}),
    ("https://netflix.com/watch/1", "Example Episode 5 | Netflix", {}),
    ("https://hulu.com/watch/1", "Watch Example Episode 5 Streaming", {}),
    ("https://gogoanime.example/example-episode-5", "", {}),
    ("https://gogo-stream.example/example-episode-5", "", {}),
    ("https://gogoplay.example/example-episode-5", "", {}),
    ("https://aniwave.example/watch/example.abc1234?ep=5", "Example", {}),
    ("https://9anime.example/watch/example?ep=5", "Example", {}),
    ("https://hianime.example/watch/example?ep=5", "Example", {}),
    ("https://aniwatch.example/watch/example?ep=5", "Example", {}),
    ("https://zoro.example/watch/example?ep=5", "Example", {}),
    *[(f"https://animepahe.{suffix}/an/example/5", "", {}) for suffix in ("ru", "com", "net", "org")],
    ("https://miruro.example/watch/123/example?ep=5", "", {}),
    ("https://miruro.example/info?id=123&ep=5", "Example Episode 5", {}),
    *[(f"https://{host}/ani/example-123-token?ep=opaque", "Watch Example Episode 4",
       {"episode": 5, "episode_title": "Live episode"}) for host in ("ani.pm", "www.ani.pm", "anipm.pk", "ani.nz", "ani.vg")],
    ("https://ani.pm/anime/example-123-token/episode-5", "", {}),
    ("https://bilibili.tv/play/1", "Example Episode 5", {}),
    ("https://bilibili.com/play/1", "Example Episode 5", {}),
    *[(f"https://{host}/watch/example", "Example Episode 5", {}) for host in (
        "primevideo.com", "disneyplus.com", "wco.example", "wcostream.example", "wcofun.example",
        "watchcartoononline.example", "kissanime.example", "animetwist.example", "animedao.example",
        "animekisa.example", "kaa.example")],
    ("https://my-anime.example/watch/example", "Example Episode 5", {}),
]


def managed(tmp_path, custom=None):
    runtime = IntegrationRuntime(tmp_path / "private.sqlite3")
    runtime.refresh("Alice")
    detector = DetectorRegistry(custom_sites=custom)
    detector.integration_runtime = runtime
    return detector, runtime


@pytest.mark.parametrize("url,title,extra", CASES)
def test_every_original_family_and_alias_retains_output(tmp_path, url, title, extra):
    custom = [{"host": "my-anime.example", "name": "My anime"}]
    old = DetectorRegistry(custom)
    current, runtime = managed(tmp_path, custom)
    context = PageContext(url, title, **extra)
    original, migrated = old.detect(context), current.detect(context)
    assert original is not None and migrated is not None
    assert migrated.extension_id in packages()
    fields = asdict(migrated); fields["extension_id"] = ""
    assert fields == asdict(original)
    assert migrated.extension_id in runtime.health


def test_crunchyroll_structured_data_and_navigation_parity(tmp_path):
    detector, _ = managed(tmp_path)
    data = '{"props":{"episode":{"__typename":"Episode","seriesTitle":"Structured","episodeNumber":7}}}'
    result = detector.detect(PageContext("https://crunchyroll.com/watch/1", "Stale", next_data=data))
    assert (result.cleaned_title, result.episode, result.source) == ("Structured", 7, "next_data")
    for url in ("https://crunchyroll.com/", "https://hianime.example/browse",
                "https://ani.pm/anime/example-123", "https://miruro.example/genre/action"):
        assert detector.detect(PageContext(url, "Example Episode 5")) is None


def test_preinstalled_default_and_once_only_preserve_disabled_settings_and_uninstall(tmp_path):
    path = tmp_path / "private.sqlite3"
    old = IntegrationManager(path, "Alice", app_version="3.6.2", bootstrap=False)
    old.install("retrocrush-episodes", "1.0.0")
    old.action("retrocrush-episodes", "disable")
    row = old.store.get("integrations", "retrocrush-episodes")
    row["body"]["settings"] = {"custom": "preserve"}
    old.store.put("integrations", row["identity"] if "identity" in row else "retrocrush-episodes", row["body"])
    manager = IntegrationManager(path, "Alice")
    assert len(manager.installed()) == 22
    migrated = manager.installed()["retrocrush-episodes"]["body"]
    assert not migrated["enabled"] and migrated["package"]["version"] == "1.0.0"
    assert migrated["settings"] == {"custom": "preserve"}
    manager.action("official-netflix", "uninstall")
    assert "official-netflix" not in IntegrationManager(path, "Alice").installed()
    assert "official-netflix" in IntegrationManager(path, "Bob").installed()
    assert IntegrationManager(path, "Bob").installed()["retrocrush-episodes"]["body"]["enabled"]


def test_legacy_retrocrush_upgrade_preserves_enabled_scope_and_settings(tmp_path):
    path = tmp_path / "private.sqlite3"
    old = IntegrationManager(path, "Alice", app_version="3.6.2", bootstrap=False)
    old.install("retrocrush-episodes", "1.1.0")
    before = old.installed()["retrocrush-episodes"]["body"]
    old.store.put("integrations", "retrocrush-episodes", dict(before, settings={"example": 1}))
    current = IntegrationManager(path, "Alice")
    body = current.installed()["retrocrush-episodes"]["body"]
    assert body["settings"] == {"example": 1} and body["previous"] == before["package"]
    assert body["package"]["version"] == "1.2.0" and body["package"] in current.active()


def test_disable_removes_actual_detector_and_its_duplicate_fallback(tmp_path):
    detector, runtime = managed(tmp_path)
    context = PageContext("https://gogoanime.example/example-episode-5", "Example Episode 5")
    assert detector.detect(context)
    manager = IntegrationManager(runtime.path, "Alice")
    manager.action("official-gogoanime", "disable")
    runtime.checked = 0; runtime.refresh("Alice")
    assert detector.detect(context) is None
    manager.action("official-gogoanime", "enable")
    runtime.checked = 0; runtime.refresh("Alice")
    assert detector.detect(context).extension_id == "official-gogoanime"


def test_custom_overlap_preferences_priorities_and_account_boundaries(tmp_path):
    custom = [{"host": "crunchyroll.com", "name": "My override"}]
    detector, runtime = managed(tmp_path, custom)
    manager = IntegrationManager(runtime.path, "Alice")
    context = PageContext("https://crunchyroll.com/watch/example", "Example Episode 5")
    assert detector.detect(context).website == "Crunchyroll"
    assert runtime.last_conflict["candidates"] == ["official-crunchyroll", CUSTOM_ID]
    manager.prefer("crunchyroll.com", CUSTOM_ID)
    runtime.checked = 0; runtime.refresh("Alice")
    assert detector.detect(context).website == "My override"
    assert runtime.last_conflict["preferred"]
    manager.prefer("crunchyroll.com", None); manager.priority(CUSTOM_ID, -1)
    runtime.checked = 0; runtime.refresh("Alice")
    assert detector.detect(context).website == "My override"
    runtime.refresh("Bob")
    assert detector.detect(context).website == "Crunchyroll"
    manager.action(CUSTOM_ID, "disable")
    with pytest.raises(ValueError, match="enabled"):
        manager.prefer("crunchyroll.com", CUSTOM_ID)


def test_native_allowlist_cannot_be_replaced_by_downloaded_code_or_patterns(tmp_path):
    package = copy.deepcopy(packages()["official-crunchyroll"])
    package["rules"]["adapter"] = "os.system"
    with pytest.raises(ValueError, match="compiled-in"):
        validate(package)
    package = copy.deepcopy(packages()["official-crunchyroll"])
    package["hosts"] = [".*"]
    with pytest.raises(ValueError, match="compiled-in"):
        validate(package)
    manager = IntegrationManager(tmp_path / "private.sqlite3", "Alice")
    row = manager.store.get("integrations", "official-crunchyroll")
    row["body"]["package"] = package
    manager.store.put("integrations", "official-crunchyroll", row["body"])
    assert "official-crunchyroll" not in {value["id"] for value in manager.active()}


def test_generic_gogo_fallback_priority_is_retained():
    rows = [(priority, identity) for priority, identity, _ in steps()]
    assert rows.count((400, "official-gogoanime")) == 1
    assert rows.count((1108, "official-gogoanime")) == 1
    assert len(rows) == 22 and len(packages()) == 21


def test_incompatible_newest_version_does_not_hide_compatible_update(tmp_path):
    catalogue = copy.deepcopy(registry())
    package = copy.deepcopy(catalogue[("retrocrush-episodes", "1.1.0")]["package"])
    package.update(version="2.0.0", min_app="9.0.0", max_app="9.99.99")
    catalogue[(package["id"], package["version"])] = {
        "package": package, "digest": digest(package), "reviewed": "Synthetic", "revoked": False}
    manager = IntegrationManager(tmp_path / "private.sqlite3", "Alice", app_version="3.6.2", catalogue=catalogue)
    manager.install("retrocrush-episodes", "1.0.0")
    available = next(row for row in manager.available() if row["package"]["id"] == package["id"])
    assert available["package"]["version"] == "1.1.0" and available["update_available"]
    manager.install("retrocrush-episodes")
    assert manager.installed()["retrocrush-episodes"]["body"]["package"]["version"] == "1.1.0"
