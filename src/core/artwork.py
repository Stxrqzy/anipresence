"""Non-blocking TMDB artwork and MyAnimeList covers with AniList fallbacks."""
import hashlib
import json
import queue
import threading
import time
import itertools
from pathlib import Path
from urllib.parse import urlsplit
from PySide6.QtCore import QIODevice, QSaveFile
from PySide6.QtGui import QImage
from ..anime.tmdb import TMDBClient
from ..anime.tmdb_seasons import ReleaseInfo, release_info
from ..anime import mal
from .media_identity import media_id, normalized_title


_IMAGES = ("title_logo", "episode_art", "poster", "backdrop")
# TMDB groups the 2004 show and Thousand-Year Blood War under TV 30984.
# Use the original season's poster and AniList's wide banner, including on
# history rows which carry only the anime ID and cover.
_BLEACH_LOGO = TMDBClient.image("/21zm3sP3j6rmpbZR3j0quusRe6h.png")
_BLEACH_POSTER = TMDBClient.image("/5iVUUnE2tgBPypACYNobCKHagfV.jpg")
_BLEACH_BANNER = "https://s4.anilist.co/file/anilistcdn/media/anime/banner/269-08ar2HJOUAuL.jpg"
_BLEACH_COVER = "https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx269-d2GmRkJbMopq.png"


def _series_art(key, show):
    if key == "anime:269" and show.get("tmdb_id") == 30984 and show.get("tmdb_kind") == "tv":
        return dict(show, title_logo=_BLEACH_LOGO, poster=_BLEACH_POSTER, backdrop="")
    return show


def _better_release(entry, cached):
    """Details can arrive after an older history or poster-only match."""
    previous = cached.get("release")
    current = release_info(entry)
    if not isinstance(previous, (list, tuple)) or len(previous) != len(current):
        return (cached.get("value") or {}).get("tmdb_kind") == "movie" and (
            current.total > 1 or current.format in ("TV", "TV_SHORT"))
    return any(value and not old for value, old in zip(current, previous))


