"""Qt bridge between the worker thread and the UI.

The controller runs inside a QThread and must not touch widgets directly. It
emits values through these signals; Qt marshals them onto the main thread where
the window updates itself.
"""
import logging

from PySide6.QtCore import QObject, Signal


class UiBridge(QObject):
    chrome_status = Signal(str, bool)     # (description, connected)
    discord_status = Signal(str, bool)    # (description, connected)
    detection = Signal(dict)              # payload or {"clear": True}
    recent = Signal(list)                 # recently-watched entries
    log = Signal(str)                     # one log line
    stats_imported = Signal(int, str)     # (title count, message) from AniList import
    activity_stats = Signal(dict)        # account, loading, message from feed refresh
    artwork_ready = Signal()            # cached TMDB artwork/episode metadata changed
    account_avatar = Signal(str, str)     # (username, avatar URL) — "" URL when none
    library_loaded = Signal(dict)         # {"username", "sections", "message"}
    library_changed = Signal(dict)        # account, media_id, status, loading, result/error
    library_batch = Signal(dict)          # account-bound durable bulk progress/results
    anilist_synced = Signal(dict)         # {"account", "titles", "message"} two-way sync result
    anilist_sync_status = Signal(dict)    # account, last_success, pending, error, activity
    anilist_login = Signal(dict)          # verified OAuth result (never logged)
    mal_status = Signal(dict)             # profile-bound results, never credentials
    update_status = Signal(dict)          # check/download result from background workers
    calendar_loaded = Signal(dict)         # {"username", "season", "entries", "message"}
    share_tunnel = Signal(str)             # public trycloudflare URL ("" = failed)
    match_pending = Signal(dict)           # low-confidence match candidates for the chooser
    open_media = Signal(dict)              # account-generation-bound overlay navigation
    privacy_changed = Signal()


class QtLogHandler(logging.Handler):
    """Sends log records to the UI log panel via the bridge."""

    def __init__(self, bridge, level=logging.INFO):
        super().__init__(level)
        self.bridge = bridge
        from ..logger import SafeFormatter
        fmt = SafeFormatter("%(levelname).1s %(name)s: %(message)s")
        self.setFormatter(fmt)

    def emit(self, record):
        try:
            self.bridge.log.emit(self.format(record))
        except Exception:  # noqa: BLE001 - never let logging break the app
            pass
