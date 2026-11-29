"""Shared-domain identity and strict host boundaries across detection paths."""
import subprocess
import sys

import pytest

from src.browser.detectors import DetectorRegistry, PageContext
from src.browser.sites import ANIPM_HOSTS, correction_aliases, correction_key
from src.core.streaming import anime_url


@pytest.mark.parametrize("host", ANIPM_HOSTS)
def test_family_routes_and_live_metadata(host):
    registry = DetectorRegistry()
    url = f"https://{host}/ani/naruto-20-abcdef?ep=998"
    found = registry.detect(PageContext(url, f"Watch Naruto — {host}", episode=5))
    assert (found.website, found.cleaned_title, found.anilist_id, found.episode) == ("ani.pm", "Naruto", 20, 5)
    assert found.url == url
    assert registry.detect(PageContext(f"https://{host}/anime/naruto-123", "Watch Naruto")) is None
    assert registry.detect(PageContext(f"https://{host}/search?ep=3", "Watch Naruto Episode 3")) is None
    assert correction_key(url) == "https://ani.pm/ani/naruto-20-abcdef"
    assert "http://www.ani.pm/ani/naruto-20-abcdef" in correction_aliases(url)


@pytest.mark.parametrize("host", [
    "ani.pm.evil.test", "evilani.pm", "ani.nz.evil.test", "evil@ani.nz",
    "ani.pm:5555", "unverified.ani.pm", "anipm.pk.evil.test",
])
def test_untrusted_hosts_do_not_enter_family(host):
    assert DetectorRegistry().detect(PageContext(
        f"https://{host}/anime/naruto-123/episode-2", "Watch Naruto Episode 2")) is None


def test_manual_destination_change_preserves_episode():
    old = {"url": "https://ani.pm/ani/naruto-20-abcdef?ep=e1.opaque", "title": "Naruto"}
    assert anime_url(old, "ani.nz") == "https://ani.nz/ani/naruto-20-abcdef?ep=e1.opaque"
    assert anime_url(old, "Crunchyroll").startswith("https://www.crunchyroll.com/search?")


def test_generated_registry_is_current():
    subprocess.run([sys.executable, "scripts/sync_sites.py", "--check"], check=True)
