"""Core controller: the glue between Chrome detection, AniList and Discord.

Runs inside a :class:`QThread` (see :class:`ControllerWorker`). Each poll tick:

  1. Ensure Chrome's debugging endpoint is reachable (auto-launch if configured).
  2. Discover page + iframe targets via CDP.
  3. Evaluate JS in each page (and its child iframes) to read the real video
     player state, visibility and focus.
  4. Pick the "best" tab (visible/focused/playing).
  5. Run the site detectors to extract {title, episode}.
  6. Resolve the title against AniList (with disk cache + fuzzy matching).
  7. Push the result to Discord Rich Presence and emit UI signals.

Throttling: the Discord presence is only re-sent when meaningful things change
or the remaining time drifts by >= 15s, so we don't hammer the RPC pipe.
"""
import json
import logging
import secrets
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from pypresence import ActivityType, StatusDisplayType

from ..config import APP_DIR
from ..credentials import CredentialError
from .. import __version__
from ..anime.anilist import AniListClient, AniListError, Media
from ..anime.cache import AniCache
from ..anime.matcher import best_match
from ..anime.titles import (
    format_episode_progress, next_airing_label, normalize_search, search_terms,
)
from ..browser.cdp import ChromeClient, ChromeError
from ..browser.detectors import DetectorRegistry, PageContext, VideoState
from ..browser.extension import BROWSERS, ExtensionBridge, ensure_token
from ..browser.sites import ANIPM_ALLOWED, BRIDGE_VERSION, REGISTRY, correction_key, correction_aliases, extension_directory
from ..core.recent import RecentHistory, recent_path_for, migrate_recent
from ..core.watchlog import WatchLog, format_hours, watchlog_path_for
from ..discord.rpc import DiscordClient
from ..discord.connection import PresenceConnection, selected, valid_id
from ..discord.vencord import VencordBridge
from ..ui.bridge import QtLogHandler

logger = logging.getLogger("anipresence.controller")


def history_locked(method):
    from functools import wraps
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._history_lock:
            return method(self, *args, **kwargs)
    return wrapped

# How long to skip re-querying AniList for a search key that returned no match
# (in seconds). Prevents poll-tick loops from hammering the rate limit when a
# page has a video but an empty/no-match title (e.g. a site home page).
MISS_TTL = 300.0

# JS evaluated in every page target: real video state + page metadata.
PAGE_INFO_JS = ("(() => { " + (extension_directory() / "netflix.js").read_text(encoding="utf-8") +
                "\n const ANIPM_HOSTS = " + json.dumps(sorted(ANIPM_ALLOWED)) +
                "; const WCO_HOSTS = " + json.dumps(REGISTRY["watchcartoononline"]["hosts"])) + r""";
  const netflix = netflixSnapshot();
  const v = netflix ? netflix.player : document.querySelector('video');
  // Keep this reader in sync with browser-extension/content.js.
  function readEpisode() {
    if (WCO_HOSTS.includes(location.hostname)) {
      const selection = document.querySelector('#youarewatching');
      const match = selection && selection.textContent.trim().match(/^Episode\s+([1-9]\d{0,3})$/i);
      return match ? Number(match[1]) : null;
    }
    if (!ANIPM_HOSTS.includes(location.hostname)) return null;
    const ordinal = document.querySelector('.ytw-title__n');
    const heading = document.querySelector('h1.ytw-title');
    const current = document.querySelector(
      '[data-episode-number].is-current, [data-episode-number][aria-current="true"], ' +
      '[data-episode-number]:has([aria-current="true"])'
    );
    // The heading remains mounted even when the playlist is filtered/virtualized.
    const text = ordinal ? ordinal.textContent.trim().replace(/\.$/, '') : '';
    const match = heading && heading.textContent.match(/^Episode\s+(\d{1,4})\b/i);
    const raw = text || (match && match[1]) ||
      (current && current.getAttribute('data-episode-number'));
    if (!/^\d{1,4}$/.test(raw || '')) return null;
    const episode = Number(raw);
    return episode > 0 ? episode : null;
  }
  function readAniPmEpisodeTitle() {
    if (!ANIPM_HOSTS.includes(location.hostname)) return '';
    const heading = document.querySelector('h1.ytw-title');
    const ordinal = document.querySelector('.ytw-title__n');
    // ani.pm includes an ordinal only for a named episode. Plain "Episode N"
    // headings and movie/series titles must not become episode names.
    if (!heading || !ordinal) return '';
    const text = heading.textContent.trim();
    const prefix = ordinal.textContent.trim();
    if (!prefix || !text.startsWith(prefix)) return '';
    return text.slice(prefix.length).replace(/\s+/g, ' ').trim().slice(0, 128);
  }
  return {
    title: document.title || '',
    episode: readEpisode(),
    episodeTitle: readAniPmEpisodeTitle(),
    netflix: netflix?.labels,
    visibility: document.visibilityState || '',
    focused: document.hasFocus ? document.hasFocus() : false,
    video: v ? {
      hasVideo: true,
      currentTime: Number(v.currentTime) || 0,
      duration: (Number.isFinite(v.duration) && v.duration > 0) ? v.duration : 0,
      paused: !!v.paused,
      ended: !!v.ended,
      readyState: v.readyState || 0,
      playbackRate: v.playbackRate || 1,
      seeking: !!v.seeking,
      src: (v.currentSrc || v.src || '').slice(0, 300)
    } : { hasVideo: false }
  };
})()"""

# Crunchyroll embeds a JSON blob with episode/series metadata in the page.
NEXT_DATA_JS = "typeof __NEXT_DATA__ !== 'undefined' ? JSON.stringify(__NEXT_DATA__).slice(0, 3000000) : null"


@dataclass
class Candidate:
    """A page target plus its evaluated state."""
    target: object
    info: dict
    video: VideoState


class _ExtTarget:
    """Minimal stand-in for a CDP target when a normal browser tab reports via
    the extension bridge (CDP needs id/url; that is all the pipeline touches)."""
    __slots__ = ("id", "url", "title")

    def __init__(self, target_id, url, title=""):
        self.id = target_id
        self.url = url
        self.title = title


@dataclass
class CurrentSession:
    """Everything known about the anime currently being watched."""
    detection: object
    media: object          # Media | None
    confidence: float
    session_start: float
    key: str               # stable identity for this title+episode+site


