"""On-demand AnimeThemes metadata, joined only through explicit AniList mappings."""
import copy
import json
import threading
import time
from collections import OrderedDict
from urllib.parse import urlsplit

import requests
from .. import __version__
from ..core.media import MediaKey

ENDPOINT = "https://rs.animethemes.moe/graphql"
_lock = threading.Lock()
_cache = OrderedDict()
_next_request = 0

MAPPING = """query($id:[Int!]){filterAnimeByExternalSite(site:ANILIST,id:$id){
    slug siteUrl title{romaji} resourcesV2{site externalId}}}"""
THEMES = """query($slug:String!){anime(slug:$slug){slug siteUrl title{romaji}
    resourcesV2{site externalId}
    themes{type sequence slug staff{role artist{name{main} siteUrl}} entries{episodes version spoiler nsfw}
        song{title{romaji native} staff{role artist{name{main} siteUrl}}
             resourcesV2{site link}}}}}"""


def _query(query, variables):
    global _next_request
    key = (query, json.dumps(variables, sort_keys=True))
    # A single in-flight provider query and bounded cache are shared by all dialogs.
    with _lock:
        cached = _cache.get(key)
        if cached and time.monotonic()-cached[0] < 86400:
            _cache.move_to_end(key)
            return copy.deepcopy(cached[1])
        if time.monotonic() < _next_request:
            raise ValueError("AnimeThemes is cooling down. Please retry shortly.")
        _next_request = time.monotonic()+1
        with requests.post(ENDPOINT, json={"query": query, "variables": variables},
                           headers={"User-Agent": f"AniPresence/{__version__} (https://github.com/Stxrqzy/anipresence)"},
                           timeout=(5, 15), stream=True) as response:
            if response.status_code == 429:
                try:
                    delay = max(1, min(3600, float(response.headers.get("Retry-After", 60))))
                except (TypeError, ValueError):
                    delay = 60
                _next_request = time.monotonic()+delay
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_content(8192):
                content.extend(chunk)
                if len(content) > 1_000_000:
                    raise ValueError("AnimeThemes metadata response is too large")
        result = json.loads(content)
        if result.get("errors"):
            raise ValueError("AnimeThemes could not return this metadata. Please retry later.")
        data = result.get("data")
        if not isinstance(data, dict):
            raise ValueError("AnimeThemes returned incomplete metadata")
        _cache[key] = (time.monotonic(), data)
        while len(_cache) > 128:
            _cache.popitem(last=False)
        return copy.deepcopy(data)


def _matched(row, identity):
    return any(resource.get("site") == "ANILIST" and resource.get("externalId") == identity
               for resource in row.get("resourcesV2") or [])


def safe_link(url, provider_only=False):
    try:
        parts = urlsplit(url)
        return (parts.scheme == "https" and bool(parts.hostname) and not parts.username and not parts.password
                and (not provider_only or parts.hostname == "animethemes.moe"))
    except (TypeError, ValueError):
        return False


def editions(identity):
    MediaKey("ANIME", identity)
    rows = _query(MAPPING, {"id": [identity]}).get("filterAnimeByExternalSite") or []
    return {"editions": [{"slug": row["slug"], "title": (row.get("title") or {}).get("romaji") or row["slug"]}
                         for row in rows[:30] if _matched(row, identity)]}


def themes(identity, slug):
    MediaKey("ANIME", identity)
    row = _query(THEMES, {"slug": slug}).get("anime") or {}
    if not _matched(row, identity) or row.get("slug") != slug:
        raise ValueError("AnimeThemes mapping no longer matches this AniList title")
    source = row.get("siteUrl") or ""
    if not safe_link(source, provider_only=True):
        raise ValueError("Invalid AnimeThemes source link")
    rows = []
    for theme in (row.get("themes") or [])[:300]:
        song = theme.get("song") or {}
        entries = theme.get("entries") or []
        rows.append({"type": theme.get("type") or "Theme", "sequence": theme.get("sequence"),
                     "title": (song.get("title") or {}).get("romaji") or (song.get("title") or {}).get("native") or "Song title unavailable",
                     "credits": [{"name": (credit.get("artist") or {}).get("name", {}).get("main") or "Unknown",
                                  "role": credit.get("role") or "Credit"} for credit in
                                 [*(theme.get("staff") or []), *(song.get("staff") or [])][:50]],
                     "episodes": list(dict.fromkeys(e["episodes"] for e in entries if e.get("episodes"))),
                     "spoiler": any(e.get("spoiler") for e in entries),
                     "adult": any(e.get("nsfw") for e in entries),
                     "links": [{"site": r.get("site") or "Music source", "url": r["link"]}
                               for r in (song.get("resourcesV2") or [])[:20] if safe_link(r.get("link"))],
                     "source": source})
    return {"themes": rows, "source": source}
