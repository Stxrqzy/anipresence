"""Typed configuration with JSON persistence.

The config file lives in the OS app-data directory (%APPDATA%\\AniPresence on
Windows) so it survives updates and doesn't pollute the source tree. A
--config CLI flag can point at an explicit file instead.
"""
import json
import os
import re
import threading
import tempfile
import copy
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from .credentials import SECRET_FIELDS, CredentialError, seal, unseal, system_protector, remember_credentials

APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "AniPresence"
DISPLAY_RANGES = {"day_start": range(1440), "night_start": range(1440),
                  "interface_radius": range(-1, 20), "panel_opacity": range(-1, 101),
                  "text_scale": range(90, 121, 5)}

_URL_RE = re.compile(r"https?://[^\s'\"]+", re.IGNORECASE)


def redact_urls(text):
    """Replace each URL in *text* with a neutral placeholder."""
    return _URL_RE.sub("[url]", text)


@dataclass
class Config:
    """User-facing knobs. Field names are used as JSON keys."""
    discord_application_id: str = ""
    chrome_debugging_port: int = 9222
    poll_interval_seconds: float = 5.0
    remote_debugging_fallback: bool = False
    chrome_auto_launch: bool = False
    browser: str = "chrome"
    chrome_path: str = ""
    anilist_cache_ttl_days: int = 7
    tmdb_credential: str = field(default="", repr=False)
    cover_source: str = "tmdb"       # tmdb, anilist or mal
    mal_client_id: str = ""
    mal_sessions: dict = field(default_factory=dict, repr=False)
    # Older releases wrote overview_title_logo=False even for untouched profiles.
    banner_title_logo: bool = True
    show_paused_presence: bool = True
    presence_episode_names: bool = True
    presence_airing_dates: bool = True
    presence_cover_art: bool = True
    presence_paused_label: bool = True
    presence_design: dict = field(default_factory=dict)
    franchise_orders: dict = field(default_factory=dict)
    recent_account_version: int = 0
    airing_preferences: dict = field(default_factory=dict)
    airing_notified: dict = field(default_factory=dict)
    rpc_enabled: bool = True
    rpc_broadcast: str = "discord"    # "discord" | "vencord" | "both"
    detection_enabled: bool = True
    mpv_enabled: bool = False
    vlc_enabled: bool = False
    vlc_password: str = field(default="", repr=False)
    browser_overlay_enabled: bool = False
    browser_overlay_exclusions: list = field(default_factory=list)
    browser_overlay_styles: dict = field(default_factory=dict)
    aniskip_enabled: bool = False
    automatic_skipping: bool = False
    skip_exclusions: list = field(default_factory=list)
    hide_when_no_video: bool = True
    min_match_score: float = 60.0
    theme: str = "dark"
    day_start: int = 420
    night_start: int = 1140
    text_scale: int = 100
    interface_radius: int = -1
    panel_opacity: int = -1
    artwork_theme: str = "Midnight Violet"
    custom_themes: dict = field(default_factory=dict)
    font_family: str = "Figtree"
    font_path: str = ""
    streaming_site: str = "ani.pm"
    streaming_search_url: str = ""
    navigation_version: int = 3
    ui_layout: str = "cinema"       # Compatibility key for older backups.
    sidebar_hidden: bool = False
    navigation_layout: str = "sidebar"
    sidebar_mode: str = "automatic"
    sidebar_order: list = field(default_factory=list)
    sidebar_hidden_pages: list = field(default_factory=list)
    performance_profile: str = "balanced"
    tv_mode: bool = False
    controller_navigation: bool = False
    dashboard_order: list = field(default_factory=lambda: ["hero", "watching", "recommendations", "trending"])
    dashboard_hidden: list = field(default_factory=list)
    dashboard_layouts: dict = field(default_factory=dict)
    banner_preferences: dict = field(default_factory=dict)
    animation_speed: int = 100
    resume_position: bool = True
    next_episode_prompt: bool = True
    dashboard_migrated: bool = False
    spoiler_protection: bool = False
    spoiler_synopsis: bool = True
    spoiler_episode_titles: bool = True
    spoiler_episode_images: bool = True
    spoiler_episode_descriptions: bool = True
    spoiler_profiles: dict = field(default_factory=dict)
    mini_companion: dict = field(default_factory=dict)
    hotkey_bookmark: str = "Ctrl+Alt+M"
    taste_profiles: dict = field(default_factory=dict)
    gemini_keys: dict = field(default_factory=dict, repr=False)
    recommendation_settings: dict = field(default_factory=dict)
    companion_url: str = "https://anipresence-companion.tnahexy.workers.dev"
    companion_sessions: dict = field(default_factory=dict, repr=False)
    glass_effects: bool = True
    smooth_animations: bool = True
    accent: str = "#7c5cff"
    auto_accent: bool = True     # sample the accent from the current cover art
    compact: bool = False
    minimize_to_tray: bool = True
    start_windows: bool = False
    privacy_mode: bool = False
    incognito_profiles: dict = field(default_factory=dict)
    hotkey_incognito: str = "Ctrl+Alt+I"
    touch_mode: str = "automatic"
    shortcuts: dict = field(default_factory=dict)
    idle_presence: bool = False
    mica_backdrop: bool = True
    cinematic_backdrop: bool = True
    cinematic_style: str = "frosted"     # "frosted" | "gradient" backdrop render
    window_geometry: str = ""        # "x,y,width,height" of the last visible spot
    window_maximized: bool = False
    current_tab: int = 0
    overrides: dict = field(default_factory=dict)
    extension_enabled: bool = True
    extension_port: int = 8793
    extension_token: str = field(default="", repr=False)
    anilist_username: str = ""
    anilist_accounts: list = field(default_factory=list)
    anilist_sessions: dict = field(default_factory=dict, repr=False)
    anilist_sync_enabled: bool = False
    anilist_access_token: str = field(default="", repr=False)
    anilist_client_id: str = ""
    anilist_client_secret: str = field(default="", repr=False)
    anilist_sync_account: str = ""
    anilist_last_sync: float = 0.0
    custom_sites: list = field(default_factory=list)   # Pending legacy import only.
    hide_adult_content: bool = True
    update_feed_url: str = "https://api.github.com/repos/Stxrqzy/anipresence/releases/latest"
    auto_check_updates: bool = True
    onboarding_complete: bool = False
    hotkey_toggle: str = "Ctrl+Alt+A"        # show/hide the window
    hotkey_pause: str = "Ctrl+Alt+P"         # pause/resume auto-detection
    hotkey_clear: str = "Ctrl+Alt+X"         # clear the presence
    hotkey_next: str = "Ctrl+Alt+N"          # bump to the next episode


