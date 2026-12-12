"""Compiled-in adapter allowlist for preinstalled official Extensions.

Descriptors are data. Only this module chooses Python implementations; packages
cannot supply import paths, executable code or additional host regexes.
"""
from functools import lru_cache

from . import detectors as legacy


BESPOKE = (
    ("official-crunchyroll", legacy.CrunchyrollDetector, "Structured episode/series metadata, then page title."),
    ("official-hidive", legacy.HidiveDetector, "Stream URL title/season/episode, then page title."),
    ("official-netflix", legacy.NetflixDetector, "Public page title and explicit episode labels; no DRM bypass."),
    ("official-hulu", legacy.HuluDetector, "Public page title and explicit episode labels; no DRM bypass."),
    ("official-gogoanime", legacy.GoGoAnimeDetector, "GoGoAnime, gogo-stream and gogoplay mirrors; URL/title and legacy generic fallback."),
    ("official-aniwave", legacy.AniWave9AnimeDetector, "AniWave and 9anime aliases; episode query, page title and watch slug."),
    ("official-hianime", legacy.HiAnimeDetector, "HiAnime, AniWatch and Zoro aliases; episode query, page title and watch slug."),
    ("official-animepahe", legacy.AnimePaheDetector, "AnimePahe ru/com/net/org families; /an/ and /a/ routes."),
    ("official-miruro", legacy.MiruroDetector, "Embedded AniList IDs, watch/info routes, episode query and page title."),
    ("official-anipm", legacy.AniPmDetector, "ani.pm/anipm.pk/ani.nz/ani.vg aliases; live DOM episode, title, route and identity rules."),
    ("official-bilibili", legacy.BilibiliDetector, "Bilibili tv/com families; public page-title episode metadata."),
)
GENERIC_IDS = ("official-prime-video", "official-disney-plus", "official-wcofun",
               "official-watchcartoononline", "official-kissanime", "official-animetwist",
               "official-animedao", "official-animekisa", "official-gogoanime", "official-kickassanime")
CUSTOM_ID = "official-custom-sites"


class KnownSiteAdapter(legacy.BaseDetector):
    def __init__(self, index):
        pattern, self.name = legacy.KNOWN_SITES[index]
        self.hosts = [pattern]

    def detect(self, context):
        return legacy._generic_detect(context, self.name)


@lru_cache(maxsize=1)
def packages():
    result = {}

    def add(identity, name, hosts, description):
        result[identity] = {
            "schema": 1, "id": identity, "name": name, "version": "1.0.0",
            "description": description+" Trusted built-in adapter; implementation updates require a desktop update.",
            "author": "AniPresence", "license": "Bundled application adapter",
            "homepage": "https://github.com/Stxrqzy/anipresence",
            "min_app": "3.6.2", "max_app": "4.99.99", "min_extension": "1.9.0",
            "kind": "trusted-adapter", "hosts": hosts, "rules": {"adapter": identity}}

    for identity, implementation, description in BESPOKE:
        add(identity, implementation.name, [pattern.pattern for pattern in implementation.hosts], description)
    for index, identity in enumerate(GENERIC_IDS):
        pattern, name = legacy.KNOWN_SITES[index]
        if identity not in result:
            add(identity, name, [pattern.pattern], "Legacy page-title and final-path-slug extraction.")
    add(CUSTOM_ID, "Your custom anime sites", ["User-configured domains"],
        "Uses your existing custom site names and escaped domain matchers. Manual match corrections remain in Settings.")
    return result


def steps(custom=None):
    """Retain every original priority, including GoGoAnime's later fallback."""
    result = [(index*100, identity, implementation())
              for index, (identity, implementation, _) in enumerate(BESPOKE)]
    result.extend((1100+index, identity, KnownSiteAdapter(index)) for index, identity in enumerate(GENERIC_IDS))
    result.append((1200, CUSTOM_ID, custom if custom is not None else legacy.CustomSiteDetector()))
    return result
