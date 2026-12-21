"""Non-blocking, disk-cached TMDB enrichment; original AniList data is retained."""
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
from .media_identity import media_id, normalized_title


_IMAGES = ("title_logo", "episode_art", "poster", "backdrop")


class ArtworkService:
    def __init__(self, directory, ready):
        self.directory = Path(directory)
        self.ready = ready
        self.credential = ""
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
                    self.cache = {k: v for k, v in entries.items()
                                  if isinstance(v, dict) and k.startswith(("anime:", "title:"))}
                if isinstance(responses, dict):
                    self.api_cache = {k: v for k, v in responses.items()
                                      if isinstance(v, dict) and "/episode_group" not in k.partition("[")[0]}
        except (OSError, ValueError):
            pass
        self.worker = None
        self._saved_at = 0

    def configure(self, credential, cover_source=None):
        with self.lock:
            if cover_source in ("tmdb", "anilist"):
                self.cover_source = cover_source
            if credential.strip() != self.credential:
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
        if self.cover_source == "anilist" and entry.get("anilist_cover"):
            result["cover"] = entry["anilist_cover"]
            if "cover_url" in result:
                result["cover_url"] = result["cover_extra_url"] = entry["anilist_cover"]
        if entry.get("title_english"):
            result["title"] = entry["title_english"]
        if not self.credential or not entry.get("title") or self.closed:
            return result
        show_key = self.key(entry)
        ep = entry.get("episode") if episode else None
        key = f"{show_key}:episode:{ep}" if ep else show_key
        with self.lock:
            show = self._cached(show_key)
            detail = self._cached(key) if ep else show
            needs_work = detail is None or show is None
            if self.cover_source == "anilist":
                images = tuple(field for field in images if field != "poster")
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
                        result["anilist_cover"] = entry.get("anilist_cover") or entry.get("cover") or entry.get("cover_url") or ""
                        result["cover"] = url
                        if "cover_url" in result:
                            result["cover_url"] = result["cover_extra_url"] = url
                    else:
                        result[field] = url
                if not result.get("episode_title") and data.get("episode_title"):
                    result["episode_title"] = data["episode_title"]
                for field in ("episode_description", "episode_air_date"):
                    if data.get(field):
                        result[field] = data[field]
                if data.get("title_english") and not entry.get("title_english"):
                    result["title"] = data["title_english"]
            if request and needs_work and priority < self.pending.get(key, 9999):
                try:
                    self.jobs.put_nowait((priority, next(self.sequence), self.generation, self.credential,
                                          key, dict(entry), ep, images))
                    self.pending[key] = priority
                    if self.worker is None:
                        self.worker = threading.Thread(target=self._run, daemon=True, name="tmdb-artwork")
                        self.worker.start()
                except queue.Full:
                    pass
        return result

    def _download(self, client, data, images, generation, *, validate_existing):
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
                if not url.startswith("https://image.tmdb.org/t/p/"):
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
            priority, _, generation, credential, key, entry, ep, images = job
            if generation != self.generation or self.pending.get(key) != priority:
                continue
            client = TMDBClient(credential)
            client.response_cache = self.api_cache
            show_key = self.key(entry)
            with self.lock:
                show = self._cached(show_key)
                detail = self._cached(key) if ep else None
            try:
                refresh_show = show is None
                if refresh_show:
                    show = client.match(entry)
                    if show:
                        try:
                            show["title_logo"] = client.logo(show)
                        except Exception:
                            pass  # A missing logo must not discard a confident match.
                    self._store(show_key, show, generation)
                self._download(client, show, images, generation, validate_existing=refresh_show)
                if ep and generation == self.generation and not self.closed:
                    refresh_episode = detail is None
                    if refresh_episode:
                        detail = client.episode(show, ep) if show else {}
                        self._store(key, detail, generation)
                    self._download(client, detail, images, generation, validate_existing=refresh_episode)
            except Exception:
                # Never log requests exceptions: their URL can contain an API key.
                if show is None:
                    self._store(show_key, {}, generation)
                if ep and detail is None:
                    self._store(key, {}, generation)
            finally:
                client.session.close()
                with self.lock:
                    if generation == self.generation:
                        self.pending.pop(key, None)
                if not self.closed and generation == self.generation:
                    self.ready()

    def _store(self, key, value, generation):
        with self.lock:
            if generation != self.generation or self.closed:
                return
            self.cache[key] = {"at": time.time(), "value": value}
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