class ConfigManager:
    """Load/save the :class:`Config` dataclass as JSON, thread-safely."""

    def __init__(self, path=None):
        self._lock = threading.RLock()
        self.path = Path(path) if path else (APP_DIR / "config.json")
        from .core.migrations.startup import prepare_preferences
        prepare_preferences(self.path)
        self.data = Config()
        self._protector = system_protector()
        self.credential_error = ""
        self.load()
        remember_credentials(self.data)

    def load(self):
        """Read config from disk; silently ignore corrupt/missing files."""
        if not self.path.exists():
            return
        try:
            original = self.path.read_bytes()
            raw = json.loads(original.decode("utf-8"))
            if not isinstance(raw, dict):
                return
            # MAL sessions have never had a plaintext format. A config import
            # cannot create an account link or enable automatic writes.
            raw.pop("mal_sessions", None)
            if "protected_credentials" in raw:
                try:
                    secrets = unseal(raw["protected_credentials"], self._protector)
                    raw.update(secrets)
                except CredentialError as exc:
                    self.credential_error = str(exc)
                    # Never treat plaintext fields beside an envelope as a fallback.
                    raw.update(SECRET_FIELDS)
            valid = {f.name: raw[f.name] for f in fields(Config) if f.name in raw}
            self.data = Config(**valid)
        except (json.JSONDecodeError, TypeError, ValueError):
            return
        self.data.ui_layout = "cinema"
        for field_name, choices in DISPLAY_RANGES.items():
            value = getattr(self.data, field_name)
            if type(value) is not int or value not in choices:
                setattr(self.data, field_name, getattr(Config, field_name))
        if self.data.day_start == self.data.night_start:
            self.data.day_start, self.data.night_start = Config.day_start, Config.night_start
        if self.data.cover_source not in ("tmdb", "anilist", "mal"):
            self.data.cover_source = "tmdb"
        if raw.get("navigation_version", 1) < 2:
            if self.data.current_tab >= 1:
                self.data.current_tab += 1
        if raw.get("navigation_version", 1) < 3:
            if self.data.current_tab == 7:
                self.data.current_tab = 0
            self.data.navigation_version = 3
        if "artwork_theme" not in raw:
            self.data.artwork_theme = {
                "#34d399": "Spring Bloom", "#fb923c": "Summer Sunset", "#f87171": "Autumn Ember",
                "#38bdf8": "Winter Frost", "#f472b6": "Cherry Blossom", "#22d3ee": "Ocean Depths",
                "#a3e635": "Forest Dew",
            }.get(self.data.accent.lower(), "Midnight Violet")
        # Pre-wizard configs (no onboarding key) are treated as already done so
        # upgrading users never see the first-run wizard.
        if "onboarding_complete" not in raw:
            self.data.onboarding_complete = True
        if "auto_check_updates" not in raw and not self.data.update_feed_url:
            self.data.update_feed_url = Config().update_feed_url
        migrate_feed = self.data.update_feed_url == "https://api.github.com/repos/Stxrqzy/anipresence-releases/releases/latest"
        if migrate_feed:
            self.data.update_feed_url = Config().update_feed_url
        # Migrate the pre-account single-username config: it becomes one account.
        if not self.data.anilist_accounts and self.data.anilist_username.strip():
            self.data.anilist_accounts = [self.data.anilist_username.strip()]
        if self.data.anilist_access_token and self.data.anilist_sync_account:
            self.data.anilist_sessions.setdefault(self.data.anilist_sync_account.casefold(),
                                                 self.data.anilist_access_token)
            if self.data.anilist_username.casefold() != self.data.anilist_sync_account.casefold():
                self.data.anilist_access_token = self.data.anilist_sessions.get(self.data.anilist_username.casefold(), "")
                self.data.anilist_sync_account = self.data.anilist_username if self.data.anilist_access_token else ""
        if (self._protector and "protected_credentials" not in raw
                and any(raw.get(key) for key in SECRET_FIELDS)):
            # Atomic replacement: failed encryption/write leaves the original intact.
            try:
                self.save()
            except (OSError, CredentialError):
                self.credential_error = "Credential migration could not be saved; the original configuration is retained."
        elif (migrate_feed or raw.get("ui_layout") != "cinema") and not self.credential_error:
            # A normal launch may never change any settings. Persist the new
            # default now, without reserializing credentials or unrelated fields.
            from anipresence_sdk.packages import atomic_write
            persisted = json.loads(original)
            persisted["ui_layout"] = "cinema"
            if migrate_feed:
                persisted["update_feed_url"] = self.data.update_feed_url
            if self.path.read_bytes() == original:
                atomic_write(self.path, json.dumps(persisted, indent=2).encode("utf-8"))

    def save(self):
        with self._lock:
            if self.credential_error:
                raise CredentialError(self.credential_error)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            snapshot = asdict(self.data)
            if not self._protector and snapshot["gemini_keys"]:
                raise CredentialError("Protected credential storage is required for Gemini.")
            if not self._protector and snapshot["mal_sessions"]:
                raise CredentialError("MyAnimeList login requires Windows credential protection.")
            if self._protector:
                secrets = {key: snapshot.pop(key) for key in SECRET_FIELDS}
                snapshot["protected_credentials"] = seal(secrets, self._protector)
            encoded = json.dumps(snapshot, indent=2)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                                 prefix=self.path.name+".", suffix=".tmp", delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(encoded)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, self.path)
            finally:
                if temporary:
                    temporary.unlink(missing_ok=True)

    def set(self, **kwargs):
        """Update one or more fields and persist only if something changed."""
        with self._lock:
            if "ui_layout" in kwargs:
                kwargs["ui_layout"] = "cinema"
            valid = {f.name for f in fields(Config)}
            previous = {}
            for key, value in kwargs.items():
                if key in valid and getattr(self.data, key) != value:
                    previous[key] = getattr(self.data, key)
                    setattr(self.data, key, copy.deepcopy(value))
            if previous:
                remember_credentials(self.data)
                try:
                    self.save()
                except Exception:
                    for key, value in previous.items():
                        setattr(self.data, key, value)
                    raise
