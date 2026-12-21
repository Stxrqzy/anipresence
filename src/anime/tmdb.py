"""TMDB artwork and episode metadata, with conservative anime matching."""
import re
import time
import requests
from email.utils import parsedate_to_datetime
from rapidfuzz.fuzz import ratio
from ..core.media_identity import normalized_title
from .tmdb_seasons import episode_position, ordered_episodes, release_info, resolve_release, title_hints


class TMDBClient:
    def __init__(self, credential, timeout=10):
        self.session = requests.Session()
        self.credential = credential.strip()
        self.timeout = timeout
        self.response_cache = {}
        self.cache_ttl = 86400
        self.stale = False

    def get(self, path, **params):
        cache_key = path + repr(sorted(params.items()))
        cached = self.response_cache.get(cache_key)
        if cached and cached.get("retry_at", 0) > time.time():
            if cached.get("value") is not None:
                self.stale = True
                return cached["value"]
            raise requests.RequestException("TMDB metadata is temporarily unavailable.")
        if cached and cached.get("value") is not None and time.time()-cached.get("at", 0) < self.cache_ttl:
            return cached["value"]
        if self.response_cache.get("!rate-limit", {}).get("retry_at", 0) > time.time():
            if cached and cached.get("value") is not None:
                self.stale = True
                return cached["value"]
            raise requests.RequestException("TMDB metadata is temporarily unavailable.")
        headers = {}
        if re.fullmatch(r"[a-fA-F0-9]{32}", self.credential):
            params["api_key"] = self.credential
        else:
            headers["Authorization"] = "Bearer " + self.credential
        retry_after = 60
        for attempt in range(3):
            response = None
            try:
                response = self.session.get("https://api.themoviedb.org/3" + path,
                                            params={"language": "en-US", **params}, headers=headers,
                                            timeout=self.timeout)
                if response.status_code == 429 or response.status_code >= 500:
                    delay = response.headers.get("Retry-After", 2**attempt)
                    try:
                        retry_after = float(delay)
                    except (ValueError, TypeError):
                        try:
                            retry_after = parsedate_to_datetime(delay).timestamp()-time.time()
                        except (ValueError, TypeError, OverflowError):
                            retry_after = 2**attempt
                    retry_after = max(1, min(3600, retry_after))
                    if attempt < 2 and retry_after <= 8:
                        time.sleep(max(2**attempt, retry_after))
                        continue
                    if response.status_code == 429:
                        self.response_cache["!rate-limit"] = {"retry_at": time.time()+retry_after}
                response.raise_for_status()
                value = response.json()
                self.response_cache[cache_key] = {"at": time.time(), "value": value}
                return value
            except (requests.RequestException, ValueError):
                if attempt < 2 and response is None:
                    time.sleep(2**attempt)
                    continue
                break
        self.response_cache[cache_key] = dict(cached or {}, retry_at=time.time()+retry_after)
        if cached and cached.get("value") is not None:
            self.stale = True
            return cached["value"]
        # requests exceptions may contain the API key; never propagate their text.
        raise requests.RequestException("TMDB metadata is temporarily unavailable.") from None

    @staticmethod
    def image(path, size="original"):
        return f"https://image.tmdb.org/t/p/{size}{path}" if path and path.startswith("/") else ""

    def match(self, entry):
        titles = list(dict.fromkeys(filter(None, [entry.get("title_english"), entry.get("title"), *(entry.get("aliases") or [])])))
        season, part, queries = title_hints(titles)
        release = release_info(entry)
        episodic = release.format in ("TV", "TV_SHORT") or release.total > 1 or season or part
        if release.format == "MOVIE":
            kinds, queries = ("movie",), titles
        else:
            kinds = ("tv",) if episodic else ("tv", "movie")
        year_match = re.search(r"\((19\d{2}|20\d{2})\)", entry.get("title") or "")
        year = str(release.year or (year_match[1] if year_match else ""))
        def normalized(name):
            return re.sub(r"[^\w]+", " ", normalized_title(name).replace("×", "x")).strip()
        def similarity(names, kind):
            variants = titles + queries if kind == "tv" else titles
            return max((ratio(normalized(q), normalized(n)) for q in variants for n in names if n), default=0)
        candidates = {}
        for query in queries[:3]:
            for kind in kinds:
                for item in self.get(f"/search/{kind}", query=query, include_adult="false").get("results") or []:
                    if 16 not in (item.get("genre_ids") or []):
                        continue
                    names = [item.get("name"), item.get("original_name"), item.get("title"), item.get("original_title")]
                    score = similarity(names, kind)
                    candidate_year = str(item.get("first_air_date") or item.get("release_date") or "")[:4]
                    if year and candidate_year == year:
                        score += 8
                    if kind == "tv" and (episodic or entry.get("episode")):
                        score += 4
                    candidates[(kind, item["id"])] = (score, item)
        # Romaji names often only appear under TMDB alternative titles.
        for (kind, identity), (score, item) in sorted(candidates.items(), key=lambda pair: pair[1][0], reverse=True)[:3]:
            if score >= 88:
                continue
            try:
                alternate = self.get(f"/{kind}/{identity}/alternative_titles")
                names = [e.get("title") for e in alternate.get("results", alternate.get("titles", []))]
                alternate_score = similarity(names, kind)
                if year and str(item.get("first_air_date") or item.get("release_date") or "")[:4] == year:
                    alternate_score += 8
                if kind == "tv" and (episodic or entry.get("episode")):
                    alternate_score += 4
                score = max(score, alternate_score)
                candidates[(kind, identity)] = (score, item)
            except requests.RequestException:
                pass
        ranked = sorted(candidates.items(), key=lambda pair: pair[1][0], reverse=True)
        if not ranked or ranked[0][1][0] < 88:
            return {}
        if len(ranked) > 1 and ranked[0][1][0] - ranked[1][1][0] < 3:
            return {}  # remakes / ambiguous matches retain AniList art
        (kind, identity), (_, item) = ranked[0]
        result = {"tmdb_id": identity, "tmdb_kind": kind,
                  "title_english": entry.get("title_english") or item.get("name") or item.get("title") or "",
                  "poster": self.image(item.get("poster_path")),
                  "backdrop": self.image(item.get("backdrop_path"))}
        if kind == "tv":
            details = self.get(f"/tv/{identity}")
            result["seasons"] = sorted((s for s in details.get("seasons") or [] if s.get("season_number", 0) > 0),
                                       key=lambda s: s["season_number"])
            return resolve_release(self, result, entry, season, part, item)
        return result

    def logo(self, show):
        if not show.get("tmdb_id") or show.get("continuation"):
            return ""
        images = self.get(f"/{show['tmdb_kind']}/{show['tmdb_id']}/images",
                          include_image_language="en,null,ja").get("logos") or []
        images = [image for image in images if image.get("file_path", "").endswith(".png")]
        if not images:
            return ""
        best = max(images, key=lambda image: (
            {"en": 3, None: 2, "ja": 1}.get(image.get("iso_639_1"), 0),
            image.get("vote_average") or 0, image.get("width") or 0))
        return self.image(best["file_path"])

    def episode(self, show, episode):
        if show.get("tmdb_kind") != "tv" or not episode:
            return {}
        try:
            number = int(episode)
        except (ValueError, TypeError, OverflowError):
            return {}
        if number <= 0 or isinstance(episode, float) and not episode.is_integer():
            return {}
        absolute = number
        position = episode_position(show, number)
        if not position:
            return {}
        season, number = position
        # Fetch a season once: feed ranges can contain hundreds of episodes.
        season_data = self.get(f"/tv/{show['tmdb_id']}/season/{season}")
        episodes = ordered_episodes(season_data)
        data = None
        if episodes and not show.get("season") and (episodes[0].get("episode_number") or 1) > 1:
            data = next((e for e in episodes if e.get("episode_number") == absolute), None)
        if data is None and 0 < number <= len(episodes):
            data = episodes[number-1]
        if data is None:
            data = self.get(f"/tv/{show['tmdb_id']}/season/{season}/episode/{number}")
        number = data.get("episode_number") or number
        still = data.get("still_path")
        if not still:
            try:
                images = self.get(f"/tv/{show['tmdb_id']}/season/{season}/episode/{number}/images",
                                  include_image_language="en,null").get("stills") or []
                if images:
                    still = max(images, key=lambda image: image.get("width") or 0).get("file_path")
            except requests.RequestException:
                pass
        return {"episode_title": data.get("name") or "", "episode_art": self.image(still),
                **({"episode_description": data["overview"]} if data.get("overview") else {}),
                **({"episode_air_date": data["air_date"]} if data.get("air_date") else {})}