class ArtworkService:
    def __init__(self, directory, ready, mal_context=lambda: True):
        self.directory = Path(directory)
        self.ready = ready
        self.credential = ""
        self.mal_client_id = ""
        self.mal_context = mal_context
        self.cover_source = "tmdb"
        self.generation = 0
        self.cache = {}
        self.api_cache = {}
        self.pending = {}
        self.image_retry_at = {}
        self.sequence = itertools.count()
        self.lock = threading.RLock()
        self.jobs = queue.PriorityQueue(maxsize=2500)
        self.closed = False
        try:
            saved = json.loads((self.directory / "tmdb.json").read_text(encoding="utf-8"))
            if isinstance(saved, dict) and saved.get("version") == 3:
                # Carry forward show/episode caches without retaining obsolete group data.
                entries, responses = saved.get("entries"), saved.get("responses")
                if isinstance(entries, dict):
                    # Recompute legacy TV matches and their dependent episodes
                    # together. Raw TMDB responses and downloaded files are reusable.
                    obsolete = {k for k, row in entries.items() if isinstance(row, dict)
                                and isinstance(row.get("value"), dict) and "seasons" in row["value"]
                                and "release" not in row and k != "anime:269"}
                    self.cache = {k: v for k, v in entries.items()
                                  if isinstance(v, dict) and k.startswith(("anime:", "title:", "mal:"))
                                  and k.partition(":episode:")[0] not in obsolete}
                    original = self.cache.get("anime:269")
                    if original and isinstance(original.get("value"), dict):
                        original["value"] = _series_art("anime:269", original["value"])
                if isinstance(responses, dict):
                    self.api_cache = {k: v for k, v in responses.items()
                                      if isinstance(v, dict) and "/episode_group" not in k.partition("[")[0]}
        except (OSError, ValueError):
            pass
        self.worker = None
        self._saved_at = 0

    def configure(self, credential, cover_source=None, mal_client_id=None):
        with self.lock:
            if cover_source in ("tmdb", "anilist", "mal"):
                self.cover_source = cover_source
            if mal_client_id is None:
                mal_client_id = self.mal_client_id
            if credential.strip() != self.credential or mal_client_id != self.mal_client_id:
                self.mal_client_id = mal_client_id
                self.credential = credential.strip()
                self.generation += 1
                self.pending.clear()
                self.image_retry_at.clear()
                # Retry previous failures when credentials change.
                self.cache = {k: v for k, v in self.cache.items() if v.get("value")}
                self.api_cache = {k: {field: value for field, value in v.items() if field != "retry_at"}
                                  for k, v in self.api_cache.items() if v.get("value") is not None}

    @staticmethod
    def key(entry):
        identity = media_id(entry)
        return f"anime:{identity}" if identity else "title:" + normalized_title(entry.get("title"))

    def image_path(self, url):
        ext = Path(urlsplit(url).path).suffix.lower() or ".jpg"
        return self.directory / "covers" / (hashlib.sha1(url.encode("utf-8", "ignore")).hexdigest()[:20] + ext)

    def _cached(self, key):
        item = self.cache.get(key)
        if item and time.time()-item.get("at", 0) < (7*86400 if item.get("value") else 300):
            return item.get("value", {})
        return None

    def _available(self, url):
        try:
            return self.image_path(url).stat().st_size > 0
        except OSError:
            return False

    def enrich(self, entry, episode=False, priority=20, request=True, *, images=_IMAGES):
        result = dict(entry)
        if entry.get("anilist_cover"):
            result["cover"] = entry["anilist_cover"]
            if "cover_url" in result:
                result["cover_url"] = result["cover_extra_url"] = entry["anilist_cover"]
        if entry.get("title_english"):
            result["title"] = entry["title_english"]
        if not entry.get("title") or self.closed:
            return result
        show_key = self.key(entry)
        if self.credential and show_key != "anime:269":
            # A previously enriched row may still hold the franchise artwork.
            if (result.get("episode_art") or "").startswith("https://image.tmdb.org/"):
                for field in ("episode_title", "episode_air_date", "episode_description"):
                    result.pop(field, None)
            for field in ("backdrop", "title_logo", "episode_art"):
                if (result.get(field) or "").startswith("https://image.tmdb.org/"):
                    result.pop(field)
            for field in ("cover", "cover_url", "cover_extra_url"):
                if (result.get(field) or "").startswith("https://image.tmdb.org/"):
                    result[field] = ""
        if show_key == "anime:269":
            # Discard show-wide artwork carried over from an enriched row
            # before returning any fallback, even while metadata is loading.
            if "backdrop" in images:
                result.pop("backdrop", None)
                result["banner_url"] = _BLEACH_BANNER
            if (result.get("title_logo") or "").startswith("https://image.tmdb.org/"):
                result.pop("title_logo", None)
            for field in ("cover", "cover_url", "cover_extra_url", "anilist_cover"):
                url = result.get(field) or ""
                if url.startswith("https://image.tmdb.org/") and url != _BLEACH_POSTER:
                    result[field] = _BLEACH_COVER
        if self.cover_source == "mal" and "poster" in images and media_id(entry):
            self._mal_cover(show_key, entry, result, request, priority)
        if not self.credential:
            return result
        ep = entry.get("episode") if episode else None
        key = f"{show_key}:episode:{ep}" if ep else show_key
        with self.lock:
            show = self._cached(show_key)
            if show is not None and _better_release(entry, self.cache[show_key]):
                show = None
            detail = self._cached(key) if ep and show is not None else show
            if show and show.get("release_art") and not result.get("banner_url") and show.get("banner_url"):
                result["banner_url"] = show["banner_url"]
            needs_work = detail is None or show is None
            if self.cover_source != "tmdb":
                images = tuple(field for field in images if field != "poster")
                if not images and not ep:
                    return result
            # The cover budget can evict files before the metadata expires.
            # Keep fallbacks visible until the worker publishes a complete image.
            for data in ((show, detail) if ep else (show,)):
                if not data:
                    continue
                for field in images:
                    url = data.get(field)
                    if not url:
                        continue
                    if not self._available(url):
                        if self.image_retry_at.get(url, 0) <= time.time():
                            needs_work = True
                    elif field == "poster":
                        self._set_cover(result, url)
                    else:
                        result[field] = url
                if not result.get("episode_title") and data.get("episode_title"):
                    result["episode_title"] = data["episode_title"]
                for field in ("episode_description", "episode_air_date"):
                    if data.get(field):
                        result[field] = data[field]
                if data.get("title_english") and not entry.get("title_english"):
                    result["title"] = data["title_english"]
            if request and needs_work:
                self._enqueue(key, entry, ep, images, priority)
        return result

    @staticmethod
    def _set_cover(result, url):
        result["anilist_cover"] = result.get("anilist_cover") or result.get("cover") or result.get("cover_url") or ""
        result["cover"] = url
        if "cover_url" in result:
            result["cover_url"] = result["cover_extra_url"] = url

    def _enqueue(self, key, entry, ep, images, priority, context=None):
        if priority >= self.pending.get(key, 9999):
            return
        try:
            self.jobs.put_nowait((priority, next(self.sequence), self.generation, self.credential,
                                  key, dict(entry), ep, images, context))
        except queue.Full:
            return
        self.pending[key] = priority
        if self.worker is None:
            self.worker = threading.Thread(target=self._run, daemon=True, name="anime-artwork")
            self.worker.start()

    def _mal_cover(self, show_key, entry, result, request, priority):
        context = self.mal_context()
        if context is None or not mal.valid_client(self.mal_client_id):
            return
        key = "mal:" + show_key
        with self.lock:
            data = self._cached(key)
            url = (data or {}).get("poster")
            if url and mal.valid_picture(url) and self._available(url):
                self._set_cover(result, url)
            elif request and (data is None or url and self.image_retry_at.get(url, 0) <= time.time()):
                self._enqueue(key, entry, None, ("poster",), priority, context)

    def _load_mal(self, client, key, entry, generation, context):
        if self.cover_source != "mal" or self.mal_context() != context:
            return
        data = self._cached(key)
        if data is None:
            try:
                identity = mal.resolve_id(media_id(entry), entry.get("mal_id"))
                if generation != self.generation or self.mal_context() != context or self.cover_source != "mal":
                    return
                url = mal.poster(self.mal_client_id, identity)
                data = {"poster": url, "mal_id": identity} if url else {}
            except Exception:
                data = {}
            if self.mal_context() != context or self.cover_source != "mal":
                return
            self._store(key, data, generation)
        self._download(client, data, ("poster",), generation, validate_existing=False, context=context)

    def _download(self, client, data, images, generation, *, validate_existing, context=None):
        for field in images:
            if self.closed or generation != self.generation:
                return
            url = data.get(field)
            if not url or self.image_retry_at.get(url, 0) > time.time():
                continue
            path = self.image_path(url)
            # Recheck old files on metadata refresh, not once per episode.
            if self._available(url) and (not validate_existing or not QImage(str(path)).isNull()):
                continue
            try:
                if context is not None:
                    if self.mal_context() != context or self.cover_source != "mal":
                        return
                    if not mal.valid_picture(url):
                        raise ValueError("Invalid MAL cover URL")
                elif not url.startswith("https://image.tmdb.org/t/p/"):
                    raise ValueError("Invalid TMDB image URL")
                response = client.session.get(url, timeout=10, allow_redirects=False)
                response.raise_for_status()
                if QImage.fromData(response.content).isNull():
                    raise ValueError("Invalid image")
                path.parent.mkdir(parents=True, exist_ok=True)
                stream = QSaveFile(str(path))
                if not stream.open(QIODevice.WriteOnly) or stream.write(response.content) != len(response.content):
                    raise OSError("Cannot write artwork")
                with self.lock:
                    if self.closed or generation != self.generation:
                        return
                    if not stream.commit():
                        raise OSError("Cannot save artwork")
                    self.image_retry_at.pop(url, None)
            except (OSError, ValueError):
                # A network failure does not invalidate the URL or episode metadata.
                with self.lock:
                    if generation == self.generation:
                        self.image_retry_at[url] = time.time() + 300

    def _run(self):
        while not self.closed:
            job = self.jobs.get()
            if len(job) == 3:
                return
            priority, _, generation, credential, key, entry, ep, images, context = job
            if generation != self.generation or self.pending.get(key) != priority:
                continue
            client = TMDBClient(credential)
            client.response_cache = self.api_cache
            show_key = self.key(entry)
            with self.lock:
                previous = self.cache.get(show_key, {})
                show = self._cached(show_key)
                if show is not None and _better_release(entry, previous):
                    show = None
                detail = self._cached(key) if ep else None
            try:
                if context is not None:
                    self._load_mal(client, key, entry, generation, context)
                    continue
                refresh_show = show is None
                if refresh_show:
                    if previous:
                        detail = None
                        hints = previous.get("release")
                        if isinstance(hints, (list, tuple)) and len(hints) == len(ReleaseInfo._fields):
                            entry = ReleaseInfo(*hints).supplement(entry)
                    show = client.match(entry)
                    if show:
                        if show.get("release_art"):
                            show["banner_url"] = entry.get("banner_url") or (previous.get("value") or {}).get("banner_url")
                        try:
                            show = _series_art(show_key, show)
                            if not show.get("title_logo"):
                                show["title_logo"] = client.logo(show)
                        except Exception:
                            pass  # A missing logo must not discard a confident match.
                    self._store(show_key, show, generation, release=release_info(entry))
                self._download(client, show, images, generation, validate_existing=refresh_show)
                if ep and generation == self.generation and not self.closed:
                    refresh_episode = detail is None
                    if refresh_episode:
                        detail = client.episode(show, ep) if show else {}
                        self._store(key, detail, generation)
                    self._download(client, detail, images, generation, validate_existing=refresh_episode)
            except Exception:
                # Never log requests exceptions: their URL can contain an API key.
                if context is not None:
                    self._store(key, {}, generation)
                    continue
                if show is None:
                    self._store(show_key, {}, generation, release=release_info(entry))
                if ep and detail is None:
                    self._store(key, {}, generation)
            finally:
                client.session.close()
                with self.lock:
                    if generation == self.generation:
                        self.pending.pop(key, None)
                if not self.closed and generation == self.generation:
                    self.ready()

    def _store(self, key, value, generation, *, release=None):
        with self.lock:
            if generation != self.generation or self.closed:
                return
            record = {"at": time.time(), "value": value}
            if release is not None:
                record["release"] = release
                if key in self.cache:
                    for episode_key in [k for k in self.cache if k.startswith(key + ":episode:")]:
                        del self.cache[episode_key]
            self.cache[key] = record
            if time.time()-self._saved_at < 2 and len(self.pending) > 1:
                return
            snapshot = {"version": 3, "entries": dict(self.cache), "responses": dict(self.api_cache)}
        # Serialization and disk I/O must not hold the lock used by visible rows.
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self.directory / "tmdb.json.tmp"
            path.write_text(json.dumps(snapshot), encoding="utf-8")
            with self.lock:
                if generation == self.generation and not self.closed:
                    path.replace(self.directory / "tmdb.json")
                    self._saved_at = time.time()
        except OSError:
            pass

    def close(self):
        self.closed = True
        try:
            self.jobs.put_nowait((-1, next(self.sequence), None))
        except queue.Full:
            pass
