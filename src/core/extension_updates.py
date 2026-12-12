"""One cancellable background extension-update job; no extra playback poller."""
import threading
import time

from ..browser.sites import BRIDGE_VERSION


class ExtensionUpdateService:
    INTERVAL = 6*3600

    def __init__(self, path, *, manager_factory=None, clock=None):
        self.path = path
        self.factory = manager_factory
        self.clock = clock or time.monotonic
        self.lock = threading.RLock()
        self.worker = None
        self.cancel_event = threading.Event()
        self.closed = False
        self.scope = None
        self.next_check = 0
        self.result = None
        self.playback_active = False
        from .extension_registry import sources
        self.configured = manager_factory is not None or bool(sources())

    def cancel(self):
        with self.lock:
            self.cancel_event.set()
            self.next_check = 0

    def wake(self):
        self.cancel()

    def tick(self, account, scope, *, playback_active, blocked=False,
             app_version=None, bridge_version=BRIDGE_VERSION):
        """Called by the existing controller tick. Does not read the network/DB."""
        with self.lock:
            if self.closed or not self.configured:
                return
            self.playback_active = playback_active
            if scope != self.scope or blocked:
                self.cancel_event.set()
                self.next_check = 0
                self.scope = scope
            if blocked or self.worker and self.worker.is_alive() or self.clock() < self.next_check:
                return
            self.cancel_event = threading.Event()
            cancel = self.cancel_event
            self.next_check = self.clock()+60
            def work():
                from .extension_registry import Cancelled, checkpoint
                from .integrations import IntegrationManager
                from .. import __version__
                result, delay = None, 60
                try:
                    manager = (self.factory(account) if self.factory else
                               IntegrationManager(self.path, account, app_version or __version__, bridge_version))
                    preferences = manager.update_preferences()
                    if preferences["automatic"] and manager.remote:
                        saved = (manager.store.get("workspace", "extension_update_state") or {}).get("body", {})
                        remaining = (self.INTERVAL-(time.time()-saved.get("checked_at", 0))
                                     if saved.get("channel") == preferences["channel"] else 0)
                        if remaining > 0:
                            delay = min(remaining, self.INTERVAL)
                        else:
                            checked = False
                            for identity, source in manager.remote.sources.items():
                                checkpoint(cancel)
                                if source["channel"] == preferences["channel"]:
                                    manager.refresh_registry(identity, cancel)
                                    checked = True
                            checkpoint(cancel)
                            if not checked:
                                raise ValueError("No registry for this channel")
                            result = manager.update_all(cancel, defer=lambda: preferences["defer_playback"] and self.playback_active)
                            checkpoint(cancel)
                            # Keep operational status, never page/episode/account credentials.
                            manager.store.put("workspace", "extension_update_state",
                                {"checked_at": time.time(), "channel": preferences["channel"], "updated": len(result["updated"]),
                                 "review": len(result["review"]), "failed": len(result["failed"])})
                            delay = self.INTERVAL
                except Cancelled:
                    result = {"cancelled": True}
                    delay = 0
                except Exception:
                    result = {"error": "Extension update check failed; installed versions were preserved"}
                    delay = 1800
                finally:
                    with self.lock:
                        if not self.closed and self.scope == scope and not cancel.is_set():
                            self.result = result
                            self.next_check = self.clock()+delay
            self.worker = threading.Thread(target=work, name="extension-updates", daemon=True)
            self.worker.start()

    def close(self):
        with self.lock:
            self.closed = True
            self.cancel_event.set()
            worker = self.worker
        if worker and worker is not threading.current_thread():
            worker.join(timeout=1)
        # A blocked OS DNS/TLS operation may finish later. Its cancellation token
        # prevents package activation; it never owns Qt widgets or credentials.