class Controller:
    def __init__(self, cfg, bridge):
        from .migrations.startup import prepare_database
        prepare_database(APP_DIR / "private.sqlite3")
        self.cfg = cfg                    # ConfigManager
        self.bridge = bridge
        self.stop_event = threading.Event()
        self._repair_requested = threading.Event()
        self._bridge_check_at = 0.0
        self._bridge_started = 0.0
        self._repair_at = 0.0
        self._pairing_error = ""

        port = cfg.data.chrome_debugging_port
        self.chrome = ChromeClient(
            port=port,
            auto_launch=cfg.data.chrome_auto_launch,
            chrome_path=cfg.data.chrome_path,
            browser=cfg.data.browser,
        )
        self.registry = DetectorRegistry()
        self.anilist = AniListClient(access_token=cfg.data.anilist_access_token)
        self.cache = AniCache(ttl_days=cfg.data.anilist_cache_ttl_days, path=APP_DIR / "anilist_cache.json")
        self.discord = DiscordClient()
        self.vencord = VencordBridge()
        self._history_lock = threading.RLock()
        self._account_generation = 0
        self.private_path = APP_DIR / "private.sqlite3"
        from .integrations import IntegrationRuntime
        self.integrations = IntegrationRuntime(self.private_path)
        from .extension_updates import ExtensionUpdateService
        self.extension_updates = ExtensionUpdateService(self.private_path)
        self.registry.integration_runtime = self.integrations
        self._accounts = list(cfg.data.anilist_accounts or [])
        self._active_account = (cfg.data.anilist_username or "").strip()
        from .privacy import Privacy
        self.privacy = Privacy(cfg, APP_DIR / "private.sqlite3", self._active_account)
        if cfg.data.custom_sites != []:
            from .migrations.custom_sites import migrate_sites
            migrate_sites(cfg, self.private_path)
        self.integrations.refresh(self._active_account)
        self._private_sync_keys = set()
        self._privacy_resume_guard = self.privacy.active() or self.privacy.profile().get("resume_guard", False)
        if self._active_account and self._active_account not in self._accounts:
            self._accounts.append(self._active_account)
            cfg.set(anilist_accounts=self._accounts)
        self.watchlog = self._make_watchlog()
        if not cfg.data.recent_account_version:
            try:
                migrate_recent(APP_DIR, self._accounts)
                cfg.set(recent_account_version=1)
            except (OSError, ValueError):
                logger.warning("Could not migrate legacy history; original file retained")
        self.recent = RecentHistory(path=recent_path_for(self._active_account, APP_DIR), account=self._active_account)
        from .artwork import ArtworkService
        from .mal_sync import MALSync
        self.mal = MALSync(self)
        self.artwork = ArtworkService(APP_DIR, self.bridge.artwork_ready.emit,
            lambda: None if self.privacy.active() or cfg.data.privacy_mode else (self._account_generation, self.privacy.epoch))
        self.artwork.configure(cfg.data.tmdb_credential, cfg.data.cover_source, cfg.data.mal_client_id)

        # Localhost bridge the browser extension reports into. The token is
        # generated once per install and persisted so the extension can be
        # pointed at the same value after re-installs.
        if not cfg.data.extension_token:
            cfg.set(extension_token=ensure_token(cfg.data.extension_token))
        self.extension = ExtensionBridge(
            port=cfg.data.extension_port, token=cfg.data.extension_token
        )
        self.extension.now_provider = self.now_playing
        from .player_commands import PlayerCommands
        self.player_commands = PlayerCommands()
        self.extension.desktop_actions_provider = self.desktop_actions
        from .overlay import OverlayProtocol
        self.overlay = OverlayProtocol()
        from ..anime.skip import SkipService
        self.skip_service = SkipService()
        self.extension.overlay_provider = self.overlay.states
        self.extension.command_provider = self.desktop_command
        self.extension.extension_plans_provider = self.extension_collection_plans
        from .extension_developer import ExtensionDeveloper
        self.extension_developer = ExtensionDeveloper(self)
        self.extension.developer_actions_provider = self.extension_developer.actions
        self.extension.developer_result_provider = self.extension_developer.accept

        self._anilist_miss = {}                  # search key -> last-failed timestamp
        self._anilist_miss_reason = {}
        self._match_prompted = {}                # url -> last time we offered candidates
        # internal state
        self._current = None                 # CurrentSession | None
        self._next_data_cache = {}           # target_id -> (url, json_str)
        self._last_sent = None               # acknowledgements per broadcast channel
        self._last_discord_state = (None, None)
        self._last_chrome_state = (None, None)
        self._last_recent_key = None
        self.presence_connection = PresenceConnection(self)
        self._launch_attempted = False
        self._chrome_was_up = False
        self._last_chrome_launch = 0.0
        self._log_handler_installed = False
        self._manual = None                        # manual-presence dict | None
        self._watch_accum = {}                     # key -> seconds since last flush
        self._watch_progress = {}                  # one consecutive player sample
        self._watch_meta = {}                      # key -> (title, episode, website, url, cover)
        self._anilist_sync_lock = threading.Lock()
        self._anilist_status_lock = threading.RLock()
        self._anilist_pull_inflight = False
        self._anilist_pull_token = None
        self._anilist_pull_again = False
        self._activity_inflight = set()
        self._activity_attempts = {}
        self._anilist_sync_error = ""
        self._anilist_sync_activity = "Ready"
        self._last_recent_emit = 0.0
        self._diagnostic = {"stage": "waiting"}
        self._diagnostic_channels = {}
        self._library_fetches = set()
        self._durable_sync_running = False
        self._library_sync_running = False

    # ------------------------------------------------------------------ run
    def run(self):
        """Main loop - runs on the worker QThread."""
        self._install_log_bridge()
        self.bridge.log.emit("AniPresence started. Checking the browser connection…")
        self._maintain_extension()
        # Keep the Stats tab and Library in sync with the user's AniList list on
        # every launch (idempotent: re-syncing replaces, never double-adds). With
        # a token set this pulls the authenticated account's own (possibly
        # private) list; otherwise it falls back to the public username.
        username = self._active_account or (self.cfg.data.anilist_username or "").strip()
        if username or (self.cfg.data.anilist_access_token or "").strip():
            self.bridge.log.emit("Syncing AniList list (two-way)…")
            self.sync_anilist(username)
        while not self.stop_event.is_set():
            try:
                self._tick()
            except ChromeError as exc:
                self._set_chrome_status(False, str(exc))
                self._no_video()
            except Exception:  # noqa: BLE001 - keep the loop alive at all costs
                logger.exception("unhandled error in poll tick")
            # Pairing recovery must remain responsive even at a 60s player poll.
            deadline = time.monotonic() + self.cfg.data.poll_interval_seconds
            while not self.stop_event.is_set():
                repair = self._repair_requested.is_set()
                self._maintain_extension()
                if self.presence_connection.maintain():
                    break
                remaining = deadline - time.monotonic()
                if repair or remaining <= 0:
                    break
                self.stop_event.wait(min(1, remaining))
        self._shutdown()

    def repair_bridge(self):
        """UI entry point. Only the controller thread binds or provisions."""
        self._repair_requested.set()

    def _maintain_extension(self):
        repair = self._repair_requested.is_set()
        now = time.monotonic()
        if not repair and (not self.cfg.data.extension_enabled or now < self._bridge_check_at):
            return
        self._bridge_check_at = now + 15
        try:
            if repair:
                self._repair_at = time.time()
                if not self.cfg.data.extension_enabled:
                    self.cfg.set(extension_enabled=True)
            if not self.extension.running or repair or self._pairing_error:
                self._start_extension()
            else:
                self._provision_extension_config(only_if_changed=True)
        except (OSError, CredentialError):
            self._pairing_error = "Could not save the connection settings. Check profile write access."
        finally:
            if repair:
                self._repair_requested.clear()

    def browser_connection(self):
        """A read-only snapshot for the header, Settings and diagnostic dialog."""
        from .diagnostics import browser_connection
        info = self.extension.diagnostics()
        snapshot = self._diagnostic
        if self.privacy.blocked("detection"):
            info.update(video=False, players=[])
            snapshot = {"stage": "paused"}
        return browser_connection(
            self.cfg.data, info, snapshot,
            started=self._bridge_started, repair_at=self._repair_at,
            repairing=self._repair_requested.is_set(), error=self._pairing_error,
        )

    def _start_extension(self):
        self._pairing_error = ""
        if not self._bridge_started:
            self._bridge_started = time.time()
        self.extension.start()
        if not self.extension.running:
            self.bridge.log.emit("Browser-extension bridge could not open a local port.")
            return
        bound = self.extension.bound_port
        if self.cfg.data.extension_port != bound:
            try:
                self.cfg.set(extension_port=bound)
            except (OSError, CredentialError):
                logger.warning("Could not save bridge port %s. Using it for this session.", bound)
                self._pairing_error = "The new port works for this session. Check profile write access to save it."
        self.bridge.log.emit(f"Browser-extension bridge listening on 127.0.0.1:{bound}.")
        self._provision_extension_config()

    def _provision_extension_config(self, *, only_if_changed=False):
        """Pre-fill the extension's settings.json with port + token so loading
        it unpacked needs zero manual setup. Writes to every location the
        extension folder may live in (repo checkout, dist, installed {app}) so
        no matter which copy is loaded it gets the current token."""
        import sys
        from pathlib import Path
        from anipresence_sdk.packages import atomic_write

        candidates = []
        if getattr(sys, "frozen", False):
            candidates.append(Path(sys.executable).parent / "extension")
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                candidates.append(Path(meipass) / "extension")
        else:
            candidates.append(Path(__file__).resolve().parents[2] / "browser-extension")

        payload = json.dumps(
            {"bridgePort": self.extension.bound_port, "bridgeToken": self.extension.token},
            indent=2,
        ).encode("utf-8")
        written = []
        for folder in candidates:
            try:
                path = folder / "settings.json"
                if only_if_changed and path.exists() and path.stat().st_size == len(payload) and path.read_bytes() == payload:
                    continue
                atomic_write(path, payload)
                written.append(str(folder))
            except OSError as exc:
                if folder == candidates[0]:
                    self._pairing_error = "Cannot update the installed Bridge folder. Check folder permissions and repair again."
                logger.warning("could not write extension settings into %s: %s", folder, exc)
        if written:
            self.bridge.log.emit(f"Pre-filled extension settings: {', '.join(written)}")

    def _shutdown(self):
        self.extension_developer.cancel()
        self.extension_updates.close()
        self.skip_service.close()
        if self._current is not None:
            self._flush_watch(self._current.key)
        self._clear_rpc()
        try:
            self.extension.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.discord.close()
        except Exception:  # noqa: BLE001
            pass

    def _install_log_bridge(self):
        if self._log_handler_installed:
            return
        logging.getLogger().addHandler(QtLogHandler(self.bridge))
        self._log_handler_installed = True

    # ------------------------------------------------------------------ tick
    def _tick(self):
        self.presence_connection.maintain()
        with self._history_lock:
            diagnostics = self.extension.diagnostics()
            reported_version = diagnostics["version"] or diagnostics["expected"]
            if reported_version != self.integrations.extension_version:
                self.integrations.extension_version = reported_version
                self.integrations.checked = 0
            self.integrations.refresh(self._active_account, playback_active=self._current is not None)
            self.extension_updates.tick(self._active_account, (self._account_generation, self.privacy.epoch),
                                        playback_active=self._current is not None, blocked=self.privacy.active(),
                                        app_version=self.integrations.app_version,
                                        bridge_version=self.integrations.extension_version)
        if self.privacy.expired(bool(self._current)):
            self.set_incognito(False)
        self._diagnostic = {"stage": "starting", "at": time.time(),
                            "generation": self._account_generation}
        try:
            self.retry_library_mutations()
            self._detect_tick()
        except ChromeError:
            self._trace("browser_error")
            raise
        except Exception:
            self._trace("error")
            raise
        finally:
            self._diagnostic = dict(self._diagnostic, at=time.time())
            self._publish_overlay()
            self.overlay.drain(self._account_generation, self._overlay_command)

    @history_locked
    def _publish_overlay(self):
        states = {}
        if (self.cfg.data.detection_enabled
                and not self.cfg.data.privacy_mode and not self.privacy.blocked("cloud")):
            for tab, payload in self.extension.live_tabs():
                url = payload.get("url") or ""
                try:
                    host = urlsplit(url).hostname
                except ValueError:
                    continue
                if self._current and self._current.detection.url == url and self._current.media:
                    video = self._current.detection.video
                    if video and video.tab_id and video.tab_id != str(tab):
                        continue
                    media = self._current.media
                    if (self._current.confidence < self.cfg.data.min_match_score
                            or self.cfg.data.hide_adult_content and media.is_adult_content()):
                        continue
                    data = self._ui_payload()
                    states[tab] = {"url": url, "media": f"anilist:ANIME:{media.id}", "title": data["title"],
                                   "unit": str(data.get("episode") or ""), "kind": "ANIME",
                                    "position": self._current.detection.video.current_time if self._current.detection.video else None,
                                    "overlayVisible": self.cfg.data.browser_overlay_enabled and host not in self.cfg.data.browser_overlay_exclusions}
                    states[tab]["playerID"] = video.player_id if video else ""
                    states[tab]["duration"] = video.duration if video else None
                    states[tab]["paused"] = video.paused if video else True
                    if self.cfg.data.aniskip_enabled and video and video.duration > 0 and self._current.detection.episode:
                        intervals = self.skip_service.get(media.id, self._current.detection.episode, video.duration)
                        states[tab]["skip"] = next((i for i in intervals if i["start"] <= video.current_time < i["end"]), None)
                        states[tab]["autoAllowed"] = media.id not in self.cfg.data.skip_exclusions
                        states[tab]["autoSkip"] = (self.cfg.data.automatic_skipping
                                                   and media.id not in self.cfg.data.skip_exclusions)
                if tab in states:
                    states[tab]["document"] = str(payload.get("documentID") or "")[:100]
                    style = self.cfg.data.browser_overlay_styles.get(host) or {}
                    states[tab]["theme"] = "light" if style.get("theme") == "light" else "dark"
                    states[tab]["positionSide"] = "left" if style.get("position") == "left" else "right"
        self.overlay.publish(states, self._account_generation)

    @history_locked
    def _overlay_command(self, job):
        from .media import MediaKey
        state = job["state"]; key = MediaKey.parse(state["media"])
        if (job["binding"][0] != self._account_generation or not self.cfg.data.detection_enabled
                or self.cfg.data.privacy_mode or self.privacy.blocked("cloud")):
            raise ValueError("Overlay account or settings changed")
        if key.kind.value != "ANIME":
            raise ValueError("Overlay requires an anime session")
        if job["command"] == "togglePause":
            return {"playerAction": "togglePause"}
        if job["command"] == "skip":
            interval = state.get("skip")
            session = self._current
            video = session.detection.video if session else None
            if (not self.cfg.data.aniskip_enabled or key.kind.value != "ANIME" or not interval or not video
                    or not interval["start"] <= video.current_time < interval["end"]
                    or abs(video.duration-interval["duration"]) > 2
                    or job.get("automatic") and (not self.cfg.data.automatic_skipping or key.anilist_id in self.cfg.data.skip_exclusions)):
                raise ValueError("Skip interval no longer matches this player")
            return {"playerAction": "seek", "interval": interval}
        if job["command"] == "autoSkip":
            if key.kind.value != "ANIME":
                raise ValueError("Skipping applies to anime only")
            exclusions = set(self.cfg.data.skip_exclusions)
            if key.anilist_id in exclusions:
                exclusions.remove(key.anilist_id)
            else:
                exclusions.add(key.anilist_id)
            self.cfg.set(skip_exclusions=sorted(exclusions))
        elif job["command"] in ("theme", "position"):
            host = urlsplit(state["url"]).hostname
            styles = dict(self.cfg.data.browser_overlay_styles)
            style = dict(styles.get(host) or {})
            if job["command"] == "theme":
                style["theme"] = "light" if style.get("theme") != "light" else "dark"
            else:
                style["position"] = "left" if style.get("position") != "left" else "right"
            styles[host] = style; self.cfg.set(browser_overlay_styles=styles)
        elif job["command"] == "hide":
            host = urlsplit(state["url"]).hostname
            self.cfg.set(browser_overlay_exclusions=list(dict.fromkeys([*self.cfg.data.browser_overlay_exclusions, host])))
        elif job["command"] == "openDetails":
            self.bridge.open_media.emit({"generation": self._account_generation,
                                         "entry": {"anilist_id": key.anilist_id, "media_type": key.kind.value, "title": state["title"]}})
        return {"message": "Done"}

    @history_locked
    def playback_snapshot(self):
        """Capture the shared controller once; no second detection or tracking loop."""
        if not self.cfg.data.detection_enabled:
            return None
        if self._current and self._current.media and self._current.confidence >= self.cfg.data.min_match_score:
            data = self._ui_payload()
            body = {"media": f"anilist:ANIME:{self._current.media.id}", "title": data["title"],
                    "unit": str(data.get("episode") or ""), "url": data.get("url") or "",
                    "timestamp": data.get("current_time")}
        else:
            return None
        return {"generation": self._account_generation, "account": self._active_account, "body": body,
                "duration": data.get("duration"), "paused": data.get("paused")}

    def _player_targets(self):
        if not self._current or not self.cfg.data.detection_enabled:
            return []
        video = self._current.detection.video
        return [{"tab": str(tab), "url": payload["url"], "document": payload["documentID"],
                 "playerID": video.player_id if video else "",
                 "playerDocument": payload["playerDocument"], "playerURL": payload["playerURL"]}
                for tab, payload in self.extension.live_tabs()
                 if payload.get("url") == self._current.detection.url and payload.get("playerVersion") == 1
                 and (not video or not video.tab_id or video.tab_id == str(tab))
                and payload.get("documentID") and payload.get("playerDocument") and payload.get("playerURL")
                and (payload.get("video") or {}).get("hasVideo")]

    @history_locked
    def handoff_position(self, generation, media, unit):
        from .continuity import position
        snapshot = self.playback_snapshot()
        if (self.privacy.active() or not snapshot or generation != snapshot["generation"]
                or snapshot["body"]["media"] != media or snapshot["body"]["unit"] != unit
                or not self._current.detection.video or self._current.detection.video.seeking):
            raise ValueError("Play the selected episode outside Incognito to share its position.")
        video = self._current.detection.video
        return position(media, unit, video.current_time, video.duration)

    def _player_binding(self):
        current = self._current
        return (self._account_generation, self.privacy.epoch, current.media.id if current and current.media else None,
                current.detection.episode if current else None)

    @history_locked
    def desktop_actions(self):
        return self.player_commands.pending(self._player_binding(), self._player_targets())

    @history_locked
    def extension_collection_plans(self):
        if not self.cfg.data.detection_enabled or self.privacy.blocked("detection"):
            return []
        return self.integrations.collection_plans()

    @history_locked
    def request_player_action(self, action, generation, point=None, *, expected=None):
        if generation != self._account_generation:
            raise ValueError("Account changed")
        if expected is not None:
            current = self._current
            if (not current or not current.media or self.privacy.active()
                    or current.confidence < self.cfg.data.min_match_score
                    or expected.get("_privacy_epoch") != self.privacy.epoch
                    or expected.get("anilist_id") != current.media.id
                    or str(expected.get("episode")) != str(current.detection.episode)
                    or expected.get("url") != current.detection.url
                    or expected.get("session_start") != current.session_start):
                raise ValueError("Playback changed. Try again on the current episode.")
        if self.privacy.blocked("detection"):
            raise ValueError("Player controls require active detection")
        targets = self._player_targets()
        if len(targets) != 1:
            raise ValueError("Requires one matching active player in the updated browser extension")
        if expected is not None and expected.get("_player_target") != targets[0]:
            raise ValueError("The player changed. Wait for the next playback update.")
        video = self._current.detection.video
        if not video:
            raise ValueError("Active video is unavailable")
        position = None
        if point:
            media = f"anilist:ANIME:{self._current.media.id}" if self._current.media else ""
            if (point["media"] != media or point["unit"] != str(self._current.detection.episode)
                    or point.get("url") != self._current.detection.url):
                raise ValueError("Open the matching episode before restoring its timestamp")
            position = point.get("timestamp")
            if point.get("duration") is not None and abs(point["duration"]-video.duration) > 2:
                raise ValueError("The active player has a different episode duration")
        return self.player_commands.submit(self._player_binding(), targets[0], action, position, video.duration)

    @history_locked
    def desktop_command(self, request):
        if not isinstance(request, dict):
            raise ValueError("Invalid command")
        if request.get("command") in {"desktopConfirm", "desktopResult"} and (
                not isinstance(request.get("id"), str) or len(request["id"]) != 32):
            raise ValueError("Invalid desktop command identity")
        if request.get("command") == "desktopConfirm":
            return self.player_commands.confirm(request.get("id"), self._player_binding(), self._player_targets())
        if request.get("command") == "desktopResult":
            return self.player_commands.finish(request.get("id"), request.get("status"), request.get("error", ""))
        return self.overlay.submit(request)

    def _trace(self, stage, **fields):
        self._diagnostic = dict(self._diagnostic, stage=stage, at=time.time(), **fields)

    def detection_diagnostics(self):
        from .diagnostics import detection_report
        snapshot = dict(self._diagnostic)
        if snapshot.get("generation") != self._account_generation:
            snapshot = {"stage": "waiting"}
        report = detection_report(self.cfg.data, snapshot, self.extension.diagnostics(),
                                  dict(self._diagnostic_channels))
        for channel, status in self.discord_connection()["channels"].items():
            name = "Discord RPC" if channel == "discord" else "Vencord"
            if status["state"] != "Connected":
                report["rows"][name] = f"{status['state']} · {status['hint']}"
        return report

    def _diagnose_candidate(self, best, source, count, generation):
        self._diagnostic = {"stage": "no_video", "at": time.time(), "source": source,
                            "tabs": count, "generation": generation}
        if best:
            video = best.video
            self._trace("unsupported", player="Ended" if video.ended else
                        "Loading" if video.ready_state < 2 else "Paused" if video.paused else "Playing")

    def _detect_tick(self):
        if self.privacy.blocked("detection"):
            self._no_video()
            self._trace("paused")
            return
        generation = self._account_generation
        privacy_epoch = self.privacy.epoch
        self._retry_pending_episodes()
        self.mal.tick()
        if self._manual:
            self._trace("manual", title=self._manual.get("title", ""), episode=self._manual.get("episode"))
            # Manual mode: broadcast whatever the user typed and skip detection.
            self._sync_manual()
            self._set_chrome_status(self.extension.connected or self._debug_available(), "Manual presence")
            return

        if not self.cfg.data.detection_enabled:
            self._trace("paused")
            self._set_chrome_status(self.extension.connected or self._debug_available(), "Detection paused")
            return

        # Prefer the browser extension: it works with a normally-launched
        # browser, so any tab the user opened counts (no debug-port relaunch).
        ext = self.extension.live_tabs()
        if self.cfg.data.mpv_enabled or self.cfg.data.vlc_enabled:
            from .local_players import active
            local = active(self.cfg.data)
            if local and (not local.video.paused or not ext):
                self._trace("matching", title=local.cleaned_title, episode=local.episode, source=local.website)
                media, confidence = self._resolve_anime(local)
                self._update_session(local, media, confidence, generation, privacy_epoch)
                return
        if ext:
            self._tick_extension(ext, generation, privacy_epoch)
            return

        if not self._ensure_chrome():
            # Authenticated heartbeats and stale video samples establish a
            # connection, but must never advance playback or keep it alive.
            if self.extension.connected:
                self._set_chrome_status(True, "Bridge · Connected")
                self._trace("bridge_idle", source="Extension")
            else:
                self._set_chrome_status(False, "Not connected")
                self._trace("browser", source="CDP" if self.cfg.data.remote_debugging_fallback else "Extension")
            self._no_video()
            return

        targets = self.chrome.discover()
        if not targets:
            self._trace("no_tabs", source="CDP")
            self._set_chrome_status(True, "Connected · No tabs")
            self._no_video()
            return

        pages = [t for t in targets if t.type == "page"]
        iframes = [t for t in targets if t.type == "iframe"]

        candidates = self._gather_pages(pages, iframes)
        best = self._choose_best(candidates)
        self._diagnose_candidate(best, "CDP", len(pages), generation)

        self._set_chrome_status(True, f"Connected · {len(pages)} tab(s)")

        if best is None:
            self._no_video()
            return

        ctx = self._build_context(best)
        detection = self.registry.detect(ctx) if ctx else None
        if detection is None:
            self._no_anime()
            self._missing_netflix_labels(ctx, generation, privacy_epoch)
            return

        detection.video = detection.video or best.video
        self._apply_manual_override(detection)
        self._trace("matching", title=detection.cleaned_title or detection.raw_title, episode=detection.episode)
        media, confidence = self._resolve_anime(detection)
        if detection.extraction_confidence is not None:
            confidence = min(confidence, detection.extraction_confidence * 100)
        self._update_session(detection, media, confidence, generation, privacy_epoch)

    @history_locked
    def test_extension(self, identity, generation, epoch):
        """Read existing browser reports only. No page commands, network, RPC or sync."""
        if (generation != self._account_generation or epoch != self.privacy.epoch
                or self.integrations.account != self._active_account or self.privacy.active()
                or self.cfg.data.privacy_mode or not self.cfg.data.detection_enabled):
            raise ValueError("Test Detection requires the active profile and normal detection outside privacy mode.")
        contexts = [PageContext(payload.get("url") or "", payload.get("title") or "",
                                episode=payload.get("episode"), episode_title=payload.get("episodeTitle") or "",
                                extension_data=payload.get("extensionData"), netflix=payload.get("netflix"))
                    for _, payload in self.extension.live_tabs() if (payload.get("video") or {}).get("hasVideo")]
        return self.integrations.probe(identity, contexts)

    def _tick_extension(self, ext, generation=None, privacy_epoch=None):
        privacy_epoch = self.privacy.epoch if privacy_epoch is None else privacy_epoch
        """Detection from the browser-extension bridge (normal browser tabs)."""
        generation = self._account_generation if generation is None else generation
        candidates = []
        for tab_key, payload in ext:
            video_raw = payload.get("video") or {}
            video = _to_video_state(video_raw)
            video.player_id = str(video_raw.get("playerID") or "")[:100]
            video.src = f"{tab_key}:{payload.get('playerDocument') or payload.get('documentID') or ''}:{video.player_id}"
            candidates.append(
                Candidate(
                    _ExtTarget(str(tab_key), payload.get("url") or ""),
                    {
                        "browser": payload.get("browser") if payload.get("browser") in BROWSERS else "",
                        "title": payload.get("title") or "",
                        "episode": payload.get("episode"),
                        "episodeTitle": payload.get("episodeTitle"),
                        "netflix": payload.get("netflix"),
                        "extensionData": payload.get("extensionData"),
                        "visibility": payload.get("visibility") or "visible",
                        "focused": bool(payload.get("focused", True)),
                    },
                    video,
                )
            )

        best = self._choose_best(candidates)
        self._diagnose_candidate(best, "Extension", len(candidates), generation)
        browser = best.info.get("browser") if best else ""
        self._diagnostic["browser"] = browser
        self._set_chrome_status(True, f"Bridge · {browser or 'Connected'}")
        if best is None:
            self._no_video()
            return

        ctx = self._build_context(best)
        detection = self.registry.detect(ctx) if ctx else None
        if detection is None:
            self._no_anime()
            self._missing_netflix_labels(ctx, generation, privacy_epoch)
            return

        if detection.video:
            detection.video.src = f"{best.target.id}:{detection.extension_id}:{detection.video.src}"
        else:
            detection.video = best.video
        detection.video.tab_id = str(best.target.id)
        self._apply_manual_override(detection)
        self._trace("matching", title=detection.cleaned_title or detection.raw_title, episode=detection.episode)
        media, confidence = self._resolve_anime(detection)
        if detection.extraction_confidence is not None:
            confidence = min(confidence, detection.extraction_confidence * 100)
        self._update_session(detection, media, confidence, generation, privacy_epoch)

    # ---------------------------------------------------------------- chrome
    # Cooldown between automatic Chrome relaunches (seconds). Chrome dying is
    # usually a crash/quit; giving it a breather avoids a launch loop, while a
    # shorter delay than the launch gate keeps recovery snappy.
    CHROME_RELAUNCH_COOLDOWN = 30.0

    def _debug_available(self):
        if self.extension.connected or not self.cfg.data.remote_debugging_fallback:
            return False
        self.chrome.port = self.cfg.data.chrome_debugging_port
        return self.chrome.is_available()

    def _ensure_chrome(self):
        if self.extension.connected or not self.cfg.data.remote_debugging_fallback:
            return False
        if self._debug_available():
            self._chrome_was_up = True
            self._last_chrome_launch = 0.0
            return True
        if not self.cfg.data.chrome_auto_launch:
            return False
        if self.cfg.data.extension_enabled and time.time() - self._bridge_started < 35:
            return False
        # First launch (or manual "Launch Chrome") happens immediately; after
        # that, only relaunch when the browser was actually up and has dropped,
        # and not more often than the cooldown allows.
        now = time.time()
        gate = self._launch_attempted and not self._chrome_was_up
        if gate:
            return False
        if now - self._last_chrome_launch < self.CHROME_RELAUNCH_COOLDOWN:
            return False
        self._last_chrome_launch = now
        self._launch_attempted = True
        self._chrome_was_up = False
        self.bridge.log.emit(f"Launching {self.cfg.data.browser.title()} with remote debugging…")
        try:
            message = self.chrome.launch()
            self.bridge.log.emit(message)
        except ChromeError as exc:
            self.bridge.log.emit(f"Fallback browser launch failed: {exc}")
        # The next detection poll checks readiness without blocking repair.
        return False

    def launch_chrome(self):
        """Called from the UI (Launch Chrome button)."""
        self._launch_attempted = False
        self._last_chrome_launch = 0.0
        try:
            message = self.chrome.launch()
            self.bridge.log.emit(message)
            return True
        except ChromeError as exc:
            self.bridge.log.emit(f"Chrome launch failed: {exc}")
            return False

    def launch_pwa(self, url):
        """Called from the UI (Launch as PWA / PWA URL launcher)."""
        try:
            message = self.chrome.launch_pwa(url)
            self.bridge.log.emit(message)
            return True
        except ChromeError as exc:
            self.bridge.log.emit(f"PWA launch failed: {exc}")
            return False

    # ------------------------------------------------------------ overrides
    @staticmethod
    def _override_key(url):
        """Stable key for a page: scheme + host + path (no query/fragment)."""
        return correction_key(url)

    def _apply_manual_override(self, detection):
        overrides = self.cfg.data.overrides or {}
        override = next((overrides[key] for key in correction_aliases(detection.url) if key in overrides), None)
        if not override:
            return
        if override.get("title"):
            detection.corrected = True
            detection.cleaned_title = override["title"]
            detection.raw_title = override["title"]
            detection.season = None
        if override.get("episode") not in (None, ""):
            if str(override["episode"]) != str(detection.episode):
                detection.episode_title = ""
            detection.episode = override["episode"]

    def set_manual_override(self, url, title, episode=None):
        """Persist a user-supplied title/episode for a page (the "Wrong match?"
        button). Empty title clears any saved override."""
        overrides = dict(self.cfg.data.overrides or {})
        key = self._override_key(url)
        if not title:
            overrides.pop(key, None)
        else:
            overrides[key] = {"title": title, "episode": episode}
        self.cfg.set(overrides=overrides)
        self._last_recent_key = None  # let the next tick record with new identity

    # ------------------------------------------------------------- gathering
    def _gather_pages(self, pages, iframes):
        children = {}
        for frame in iframes:
            children.setdefault(frame.parent_id, []).append(frame)

        candidates = []
        for page in pages:
            ok, info = self.chrome.evaluate(page, PAGE_INFO_JS)
            if not ok or not isinstance(info, dict):
                info = {}
            video_raw = info.get("video") or {}
            has_video = bool(video_raw.get("hasVideo"))

            # The <video> often lives in a cross-origin iframe (player host).
            # Its CDP target has this page's id as parentId, so attach there.
            if not has_video:
                for frame in children.get(page.id, []):
                    ok2, vinfo = self.chrome.evaluate(frame, PAGE_INFO_JS)
                    if ok2 and isinstance(vinfo, dict) and vinfo.get("video", {}).get("hasVideo"):
                        video_raw = vinfo.get("video")
                        info.setdefault("video", {}).update(video_raw)
                        info["video_iframe_url"] = frame.url
                        has_video = True
                        break

            candidates.append(Candidate(page, info, _to_video_state(video_raw)))
        return candidates

    @staticmethod
    def _score(candidate):
        """Rank tabs: prefer visible, focused, playing, loaded videos."""
        video, info = candidate.video, candidate.info
        score = 10.0 if video.has_video else 0.0
        if not video.paused:
            score += 5.0
        if video.ended:
            score -= 6.0
        if video.ready_state >= 3:
            score += 2.0
        if info.get("visibility") == "visible":
            score += 4.0
        if info.get("focused"):
            score += 3.0
        return score

    def _choose_best(self, candidates):
        candidates = [c for c in candidates if c.video.has_video and not c.video.ended]
        if not candidates:
            return None
        scored = [(self._score(c), c) for c in candidates]
        best_score = max(s for s, _ in scored)
        top = [c for s, c in scored if s == best_score]
        # Sticky tab: on a tie, keep the site currently being watched so two
        # open anime tabs don't make the presence flap between them.
        if len(top) > 1 and self._current is not None:
            for c in top:
                if c.target.url == self._current.detection.url:
                    return c
            current_host = urlsplit(self._current.detection.url).netloc.lower()
            for c in top:
                if urlsplit(c.target.url).netloc.lower() == current_host:
                    return c if c.video.has_video else None
        best = top[0]
        return best if best.video.has_video else None

    def _build_context(self, candidate):
        """Build a PageContext, pulling __NEXT_DATA__ for Crunchyroll on demand."""
        url = candidate.target.url
        next_data = None
        host = urlsplit(url).netloc.lower()
        # __NEXT_DATA__ can only be read through CDP; an extension-reporting
        # normal browser falls back to the Crunchyroll page-title pattern.
        if "crunchyroll" in host and not isinstance(candidate.target, _ExtTarget) and self._debug_available():
            cached = self._next_data_cache.get(candidate.target.id)
            if cached and cached[0] == url:
                next_data = cached[1]
            else:
                ok, raw = self.chrome.evaluate(candidate.target, NEXT_DATA_JS)
                next_data = raw if ok and isinstance(raw, str) else None
                self._next_data_cache[candidate.target.id] = (url, next_data)
        labels = candidate.info.get("netflix")
        if host == "netflix.com" or host.endswith(".netflix.com"):
            self._trace("unsupported", netflix="Domain matched · " + (
                "No usable player labels yet" if candidate.info.get("netflix") is not None
                else f"Missing player labels · show controls or reload with Bridge {BRIDGE_VERSION}"))
            # Reuse a confirmed correction even if the controls disappear after
            # a reload. The enabled adapter still decides whether the URL qualifies.
            override = self.cfg.data.overrides.get(self._override_key(url))
            if override and override.get("title") and override.get("episode") and not labels:
                labels = {"title": override["title"], "method": "page"}
        return PageContext(
            url=url,
            document_title=candidate.info.get("title") or candidate.target.title,
            next_data=next_data,
            episode=candidate.info.get("episode"),
            episode_title=candidate.info.get("episodeTitle") or "",
            extension_data=candidate.info.get("extensionData"),
            netflix=labels,
        )

    def _missing_netflix_labels(self, ctx, generation, privacy_epoch):
        from ..browser.detectors import Detection, NetflixDetector
        reader = NetflixDetector()
        if (not ctx or not reader.matches(ctx.url) or reader.is_navigation(ctx)
                or generation != self._account_generation or privacy_epoch != self.privacy.epoch
                or self.privacy.active() or self.cfg.data.privacy_mode
                or not any(p["id"] == "official-netflix" for p in self.integrations.packages)):
            return
        self._prompt_match(Detection("Netflix", ctx.url), [], "", None, 0)

    # -------------------------------------------------------------- no video
    def _no_video(self):
        """No tab is playing a video: flush watch time, hide RPC (per config),
        or send an idle presence when enabled."""
        self._watch_progress.clear()
        if self._current is not None:
            self._flush_watch(self._current.key)
            self._current = None
            if not self.cfg.data.idle_presence and self.cfg.data.hide_when_no_video:
                self._clear_rpc()
            self.bridge.detection.emit({"clear": True})
        elif self.cfg.data.idle_presence:
            self._send_idle_presence()

    def _no_anime(self):
        self._no_video()  # same behavior: nothing to show

    # ------------------------------------------------- manual / idle / watch
    def set_manual_presence(self, title, episode="", website="", url=""):
        """User-driven "Watch anything" presence. Empty title clears it."""
        self._watch_progress.clear()
        if title:
            self._manual = {
                "title": title,
                "episode": episode or None,
                "website": website or "",
                "url": url or "",
            }
        else:
            self._manual = None
        self._last_sent = None  # force the next tick to broadcast

    def clear_manual_presence(self):
        """Public entry point for the UI 'Clear manual' button."""
        self.set_manual_presence("")

    def _sync_manual(self):
        manual = self._manual or {}
        if not self.cfg.data.rpc_enabled:
            return
        title = manual.get("title") or "Anime"
        episode = manual.get("episode") or ""
        ep = f"Episode {episode}" if episode else ""
        details = f"Watching: {title}"[:128]
        state = (ep or "Watching")[:128]
        buttons = []
        if manual.get("url"):
            buttons.append({"label": "Watch Anime", "url": manual["url"]})
        payload = {"details": details, "state": state, "buttons": buttons, "large_image": None}
        self._update_rpc(details, state, None, title, None, None, buttons, payload)

    def _send_idle_presence(self):
        if not self.cfg.data.rpc_enabled:
            return
        details = "Browsing anime"
        state = "Nothing playing"
        buttons = []
        payload = {"details": details, "state": state, "buttons": buttons, "large_image": None}
        self._update_rpc(details, state, None, details, None, None, buttons, payload)

    @history_locked
    def _accumulate_watch_time(self):
        """Use consecutive observed samples; content coverage differs from elapsed time."""
        from .timeline import measured_span, Timeline
        from .private_store import PrivateStore
        from .media import MediaKey
        current = self._current
        if current is None:
            return
        video = current.detection.video or VideoState()
        matched = current.media and current.confidence >= self.cfg.data.min_match_score
        sample_key = (current.key, current.media.id if matched else None, self.privacy.epoch)
        prev = self._watch_progress.get(sample_key)
        sample, span = measured_span(prev, video, video.sampled_at if video.sampled_at is not None else time.monotonic())
        self._watch_progress.clear()
        if sample:
            self._watch_progress[sample_key] = sample
        if span:
            self._watch_accum[current.key] = self._watch_accum.get(current.key, 0) + span[2]
            measured = None
            if (matched and current.detection.episode
                    and not self.privacy.blocked("history") and not self.privacy.blocked("statistics")):
                measured = Timeline(PrivateStore(self.private_path, self._active_account)).record(
                    MediaKey("ANIME", current.media.id), str(current.detection.episode), video.duration, span)
            self._flush_watch(current.key, measured)

    @staticmethod
    def _episode_complete(video):
        """Sync only when a finite video has reached at least 90% playback."""
        import math
        if (video is None or not video.has_video or video.duration <= 0
                or not math.isfinite(video.duration) or not math.isfinite(video.current_time)):
            return False
        return video.current_time >= video.duration * 0.9

    def _maybe_sync_anilist(self, session, video):
        """Apply the same playback checks to each independently enabled list."""
        if self.privacy.blocked("sync") or session.key in self._private_sync_keys:
            return
        anilist = self.cfg.data.anilist_sync_enabled and self.cfg.data.anilist_access_token
        if not anilist and not self.mal.automatic():
            return
        if self._manual or not self.cfg.data.detection_enabled:
            return
        if (session.media is None or session.confidence < self.cfg.data.min_match_score
                or not self._episode_complete(video) or not session.detection.episode):
            return
        from .timeline import Timeline, coverage
        from .private_store import PrivateStore
        from .media import MediaKey
        timeline = Timeline(PrivateStore(self.private_path, self._active_account))
        key = MediaKey("ANIME", session.media.id)
        # An explicit rewatch is local and independent of the original AniList progress.
        if timeline.cycles(key)["current"] != "first":
            return
        measured = timeline.episode(key, str(session.detection.episode))
        if not measured or coverage(measured) < .9 or abs(measured["duration"]-video.duration) > 2:
            return
        label = str(session.detection.episode)
        if not label.isascii() or not label.isdecimal() or len(label) > 8:
            return
        episode = int(label)
        if episode <= 0:
            return
        correction=self.watchlog.progress_edit(session.media.id)
        if correction and episode>correction["progress"] and session.session_start<=correction["at"]:
            return  # An explicit correction wins over the already-playing episode.
        account = self._active_account
        if self.mal.automatic():
            self.mal.enqueue(session.media, episode, session.session_start)
        if not anilist or not account or account.casefold() != self.cfg.data.anilist_sync_account.casefold():
            return
        from .anime_sync import AnimeSyncQueue
        from .media_identity import media_id
        baseline = next((entry for rows in self.watchlog.anilist_sections().values() for entry in rows
                         if media_id(entry) == session.media.id), None)
        expected = ({"progress": baseline.get("progress", 0), "status": baseline.get("status"),
                     "updatedAt": baseline["updated_at"]} if baseline and baseline.get("updated_at") else None)
        queue = AnimeSyncQueue(self.private_path, account)
        queue.enqueue(session.media.id, episode, session.media.episodes, session.media.display_title(),
                      time.time(), session.session_start, expected)
        self._retry_pending_episodes()

    def sync_status(self):
        from .anime_sync import AnimeSyncQueue
        rows = (AnimeSyncQueue(self.private_path, self._active_account).rows()
                if self._active_account else [])
        with self._anilist_status_lock:
            pending = [f"{row['body']['title']} · Episode {row['body']['episode']}" for row in rows]
            errors = list(dict.fromkeys(row["error"] for row in rows if row["error"]))
            return {'account': self.cfg.data.anilist_sync_account,
                    'last_success': self.cfg.data.anilist_last_sync,
                    'pending': pending, 'error': '; '.join(errors) or self._anilist_sync_error,
                    'activity': self._anilist_sync_activity}

    def _emit_sync_status(self, error=None, activity=None):
        with self._anilist_status_lock:
            if error is not None:
                self._anilist_sync_error = error
            if activity is not None:
                self._anilist_sync_activity = activity
            status = self.sync_status()
        self.bridge.anilist_sync_status.emit(status)

    def retry_anilist_sync(self):
        """Retry failed completed episodes, even after the viewer changes tabs."""
        self._retry_pending_episodes(force=True)
        self.sync_anilist()

    def _retry_pending_episodes(self, force=False):
        if self.privacy.blocked("sync"):
            return
        if (not self.cfg.data.anilist_sync_enabled or not self.cfg.data.detection_enabled
                or self._manual or self.stop_event.is_set()):
            return
        from .anime_sync import AnimeSyncQueue
        from ..anime.anilist import AniListConflict
        account, generation, token = self._active_account, self._account_generation, self.cfg.data.anilist_access_token.strip()
        if not account or not token or account.casefold() != self.cfg.data.anilist_sync_account.casefold():
            return
        with self._anilist_status_lock:
            if self._durable_sync_running:
                return
            queue = AnimeSyncQueue(self.private_path, account)
            jobs = [row for row in queue.rows(due=not force) if row["state"] == "pending"][:20]
            if not jobs:
                return
            self._durable_sync_running = True
        log = self.watchlog
        privacy_epoch = self.privacy.epoch

        def active():
            return (privacy_epoch == self.privacy.epoch and not self.privacy.blocked("sync")
                    and not self.stop_event.is_set() and generation == self._account_generation
                    and token == self.cfg.data.anilist_access_token.strip()
                    and account == self._active_account and self.cfg.data.anilist_sync_enabled
                    and self.cfg.data.detection_enabled and not self._manual)

        def run():
            lease = None
            try:
                with self._anilist_sync_lock:
                    if not active():
                        return
                    lease = queue.store.acquire_sync()
                    if not lease:
                        return
                    client = AniListClient(access_token=token)
                    try:
                        for index, operation in enumerate(jobs):
                            if index and self.stop_event.wait(3):
                                break
                            if not active():
                                break
                            body = operation["body"]
                            correction = log.progress_edit(operation["identity"])
                            if (correction and body["episode"] > correction["progress"]
                                    and body["session_start"] <= correction["at"]):
                                queue.finish(operation, "cancelled")
                                continue
                            valid = lambda: active() and queue.current(operation, lease)
                            if not valid():
                                continue
                            try:
                                client.sync_progress(operation["identity"], body["episode"], body["total"],
                                    account=account, observed_at=body["observed_at"],
                                    expected=body.get("expected"), current=valid)
                                remote = getattr(client, "last_progress_snapshot", None)
                                queue.finish(operation, remote=remote)
                                if remote and remote.get("updatedAt"):
                                    from .media_identity import media_id
                                    sections = log.anilist_sections()
                                    for entries in sections.values():
                                        for entry in entries:
                                            if media_id(entry) == operation["identity"]:
                                                entry.update(progress=remote["progress"], status=remote["status"],
                                                             updated_at=remote["updatedAt"])
                                    log.set_anilist_sections(sections)
                                if active():
                                    self.cfg.set(anilist_last_sync=time.time())
                                    self._emit_sync_status(error="", activity=f"Episode {body['episode']} is up to date")
                            except AniListConflict:
                                queue.finish(operation, "conflict", "AniList changed; refresh and review the pending update.")
                            except Exception:
                                queue.retry(operation)
                    finally:
                        client._session.close()
            finally:
                if lease:
                    queue.store.release_sync(lease)
                with self._anilist_status_lock:
                    self._durable_sync_running = False
                self._emit_sync_status()

        threading.Thread(target=run, daemon=True, name="anime-sync").start()

    @history_locked
    def _flush_watch(self, key, measured=None):
        secs = self._watch_accum.pop(key, 0)
        if secs <= 0:
            return
        meta = self._watch_meta.get(key)
        if not meta:
            return
        title, episode, website, url, cover = meta
        playback = None
        if self._current and self._current.key == key:
            video = self._current.detection.video
            if video:
                playback = {"current_time": video.current_time, "duration": video.duration}
                if measured:
                    from .timeline import coverage
                    playback.update(coverage=coverage(measured), cycle=measured["cycle"])
        if not self.privacy.blocked("history"):
            self.recent.add_watch_seconds(title, episode, website, secs, playback=playback)
        media = self._current.media if self._current and self._current.key == key else None
        if not self.privacy.blocked("statistics"):
            self.watchlog.add(media.display_title() if media else title, episode, website, url, cover, secs,
                              media_id=media.id if media else None)
        # Throttle UI refreshes — the watch total changes every poll, but the
        # recent list only needs to redraw (and re-resolve icons) occasionally.
        if time.time() - self._last_recent_emit >= 10:
            self._last_recent_emit = time.time()
            self.bridge.recent.emit(self.recent.items())

    # ------------------------------------------------------------- anilist
    def _resolve_anime(self, detection):
        # Fast path: some sites (Miruro) embed the AniList ID directly in the URL.
        if detection.anilist_id:
            id_key = f"id:{detection.anilist_id}"
            cached = self.cache.get(id_key)
            if cached:
                return Media.from_dict(cached), 100.0
            try:
                media = self.anilist.get_media(detection.anilist_id)
            except AniListError as exc:
                self._trace("match_error")
                self.bridge.log.emit(f"AniList error: {exc}")
                media = None
            if media:
                self.cache.set(id_key, self.anilist.as_dict(media))
                return media, 100.0
            if not (detection.cleaned_title or detection.raw_title):
                return None, 0.0

        search = detection.cleaned_title or detection.raw_title
        if not search:
            return None, 0.0

        if getattr(detection, "season", None) and detection.season > 1:
            import re
            if not re.search(r"\b(?:season\s*|s)\d+|\b\d+(?:st|nd|rd|th) season\b", search, re.I):
                search += f" Season {detection.season}"

        key = normalize_search(search)
        netflix = getattr(detection, "website", "") == "Netflix"
        if netflix:
            key = ("netflix:manual:" if detection.corrected else "netflix:") + key
        cached = self.cache.get(key)
        if cached:
            media = Media.from_dict(cached)
            return media, 100.0

        # Same unresolvable query keeps flowing in every poll tick (e.g. a
        # page whose title can't be matched). AniList rate-limits hard; bang
        # their API once and don't retry the identical key for a few minutes.
        now = time.time()
        if key in self._anilist_miss and now - self._anilist_miss[key] < MISS_TTL:
            if self._anilist_miss_reason.get(key) == "match_error":
                self._trace("match_error")
            return None, 0.0

        try:
            results = []
            # AniList search is strict; walk progressively shorter terms and
            # stop at the first term that returns candidates.
            for term in search_terms(search):
                results = self.anilist.search_media(term, per_page=5)
                if results:
                    break
        except AniListError as exc:
            self._trace("match_error")
            self.bridge.log.emit(f"AniList error: {exc}")
            results = []

        media, confidence = best_match(results, search, self.cfg.data.min_match_score)
        if netflix:
            exact = [m for m in results if self._netflix_title_match(detection, m)]
            if len(exact) == 1:
                media, confidence = exact[0], 100.0
            else:
                if exact:
                    results = exact
                media, confidence = None, 0.0
        if media:
            self.cache.set(key, self.anilist.as_dict(media))
            if confidence < self.cfg.data.min_match_score:
                self.bridge.log.emit(
                    f"Low-confidence AniList match ({confidence:.0f}%) for '{search}' -> "
                    f"'{media.display_title()}'"
                )
                self._prompt_match(detection, results, search, media, confidence)
        else:
            self._anilist_miss[key] = now
            self._anilist_miss_reason[key] = self._diagnostic.get("stage")
            self.bridge.log.emit(f"No AniList match found for '{search}'")
            if results:
                self._prompt_match(detection, results, search, None, 0.0)
        return media, confidence

    def _prompt_match(self, detection, results, search, current, confidence):
        """Offer the user an inline picker when the automatic match is shaky.

        Runs from the worker thread; throttled to one prompt per URL per minute
        so a misdetected page doesn't spam the UI on every poll tick. Choosing
        a candidate calls ``set_manual_override`` which pins that title to the
        URL, so a wrong guess only needs fixing once.
        """
        now = time.time()
        prompt_key = (detection.url, bool(search)) if detection.website == "Netflix" else detection.url
        if now - self._match_prompted.get(prompt_key, 0.0) < 60.0:
            return
        self._match_prompted[prompt_key] = now
        candidates = [
            {
                "id": m.id,
                "title": m.display_title(),
                "cover": m.cover_extra_large or m.cover_large,
                "url": m.site_url,
                "episodes": m.episodes,
                "is_current": m is current,
            }
            for m in results[:5]
        ]
        self.bridge.match_pending.emit(
            {
                "url": detection.url,
                "_account_generation": self._account_generation,
                "_privacy_epoch": self.privacy.epoch,
                "search": search,
                "episode": detection.episode,
                "current_title": (
                    current.display_title()
                    if current is not None
                    else (detection.cleaned_title or detection.raw_title)
                ),
                "confidence": round(confidence),
                "candidates": candidates,
            }
        )

    # -------------------------------------------------------------- session
    def _update_session(self, detection, media, confidence, generation=None, privacy_epoch=None):
        if detection.website == "Netflix":
            if generation != self._account_generation or privacy_epoch != self.privacy.epoch:
                return
            self._trace("matching", netflix=f"Domain matched · {detection.source} · "
                        f"Season {detection.season or 'unknown'} · Episode {detection.episode or 'unknown'}")
            if not self._verified_netflix(detection, media, confidence):
                self._no_anime()
                self._trace("ambiguous", match="Unverified · progress held")
                self._prompt_match(detection, [media] if media else [], detection.cleaned_title, media, confidence)
                return
        payload = self._record_session(detection, media, confidence, generation, privacy_epoch)
        if payload is not None:
            self._trace("matched" if media else "match_error" if self._diagnostic.get("stage") == "match_error" else "unmatched",
                        match=media.display_title() if media else "No match", confidence=confidence,
                        generation=payload["_account_generation"])
            if detection.video and detection.video.paused and not self.cfg.data.show_paused_presence:
                self._trace(self._diagnostic["stage"], suppression="Presence is hidden while playback is paused.")
            elif media and self.cfg.data.hide_adult_content and media.is_adult_content():
                self._trace(self._diagnostic["stage"], suppression="Presence is hidden by the adult-content setting.")
            self._sync_presence()
            self.bridge.detection.emit(payload)

    @staticmethod
    def _netflix_title_match(detection, media):
        import re

        def canonical(title):
            return re.sub(r"\b(\d+)(?:st|nd|rd|th) season\b", r"season \1", normalize_search(title))

        query = canonical(detection.cleaned_title)
        if not query:
            return False
        if detection.season and detection.season > 1 and not re.search(r"\bseason \d+\b", query):
            query += f" season {detection.season}"
        titles = [media.title_native, media.title_romaji, media.title_english, *media.synonyms]
        return query in {canonical(t) for t in titles if t}

    def _verified_netflix(self, detection, media, confidence):
        """The catalogue includes live action. A fuzzy hit alone isn't evidence."""
        if not media or confidence < self.cfg.data.min_match_score:
            return False
        if not detection.corrected and not self._netflix_title_match(detection, media):
            return False
        if detection.source == "movie" and media.format != "MOVIE":
            return False
        if media.format == "MOVIE" and not detection.episode:
            detection.episode = 1
        if not detection.episode:
            return False
        return not (isinstance(detection.episode, int) and media.episodes and detection.episode > media.episodes)

    @history_locked
    def _record_session(self, detection, media, confidence, generation=None, privacy_epoch=None):
        if privacy_epoch is not None and privacy_epoch != self.privacy.epoch:
            return None
        if generation is not None and generation != self._account_generation:
            return None
        identity = (
            detection.website,
            normalize_search(detection.cleaned_title or detection.raw_title),
            detection.episode,
        )
        if detection.website == "Netflix" and media:
            # Season-relative ordinals repeat. Never carry a timeline sample
            # across different AniList entries or Netflix watch identities.
            identity += (media.id, urlsplit(detection.url).path)
        key = "|".join(str(x) for x in identity)
        if self.privacy.blocked("sync") or self._privacy_resume_guard:
            self._private_sync_keys.add(key)
            self._privacy_resume_guard = False
            self.privacy.consume_resume_guard()
        previous = self._current
        if previous and previous.key == key:
            session_start = previous.session_start
        else:
            if previous is not None:
                self._flush_watch(previous.key)
            session_start = time.time()
            logger.info("New session: %s", key)

        self._current = CurrentSession(detection, media, confidence, session_start, key)
        self._watch_meta[key] = (
            (media.display_title() if media else None) or detection.cleaned_title or detection.raw_title,
            detection.episode,
            detection.website,
            detection.url,
            (media.cover_extra_large or media.cover_large) if media else "",
        )
        self._maybe_add_recent()
        self._accumulate_watch_time()
        self._maybe_sync_anilist(self._current, detection.video)
        payload = self._ui_payload()
        targets = (self._player_targets() if media and confidence >= self.cfg.data.min_match_score
                   and detection.video and not self.privacy.active() else [])
        payload["player_ready"] = len(targets) == 1
        if payload["player_ready"]:
            payload["_player_target"] = targets[0]
        return payload

    @history_locked
    def _maybe_add_recent(self):
        if self.privacy.blocked("history"):
            return
        if self._current.key == self._last_recent_key:
            return
        self._last_recent_key = self._current.key
        detection, media = self._current.detection, self._current.media
        entry = {
            "title": (media.display_title() if media else None)
                     or detection.cleaned_title or detection.raw_title,
            "episode": detection.episode,
            "website": detection.website,
            "episode_title": detection.episode_title,
            "season_year": media.season_year if media else None,
            "start_date": getattr(media, "start_date", {}),
            "format": getattr(media, "format", ""),
            "aliases": [media.title_english, media.title_romaji, media.title_native] if media else [],
            "title_english": media.title_english if media else "",
            "url": detection.url,
            "anilist_id": media.id if media else None,
            "mal_id": getattr(media, "mal_id", None),
            "anilist_url": media.site_url if media else "",
            "cover": (media.cover_extra_large or media.cover_large) if media else "",
            "episodes_total": media.episodes if media else None,
            "banner_url": getattr(media, "banner_url", "") if media else "",
            "current_time": detection.video.current_time if detection.video else None,
            "duration": detection.video.duration if detection.video else None,
            "coverage": 0.0,
        }
        if (media and detection.episode and detection.video and self._current.confidence >= self.cfg.data.min_match_score
                and not self.privacy.blocked("statistics")):
            from .timeline import Timeline, coverage
            from .private_store import PrivateStore
            from .media import MediaKey
            measured = Timeline(PrivateStore(self.private_path, self._active_account)).episode(
                MediaKey("ANIME", media.id), str(detection.episode))
            if measured and abs(measured["duration"]-detection.video.duration) <= 2:
                entry.update(coverage=coverage(measured), cycle=measured["cycle"])
        self.recent.add(entry)
        self.bridge.recent.emit(self.recent.items())

    def remove_recent_entry(self, entry):
        """Delete one history entry and refresh the UI list."""
        from .history import history_key
        from .media_identity import MediaIdentity
        local = self.recent.items()
        resolver = MediaIdentity([*local, *self.watchlog.history(local), entry])
        key = history_key(entry, resolver)
        for candidate in local:
            if history_key(candidate, resolver) == key:
                self.recent.remove(candidate)
        self.watchlog.dismiss_history(dict(entry, history_key=list(key)))
        self.bridge.recent.emit(self.recent.items())

    def remove_continue_entry(self, title):
        """Drop *title* from continue watching and the watch-time stats."""
        self.watchlog.remove_title(title)
        self.bridge.recent.emit(self.recent.items())

    def clear_recent(self):
        """Delete all history entries and refresh the UI list."""
        self.recent.clear()
        self.watchlog.clear_feed_history()
        self.bridge.recent.emit(self.recent.items())

    # ------------------------------------------------------------- anilist
    def _make_watchlog(self):
        """WatchLog for the active account (default shared file when none)."""
        return WatchLog(path=watchlog_path_for(self._active_account, APP_DIR), account=self._active_account)

    # ------------------------------------------------------------ anilist
    @property
    def anilist_accounts(self):
        return list(self._accounts)

    @property
    def active_anilist_account(self):
        return self._active_account

    def add_anilist_account(self, username):
        """Add an AniList account and make it active (returns the name)."""
        username = (username or "").strip()
        if not username:
            return ""
        if username not in self._accounts:
            self._accounts.append(username)
        self.switch_anilist_account(username)
        return username

    @history_locked
    def switch_anilist_account(self, username):
        """Switch both local stores; pending samples belong to the old profile."""
        username = (username or "").strip()
        if username.casefold() == self._active_account.casefold():
            return
        for key in list(self._watch_accum):
            self._flush_watch(key)
        self._account_generation += 1
        self.overlay.publish({}, self._account_generation)
        self._diagnostic = {"stage": "waiting"}
        self._watch_accum.clear()
        self._watch_progress.clear()
        self._watch_meta.clear()
        self._last_recent_key = None
        self._current = None
        if username and username not in self._accounts:
            self._accounts.append(username)
        self._active_account = username
        self.extension_developer.cancel()
        self.extension_updates.cancel()
        was_private = self.privacy.blocked("sync") or bool(self._private_sync_keys)
        self.privacy.switch(username)
        self.integrations.packages = (); self.integrations.account = None; self.integrations.checked = 0
        self.integrations.health = {}
        self.integrations.refresh(username)
        if self.privacy.blocked("presence"):
            self._clear_rpc()
        self._private_sync_keys.clear()
        self._privacy_resume_guard = was_private or self.privacy.active() or self.privacy.profile().get("resume_guard", False)
        sessions = dict(self.cfg.data.anilist_sessions)
        if self.cfg.data.anilist_access_token and self.cfg.data.anilist_sync_account:
            sessions[self.cfg.data.anilist_sync_account.casefold()] = self.cfg.data.anilist_access_token
        token = sessions.get(username.casefold(), "")
        self.cfg.set(anilist_username=username, anilist_accounts=self._accounts,
                     anilist_sessions=sessions, anilist_access_token=token,
                     anilist_sync_account=username if token else "", anilist_last_sync=0)
        self.anilist.set_access_token(token)
        self.watchlog = self._make_watchlog()
        self.recent = RecentHistory(path=recent_path_for(username, APP_DIR), account=username)
        self.bridge.recent.emit(self.recent.items())
        label = f"AniList account {username}" if username else "default profile"
        self.bridge.log.emit(f"Switched to {label}.")

    @history_locked
    def export_backup(self, target):
        from .backup import create_backup
        for key in list(self._watch_accum):
            self._flush_watch(key)
        return create_backup(self.cfg, APP_DIR, target)

    @history_locked
    def restore_backup(self, manifest, preferences=True):
        from .backup import restore_backup
        for key in list(self._watch_accum):
            self._flush_watch(key)
        result = restore_backup(self.cfg, APP_DIR, manifest, preferences)
        self._account_generation += 1
        self.overlay.publish({}, self._account_generation)
        self._watch_accum.clear(); self._watch_progress.clear(); self._watch_meta.clear()
        self._last_recent_key = None; self._current = None
        self._accounts = list(self.cfg.data.anilist_accounts)
        self.watchlog = self._make_watchlog()
        self.recent = RecentHistory(path=recent_path_for(self._active_account, APP_DIR), account=self._active_account)
        self.bridge.detection.emit({"clear": True})
        self.bridge.recent.emit(self.recent.items())
        return result

    def remove_anilist_account(self, username):
        """Remove *username* from the account list (its save file is kept)."""
        username = (username or "").strip()
        if not username or username not in self._accounts:
            return
        self._accounts.remove(username)
        self.mal.disconnect(username)
        sessions = dict(self.cfg.data.anilist_sessions)
        sessions.pop(username.casefold(), None)
        changes = {"anilist_sessions": sessions, "anilist_accounts": self._accounts}
        if self.cfg.data.anilist_sync_account.casefold() == username.casefold():
            changes.update(anilist_access_token="", anilist_sync_account="")
            self.anilist.set_access_token("")
        self.cfg.set(**changes)
        if self._active_account == username:
            self.switch_anilist_account("")

    def fetch_account_avatar(self, username=None):
        """Resolve the account avatar URL off the UI thread and emit it.

        Emits ``bridge.account_avatar(username, url)``; the URL is "" when the
        profile has no avatar or the lookup failed. Used by the account
        indicator so you can see at a glance which profile is active.
        """
        username = username or self._active_account or ""
        if not username:
            self.bridge.account_avatar.emit("", "")
            return
        if self.cfg.data.anilist_cache_ttl_days:
            cached = self.cache.get(f"user:{username}:avatar")
            if cached:
                self.bridge.account_avatar.emit(username, cached)
                return

        def _run():
            url = ""
            try:
                url = self.anilist.fetch_user_profile(username) or ""
            except Exception as exc:  # noqa: BLE001 - indicator is best-effort
                self.bridge.log.emit(f"Avatar fetch failed for {username}: {exc}")
            if url:
                self.cache.set(f"user:{username}:avatar", url)
            self.bridge.account_avatar.emit(username, url)

        threading.Thread(target=_run, daemon=True).start()

    def sync_anilist(self, username=None):
        """Two-way AniList sync: pull the list here, push progress live.

        With an access token set, the *pull* reads the authenticated viewer's
        own list (works for private profiles and reflects edits made on
        AniList); without a token it falls back to the active account's public
        list. Imported progress is reconciled into the local watch log
        (idempotent: re-syncing replaces the previous import) and the Library
        tab is refreshed. The *push* half advances AniList progress at 90%
        playback and runs automatically as episodes complete (see
        :meth:`_maybe_sync_anilist`). Runs in a background thread (network I/O).
        """
        import threading

        token = (self.cfg.data.anilist_access_token or "").strip()
        account = (username or self._active_account
                   or (self.cfg.data.anilist_username or "").strip())
        if not token and not account:
            message = "No AniList account or token set."
            self.bridge.log.emit(f"AniList sync skipped: {message}")
            self.bridge.stats_imported.emit(0, message)
            self.bridge.anilist_synced.emit({"account": "", "titles": 0, "message": message})
            return
        with self._anilist_status_lock:
            if self._anilist_pull_inflight:
                if token != self._anilist_pull_token:
                    self._anilist_pull_again = True
                return
            self._anilist_pull_inflight = True
            self._anilist_pull_token = token
        self._emit_sync_status(activity="Reading AniList list…")
        # Snapshot the profile so a mid-flight account switch can't cross files.
        watchlog = self.watchlog

        def _pull():
            client = AniListClient(access_token=token)
            try:
                if token:
                    entries, viewer_name = client.fetch_viewer_list()
                else:
                    entries = client.fetch_user_list(account)
                    viewer_name = account
            except Exception as exc:  # noqa: BLE001 - report and stop
                message = f"AniList sync failed: {exc}"
                self.bridge.log.emit(message)
                self.bridge.stats_imported.emit(0, message)
                self.bridge.anilist_synced.emit(
                    {"account": account, "titles": 0, "message": message}
                )
                self._emit_sync_status(error=str(exc), activity="List sync failed")
                return
            finally:
                client._session.close()

            if token != self.cfg.data.anilist_access_token.strip() or self.stop_event.is_set():
                self.bridge.anilist_synced.emit({'account': account, 'message': 'Sync cancelled: account changed.'})
                return
            target_log = watchlog
            if token and viewer_name.casefold() != account.casefold():
                target_log = WatchLog(path=watchlog_path_for(viewer_name, APP_DIR))
            records = []
            sections = {"Watching": [], "Planning": [], "Completed": []}
            for item in entries:
                media = item.get("media")
                if media is None:
                    continue
                records, sections = self._categorize_list_entry(
                    item, media, records, sections
                )
            imported = target_log.import_titles(records)
            target_log.set_anilist_sections(sections)
            label = viewer_name or account or "AniList"
            count = sum(len(v) for v in sections.values())
            self.bridge.log.emit(
                f"AniList sync ({label}): seeded {len(records)} titles "
                f"({format_hours(imported)}), {count} list entries."
            )
            self.bridge.library_loaded.emit(
                {
                    "username": label,
                    "sections": self._build_library_sections(entries),
                    "message": "",
                }
            )
            self.bridge.stats_imported.emit(len(records), "")
            self.bridge.anilist_synced.emit(
                {"account": label, "titles": len(records), "message": ""}
            )
            if token:
                sessions = dict(self.cfg.data.anilist_sessions)
                sessions[viewer_name.casefold()] = token
                self.cfg.set(anilist_sync_account=viewer_name, anilist_last_sync=time.time(),
                             anilist_sessions=sessions)
            self._emit_sync_status(error="", activity=f"Imported {len(records)} titles from {label}")

        def _run():
            try:
                with self._anilist_sync_lock:
                    _pull()
            except Exception as exc:
                self._emit_sync_status(error=str(exc), activity="List sync failed")
                self.bridge.anilist_synced.emit({'account': account, 'message': f'Sync failed: {exc}'})
            finally:
                with self._anilist_status_lock:
                    self._anilist_pull_inflight = False
                    restart = self._anilist_pull_again
                    self._anilist_pull_again = False
                if restart and not self.stop_event.is_set():
                    self.sync_anilist()

        threading.Thread(target=_run, daemon=True).start()

    def import_anilist_history(self, username=None):
        """Back-compat alias for :meth:`sync_anilist` (stats/Library refresh)."""
        self.sync_anilist(username)

    def refresh_activity_stats(self, force=False):
        """Read this profile's activity off-thread, at most once per five minutes."""
        with self._history_lock:
            account, log, recent = self._active_account, self.watchlog, self.recent
        if not account:
            return
        key = account.casefold()
        with self._anilist_status_lock:
            if key in self._activity_inflight:
                return
            last = max(self._activity_attempts.get(key, 0), log.activity().get("fetched_at", 0))
            if not force and time.time()-last < 300:
                return
            self._activity_inflight.add(key)
            self._activity_attempts[key] = time.time()
        token = self.cfg.data.anilist_access_token if self.cfg.data.anilist_sync_account.casefold() == key else ""
        self.bridge.activity_stats.emit({"account": account, "loading": True})

        def _run():
            client = AniListClient(access_token=token)
            message = ""
            try:
                def cancelled():
                    return self.stop_event.is_set() or self.watchlog is not log
                def progress(snapshot, page):
                    if not cancelled() and not snapshot.get("complete") and (page == 1 or page % 5 == 0):
                        log.set_activity(snapshot)
                        log.history(recent.items())
                        log.analytics()
                        self.bridge.activity_stats.emit({"account": account, "loading": True,
                            "message": f"Loading AniList history · {len(snapshot['items']):,} activities fetched…", "changed": True})
                snapshot = client.fetch_user_activity(account, previous=log.activity(), on_page=progress, cancelled=cancelled)
                if self.stop_event.is_set() or self.watchlog is not log:
                    return
                log.set_activity(snapshot)
                log.history(recent.items())
                log.analytics()
            except Exception as exc:
                message = f"Activity refresh failed; keeping cached data: {exc}"
                self.bridge.log.emit(message)
            finally:
                client._session.close()
                with self._anilist_status_lock:
                    self._activity_inflight.discard(key)
                self.bridge.activity_stats.emit({"account": account, "loading": False, "message": message})

        threading.Thread(target=_run, daemon=True).start()

    def refresh_library(self, username=None):
        """Fetch the active account's full AniList list for the Library tab.

        Runs in a background thread (network I/O). Emits ``library_loaded``
        with ``{"username", "sections", "message"}``; sections group the list
        membership by status so the UI can render Watching/Planning/Completed/
        Paused/Dropped.
        """
        import threading

        username = username or self._active_account or (self.cfg.data.anilist_username or "").strip()
        if not username:
            self.bridge.library_loaded.emit(
                {"username": "", "sections": {}, "message": "No AniList username set."}
            )
            return

        token = self.cfg.data.anilist_access_token if self.cfg.data.anilist_sync_account.casefold() == username.casefold() else ""
        generation = self._account_generation
        key = (username.casefold(), generation)
        with self._anilist_status_lock:
            if key in self._library_fetches:
                return
            self._library_fetches.add(key)
        def _run():
            client = AniListClient(access_token=token)
            try:
                with self._anilist_sync_lock:
                    if generation != self._account_generation or self.stop_event.is_set():
                        return
                    entries = client.fetch_user_list(username)
                sections = self._build_library_sections(entries)
                self.bridge.library_loaded.emit({"username": username, "sections": sections, "message": "",
                    "generation": generation, "fetched_at": time.time()})
            except Exception as exc:  # noqa: BLE001 - report and stop
                self.bridge.log.emit(f"Library fetch failed: {exc}")
                self.bridge.library_loaded.emit(
                    {"username": username, "sections": {}, "message": f"Fetch failed: {exc}",
                     "generation": generation}
                )
                return
            finally:
                client._session.close()
                with self._anilist_status_lock:
                    self._library_fetches.discard(key)

        threading.Thread(target=_run, daemon=True).start()

    def change_episode_progress(self, entry, episode, watched, restore=None):
        self.change_library_status(entry, "EPISODE", {"episode": episode, "watched": watched, "restore": restore})

    def retry_library_mutations(self):
        """Explicit edits remain eligible even when automatic detection is paused."""
        if self.privacy.blocked("sync"):
            return
        privacy_epoch = self.privacy.epoch
        from .library_editor import LibraryEditor
        from .private_store import PrivateStore
        account, generation = self._active_account, self._account_generation
        token = self.cfg.data.anilist_access_token.strip()
        if (not account or not token or self.stop_event.is_set()
                or self.cfg.data.anilist_sync_account.casefold() != account.casefold()):
            return
        with self._anilist_status_lock:
            if self._library_sync_running:
                return
            editor = LibraryEditor(PrivateStore(self.private_path, account), account)
            if not editor.store.pending(prefix="library:anilist:ANIME:"):
                return
            self._library_sync_running = True
        def current():
            return (privacy_epoch == self.privacy.epoch and not self.privacy.blocked("sync")
                    and not self.stop_event.is_set() and generation == self._account_generation
                    and token == self.cfg.data.anilist_access_token.strip())
        def run():
            result = {}
            try:
                with self._anilist_sync_lock:
                    if not current():
                        return
                    client = AniListClient(access_token=token)
                    try:
                        result = editor.sync(client, current, self.stop_event.wait)
                    finally:
                        client._session.close()
                if current() and result.get("done"):
                    self.refresh_library()
            except Exception:
                result = {"error": "Library synchronization is unavailable; pending changes are retained."}
            finally:
                with self._anilist_status_lock:
                    self._library_sync_running = False
                self.bridge.library_batch.emit(dict(result, account=account, generation=generation))
        threading.Thread(target=run, daemon=True, name="library-batch-sync").start()

    def change_library_status(self, entry, status, episode_edit=None):
        from .media_identity import media_id
        identity = media_id(entry)
        account = self._active_account
        token = self.cfg.data.anilist_access_token.strip()
        log = self.watchlog
        payload = {"account": account, "media_id": identity, "status": status, "entry": dict(entry),
                   "_privacy_epoch": self.privacy.epoch}
        if episode_edit:payload["episode_edit"] = episode_edit
        if self.privacy.blocked("sync"):
            self.bridge.library_changed.emit(dict(payload, error="Incognito pauses library synchronization."))
            return
        privacy_epoch = self.privacy.epoch
        if not token or not account or not identity:
            self.bridge.library_changed.emit(dict(payload, error="Connect this AniList account in Settings to edit its library."))
            return
        with self._anilist_status_lock:
            pending = getattr(self, "_library_edits", set())
            self._library_edits = pending
            key = (account.casefold(), identity)
            if key in pending:
                return
            pending.add(key)
        self.bridge.library_changed.emit(dict(payload, loading=True))
        def run():
            client = AniListClient(access_token=token)
            result = {}
            try:
                with self._anilist_sync_lock:
                    if (token != self.cfg.data.anilist_access_token.strip() or self.stop_event.is_set()
                            or account != self._active_account or privacy_epoch != self.privacy.epoch):
                        raise AniListError("Library change cancelled: account connection changed.")
                    target_status = status
                    if episode_edit:
                        prior_edit = log.progress_edit(identity)
                        result["result"] = client.change_episode_progress(identity, episode_edit["episode"],
                            episode_edit["watched"], account, episode_edit.get("restore"))
                        confirmed = result["result"]
                        if privacy_epoch != self.privacy.epoch:
                            raise AniListError("Privacy state changed; refresh AniList to reconcile the earlier request.")
                        target_status = confirmed["status"]
                        restore = episode_edit.get("restore")
                        log.set_progress_edit(identity, restore.get("local") if restore else
                                              {"at": time.time(), "progress": confirmed["progress"]})
                        if not restore:
                            result["undo"] = {"previous": confirmed["previous"],
                                              "expected": {"progress": confirmed["progress"], "status": target_status},
                                              "local": prior_edit}
                    else:
                        result["result"] = client.change_list_status(identity, status, account)
                    if privacy_epoch != self.privacy.epoch:
                        raise AniListError("Privacy state changed; refresh AniList to reconcile the earlier request.")
                    from .anime_sync import AnimeSyncQueue
                    AnimeSyncQueue(self.private_path, account).cancel(identity)
                    sections = log.anilist_sections()
                    saved = next((e for rows in sections.values() for e in rows if media_id(e) == identity), entry)
                    sections = {label: [e for e in rows if media_id(e) != identity] for label, rows in sections.items()}
                    if target_status != "REMOVE":
                        label = {"CURRENT": "Watching", "REPEATING": "Watching", "PLANNING": "Planning",
                                 "COMPLETED": "Completed", "PAUSED": "Paused", "DROPPED": "Dropped"}[target_status]
                        sections.setdefault(label, []).append(dict(saved, status=target_status, progress=result["result"].get("progress", saved.get("progress", 0))))
                    log.set_anilist_sections(sections)
            except Exception as exc:
                result["error"] = str(exc)
            finally:
                client._session.close()
                with self._anilist_status_lock:
                    self._library_edits.discard(key)
                self.bridge.library_changed.emit(dict(payload, loading=False, **result))
        threading.Thread(target=run, daemon=True).start()

    @staticmethod
    def _current_season(when=None):
        """Return (season_name, year) for a date, AniList season-style."""
        from datetime import date

        when = when or date.today()
        month = when.month
        if month in (1, 2, 3):
            season = "WINTER"
        elif month in (4, 5, 6):
            season = "SPRING"
        elif month in (7, 8, 9):
            season = "SUMMER"
        else:
            season = "FALL"
        return season, when.year

    def refresh_calendar(self, username=None):
        """Fetch the current season's catalogue + the user's library markers.

        Runs in a background thread. Emits ``calendar_loaded`` with
        ``{"username", "season", "entries", "message"}``; each entry carries
        ``in_library`` / ``library_status`` so the UI can mark titles the user
        already follows.
        """
        import threading

        username = username or self._active_account or (self.cfg.data.anilist_username or "").strip()
        season, year = self._current_season()
        generation = self._account_generation

        def _run():
            try:
                seasonal = self.anilist.fetch_seasonal(season, year)
                library = self.anilist.fetch_user_list(username) if username else []
            except Exception as exc:  # noqa: BLE001 - report and stop
                self.bridge.log.emit(f"Calendar fetch failed: {exc}")
                self.bridge.calendar_loaded.emit(
                    {"username": username, "generation": generation, "season": f"{season} {year}", "entries": [], "message": f"Fetch failed: {exc}"}
                )
                return
            entries = self._build_calendar_entries(seasonal, library)
            self.bridge.calendar_loaded.emit(
                {"username": username, "generation": generation, "season": f"{season} {year}", "entries": entries, "message": ""}
            )

        threading.Thread(target=_run, daemon=True).start()

    @staticmethod
    def _build_calendar_entries(seasonal, library):
        """Build flat calendar entries, marking which the user already follows."""
        status_map = {}
        for item in library or []:
            media = item.get("media")
            if media is not None:
                status_map[media.id] = (item.get("status") or "").upper()
        entries = []
        for media in seasonal or []:
            status = status_map.get(media.id)
            entries.append(
                {
                    "title": media.display_title(),
                    "url": media.site_url,
                    "aliases": [media.title_english, media.title_romaji, media.title_native],
                    "title_english": media.title_english,
                    "cover": media.cover_extra_large or media.cover_large,
                    "anilist_id": media.id,
                    "mal_id": media.mal_id,
                    "episodes": media.episodes,
                    "mean_score": media.mean_score,
                    "genres": list(media.genres),
                    "season": media.season,
                    "season_year": media.season_year,
                    "start_date": media.start_date, "format": media.format, "banner_url": media.banner_url,
                    "next_airing_at": media.next_airing_at,
                    "next_airing_episode": media.next_airing_episode,
                    "in_library": status is not None,
                    "library_status": status or "",
                    "keywords": " ".join(
                        [media.display_title()]
                        + list(media.genres)
                        + ([str(media.mean_score)] if media.mean_score else [])
                        + ([media.season] if media.season else [])
                    ).lower(),
                }
            )
        # Soonest-to-air first; unannounced (None) entries trail behind.
        entries.sort(key=lambda e: (e["next_airing_at"] is None, e["next_airing_at"] or 0))
        return entries

    @staticmethod
    def _build_library_sections(entries):
        """Group fetched list entries into the five Library sections."""
        sections = {"Watching": [], "Planning": [], "Completed": [], "Paused": [], "Dropped": []}
        for item in entries or []:
            media = item.get("media")
            if media is None:
                continue
            status = (item.get("status") or "").upper()
            progress = max(int(item.get("progress") or 0), 0)
            entry = {
                "title": media.display_title(),
                "aliases": [media.title_english, media.title_romaji, media.title_native],
                "title_english": media.title_english,
                "created_at": item.get("created_at") or 0,
                "updated_at": item.get("updated_at") or 0,
                "repeat": item.get("repeat") or 0, "format": media.format, "source": media.source,
                "season_year": media.season_year,
                "start_date": media.start_date, "banner_url": media.banner_url,
                "url": media.site_url,
                "cover": media.cover_extra_large or media.cover_large,
                "anilist_id": media.id,
                "mal_id": media.mal_id,
                "status": status,
                "progress": progress,
                "score": item.get("score") or 0,
                "episodes": media.episodes,
                "duration": media.duration,
                "season": media.season,
                "studios": list(media.studios),
                "media_status": media.media_status,
                "tags": list(media.tags),
                "is_adult": media.is_adult_content(),
                "mean_score": media.mean_score,
                "genres": list(media.genres),
                "next_airing_at": media.next_airing_at,
                "next_airing_episode": media.next_airing_episode,
                "keywords": " ".join(
                    [media.display_title()]
                    + list(media.genres)
                    + ([str(media.mean_score)] if media.mean_score else [])
                ).lower(),
            }
            if status in ("CURRENT", "REPEATING", "WATCHING"):
                sections["Watching"].append(entry)
            elif status == "PLANNING":
                sections["Planning"].append(entry)
            elif status == "COMPLETED":
                sections["Completed"].append(entry)
            elif status == "PAUSED":
                sections["Paused"].append(entry)
            elif status == "DROPPED":
                sections["Dropped"].append(entry)
        return sections

    @staticmethod
    def _categorize_list_entry(item, media, records, sections):
        """Split one fetched list entry into (records, sections) by its status."""
        status = (item.get("status") or "").upper()
        progress = max(int(item.get("progress") or 0), 0)
        section_entry = {
            "title": media.display_title(),
            "aliases": [media.title_english, media.title_romaji, media.title_native],
            "title_english": media.title_english,
            "created_at": item.get("created_at") or 0,
            "updated_at": item.get("updated_at") or 0,
            "repeat": item.get("repeat") or 0, "format": media.format, "source": media.source,
            "season_year": media.season_year,
            "start_date": media.start_date, "banner_url": media.banner_url,
            "url": media.site_url,
            "cover": media.cover_extra_large or media.cover_large,
            "status": status,
            "progress": progress,
            "episodes": media.episodes,
            "duration": media.duration,
            "season": media.season,
            "studios": list(media.studios),
            "media_status": media.media_status,
            "tags": list(media.tags),
            "is_adult": media.is_adult_content(),
            "seconds": progress * (media.duration or 24) * 60,
            "media_id": media.id,
            "mal_id": media.mal_id,
            "genres": list(media.genres),
            "mean_score": media.mean_score,
            "next_airing_at": media.next_airing_at,
            "next_airing_episode": media.next_airing_episode,
        }
        if status in ("CURRENT", "REPEATING", "WATCHING"):
            sections["Watching"].append(section_entry)
        elif status == "PLANNING":
            sections["Planning"].append(section_entry)
        elif status == "COMPLETED":
            sections["Completed"].append(section_entry)
        if status in ("CURRENT", "COMPLETED", "REPEATING", "PAUSED", "DROPPED") and progress > 0:
            records.append(
                {
                    "title": media.display_title(),
                    "episode": progress,
                    "aliases": [media.title_english, media.title_romaji, media.title_native],
                    "title_english": media.title_english,
                    "season_year": media.season_year,
                    "start_date": media.start_date, "format": media.format, "banner_url": media.banner_url,
                    "episodes": media.episodes,
                    "website": "AniList",
                    "url": media.site_url,
                    "cover": media.cover_extra_large or media.cover_large,
                    "seconds": progress * (media.duration or 24) * 60,
                    "media_id": media.id,
                }
            )
        return records, sections

    def _ui_payload(self):
        detection = self._current.detection
        media = self._current.media
        video = detection.video or VideoState()
        title = (media.display_title() if media else None) or detection.cleaned_title or detection.raw_title
        return {
            "_account_generation": self._account_generation,
            "_privacy_epoch": self.privacy.epoch,
            "title": title,
            "detected_title": detection.cleaned_title or detection.raw_title,
            "anilist_id": media.id if media else None,
            "mal_id": getattr(media, "mal_id", None),
            "episode_title": detection.episode_title,
            "aliases": [media.title_english, media.title_romaji, media.title_native] if media else [],
            "title_english": media.title_english if media else "",
            "banner_url": getattr(media, "banner_url", "") if media else "",
            "episode": detection.episode,
            "episodes_total": media.episodes if media else None,
            "media_status": media.media_status if media else "",
            "season": media.season if media else "",
            "season_year": media.season_year if media else None,
            "start_date": getattr(media, "start_date", {}),
            "format": getattr(media, "format", ""),
            "next_airing_at": media.next_airing_at if media else None,
            "next_airing_episode": media.next_airing_episode if media else None,
            "website": detection.website,
            "url": detection.url,
            "current_time": video.current_time,
            "duration": video.duration,
            "playback_rate": video.playback_rate,
            "seeking": video.seeking,
            "is_adult": bool(media and media.is_adult_content()),
            "paused": video.paused,
            "cover_url": media.cover_extra_large or media.cover_large if media else "",
            "cover_extra_url": media.cover_extra_large if media else "",
            "anilist_url": media.site_url if media else "",
            "anilist_title": title,
            "match_confidence": self._current.confidence,
            "session_start": self._current.session_start,
        }

    def _preferred_cover(self, media):
        if not media:
            return None
        entry = {"title": media.display_title(), "media_id": media.id,
                 "mal_id": getattr(media, "mal_id", None),
                 "title_english": media.title_english,
                  "aliases": [media.title_english, media.title_romaji, media.title_native],
                  "season_year": media.season_year, "episodes": media.episodes,
                  "start_date": getattr(media, "start_date", {}), "format": getattr(media, "format", ""),
                  "banner_url": getattr(media, "banner_url", ""),
                  "cover": media.cover_extra_large or media.cover_large}
        return self.artwork.enrich(entry, priority=0).get("cover") or None

    # -------------------------------------------------------------- discord
    def _connect_discord(self):
        app_id = self.cfg.data.discord_application_id.strip()
        if not app_id:
            raise ValueError(
                "No Discord Application ID configured - set it in the app "
                "(Controls) or in config.json"
            )
        if self.discord.is_connected:
            return
        self.discord.connect(app_id)
        last = self._last_sent
        if last:
            last.pop("discord", None)
        self.bridge.log.emit("Connected to Discord Rich Presence")

    def _sync_presence(self):
        session = self._current
        if session is None:
            return
        detection, media = session.detection, session.media
        video = detection.video or VideoState()

        if video.paused and not self.cfg.data.show_paused_presence:
            self._clear_rpc()
            return
        if not self.cfg.data.rpc_enabled:
            return

        if self.cfg.data.hide_adult_content and media is not None and media.is_adult_content():
            # 18+/ecchi content never appears on the Discord status when the
            # setting is on; the local dashboard still records and shows it.
            self._clear_rpc()
            return

        from .presence import build_presence
        with self._history_lock:
            if self._current is not session:
                return
            data = self._ui_payload()
            data.update(self.presence_context(data))
        data["cover_url"] = self._preferred_cover(media)
        payload = build_presence(data, self.cfg.data)
        self._update_rpc(payload["details"], payload["state"], payload["large_image"], payload["large_text"],
                         payload["start"], payload["end"], payload["buttons"], payload)

    def presence_context(self, data):
        """Use the active list for rewatch status and episode spoiler protection."""
        from .playback import episode_number
        from .media_identity import media_id
        identity = media_id(data)
        if not identity:
            return {}
        with self._history_lock:
            entry = next((e for rows in self.watchlog.anilist_sections().values()
                          for e in rows if media_id(e) == identity), {})
        return {"progress": episode_number(entry.get("progress")), "rewatching": entry.get("status") == "REPEATING"}

    def now_playing(self):
        """Snapshot of the current presence for the public share page.

        Read by the localhost bridge's ``/now.json`` handler from a different
        thread, so it only reads immutable state and never mutates anything.
        Privacy mode blanks the page entirely (idle); hiding adult content
        keeps playback visible but withholds the title/cover.
        """
        base = {
            "app": "AniPresence",
            "version": __version__,
            "active": False,
            "private": bool(self.cfg.data.privacy_mode),
            "updated": int(time.time()),
        }
        if self.cfg.data.privacy_mode or self._manual or self.privacy.blocked("cloud"):
            base["private"] = True
            return base
        session = self._current
        if session is None:
            return base
        detection, media = session.detection, session.media
        video = detection.video or VideoState()
        title = (
            (media.display_title() if media else None)
            or detection.cleaned_title
            or detection.raw_title
        )
        cover = self._preferred_cover(media)
        hidden = (
            bool(self.cfg.data.hide_adult_content)
            and media is not None
            and media.is_adult_content()
        )
        base.update(
            {
                "active": True,
                "title": title or "",
                "url": detection.url or "",
                "site": detection.website or "",
                "episode": detection.episode or None,
                "episodes": media.episodes if media else None,
                "cover": cover or "",
                "status": "paused" if video.paused else "playing",
                "position": max(0.0, video.current_time),
                "duration": video.duration or 0,
                "media_url": media.site_url if media else "",
                "hidden": hidden,
            }
        )
        if hidden:
            base["title"] = ""
            base["cover"] = ""
            base["url"] = ""
            base["media_url"] = ""
        from .spoilers import level_for
        if level_for(self.cfg.data, self._active_account) == "strict":
            base.update(episode=None, episodes=None, position=0, duration=0, cover="", url="")
        return base

    def _update_rpc(self, details, state, cover, title, start, end, buttons, payload):
        """Push a presence change through every configured broadcast channel.

        ``rpc_broadcast`` picks the target(s): the official Discord pipe, the
        local Vencord plugin bridge, or both. A failure on one channel never
        blocks the other.
        """
        connection = self.presence_connection
        binding = self._account_generation, self.privacy.epoch
        for channel in selected(self.cfg.data):
            if not self._presence_current(binding, channel):
                return
            if channel == "discord" and not valid_id(self.cfg.data.discord_application_id.strip()):
                continue
            if not connection.ready(channel) or not self._should_send(payload, channel):
                continue
            try:
                if channel == "discord":
                    self._send_rpc(details, state, cover, title, start, end, buttons)
                elif not self._send_vencord(payload, details):
                    raise ConnectionError("No Vencord acknowledgement")
                if not self._presence_current(binding, channel):
                    return
                connection.record(channel, True, "send")
                self._last_sent = {**(self._last_sent or {}), channel: {
                    "sig": self._signature(payload), "end": payload.get("end"), "at": time.time()}}
            except Exception as exc:
                connection.failed(channel, exc)
        connection.publish()

    def _send_vencord(self, payload, details):
        """Push an activity through the local Vencord plugin bridge.

        The plugin dispatches ``LOCAL_ACTIVITY_UPDATE`` on its side (the client
        mod accepts it regardless of Discord's app verification), which is what
        makes the presence visible to other users. Returns True when the plugin
        acknowledged the POST.
        """
        if self.privacy.blocked("presence"):
            return False
        binding = self._account_generation, self.privacy.epoch
        now = int(time.time())
        # An explicit None clears paused playback timestamps. Only activities
        # without a start field (manual/idle) get a default elapsed timer.
        start = payload.get("start", payload.get("timestamps", {}).get("start", now))
        end = payload.get("end") or payload.get("timestamps", {}).get("end")
        timestamps = {k: v for k, v in {"start": start, "end": end}.items() if v is not None}
        vencord_activity = {
            "application_id": self.cfg.data.discord_application_id,
            "name": "Anime",
            "type": 3,
            "details": details[:128],
            "state": payload.get("state") or "",
            "timestamps": timestamps or None,
            "assets": {
                "large_image": payload.get("large_image"),
                "large_text": payload.get("large_text"),
            },
            "buttons": payload.get("buttons"),
            "metadata": {"button_urls": [b.get("url") for b in (payload.get("buttons") or [])]},
            "flags": 1,
            "status_display_type": 2,
        }
        activity = {k: v for k, v in vencord_activity.items() if v is not None}
        return self.vencord.send(activity, self._signature(payload),
                                 current=lambda: self._presence_current(binding, "vencord"))

    def _presence_current(self, binding, channel):
        return (binding == (self._account_generation, self.privacy.epoch)
                and not self.privacy.blocked("presence") and self.cfg.data.rpc_enabled
                and channel in selected(self.cfg.data) and not self.presence_connection.request.is_set())

    def _send_rpc(self, details, state, cover, title, start, end, buttons, activity_type=ActivityType.WATCHING):
        """Push an activity through the official RPC pipe (owner-only unless the
        application is verified). WATCHING so the status reads "Watching ..."
        instead of the default "Playing ..."."""
        if self.privacy.blocked("presence"):
            return
        binding = self._account_generation, self.privacy.epoch
        if not self.discord.is_connected:
            self._connect_discord()
        payload = {
            "details": details,
            "state": state,
            "large_image": cover,
            "large_text": title[:128],
            "start": start,
            "end": end,
            "buttons": buttons,
        }
        kwargs = {k: v for k, v in payload.items() if v is not None}
        self.discord.update(
            current=lambda: self._presence_current(binding, "discord"),
            activity_type=activity_type,
            status_display_type=StatusDisplayType.DETAILS,
            **kwargs,
        )

    @staticmethod
    def _signature(payload):
        stable = {k: payload[k] for k in ("details", "state", "buttons", "large_image")}
        stable['timed'] = payload.get('start') is not None or payload.get('end') is not None
        return json.dumps(stable, sort_keys=True, default=str)

    def _should_send(self, payload, channel="discord"):
        """Throttle: send only on meaningful change or drift."""
        now = time.time()
        last = (self._last_sent or {}).get(channel)
        if last is None:
            return True
        if self._signature(payload) != last["sig"]:
            return True
        if (payload.get("end") is None) != (last.get("end") is None):
            return True
        if payload.get("end") and last.get("end"):
            if abs(payload["end"] - last["end"]) >= 15:
                return True
        if now - last["at"] > 20:
            return True
        return False

    def _clear_rpc(self):
        if self.cfg.data.rpc_broadcast in ("discord", "both"):
            try:
                self.discord.clear()
            except Exception:  # noqa: BLE001
                pass
        if self.cfg.data.rpc_broadcast in ("vencord", "both"):
            try:
                self.vencord.clear()
            except Exception:  # noqa: BLE001
                pass
        self._last_sent = None

    def clear_rpc(self):
        """Public entry point for the UI 'Clear RPC' button."""
        self._clear_rpc()

    @history_locked
    def set_incognito(self, enabled, rules=None, duration="manual", minutes=30):
        """Split measurements at the boundary; never flush private time after exit."""
        profile = self.privacy.profile()
        for key in list(self._watch_accum):
            self._flush_watch(key)
        if self._current and (self.privacy.blocked("sync") or enabled and (rules or profile["rules"]).get("sync", True)):
            self._private_sync_keys.add(self._current.key)
        self.privacy.configure(enabled, rules if rules is not None else profile.get("rules"), duration, minutes)
        self.extension_developer.cancel()
        self.extension_updates.cancel()
        self.integrations.invalidate_snapshots()
        self._last_sent = None
        if self.privacy.blocked("detection"):
            self._privacy_resume_guard = True
        self._watch_accum.clear(); self._watch_progress.clear(); self._watch_meta.clear()
        self._last_recent_key = None
        self._diagnostic = {"stage": "waiting"}
        self.overlay.publish({}, self._account_generation)
        if self.privacy.blocked("presence"):
            self._clear_rpc()
        self.bridge.privacy_changed.emit()

    def reconnect_discord(self):
        """The UI only queues work. Reconnect and rebuild fresh activity on the worker."""
        self.presence_connection.request.set()

    def discord_connection(self):
        return self.presence_connection.snapshot()

    # ------------------------------------------------------------ ui status
    def _set_chrome_status(self, connected, text):
        key = (connected, text)
        if key != self._last_chrome_state:
            self._last_chrome_state = key
            self.bridge.chrome_status.emit(text, connected)

    def _set_discord_status(self, connected, text):
        if text is None:
            text = "Connected" if connected else "Disconnected"
        key = (connected, text)
        if key != self._last_discord_state:
            self._last_discord_state = key
            self.bridge.discord_status.emit(text, connected)

    def request_stop(self):
        self.stop_event.set()
        self.extension_updates.close()
        self.skip_service.close()
        self.artwork.close()


def _to_video_state(raw):
    """Convert the JS video dict into a VideoState dataclass."""
    if not raw:
        return VideoState()
    return VideoState(
        has_video=bool(raw.get("hasVideo")),
        current_time=float(raw.get("currentTime") or 0.0),
        duration=float(raw.get("duration") or 0.0),
        paused=bool(raw.get("paused", True)),
        ended=bool(raw.get("ended")),
        ready_state=int(raw.get("readyState") or 0),
        src=str(raw.get("src") or ""),
        playback_rate=float(raw.get("playbackRate") or 1),
        seeking=bool(raw.get("seeking")),
        seek_generation=int(raw.get("seekGeneration") or 0),
        sampled_at=float(raw["sampledAt"]) if type(raw.get("sampledAt")) in (float, int) else None,
    )
