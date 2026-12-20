"""Resumable titles reconciled with per-episode local playback for Cinema."""
from ..core.media_identity import MediaIdentity


class ContinueWatching:
    def __init__(self):
        self.entries = []
        self._history = None

    def refresh(self, controller):
        history = controller.watchlog.history(controller.recent.items(), copy_result=False)
        # WatchLog replaces this snapshot when the log or recent entries change.
        if history is self._history:
            return False
        titles = controller.watchlog.continue_list(None)
        resolver = MediaIdentity([*titles, *history])
        local = {}
        for entry in sorted(history, key=lambda e: e.get("last_watched") or 0, reverse=True):
            if entry.get("history_source") == "Local" and entry.get("url"):
                local.setdefault(resolver.key(entry), entry)
        entries = []
        for entry in titles:
            measured = local.get(resolver.key(entry))
            if measured:
                entry = dict(entry, **{k: v for k, v in measured.items() if v is not None})
            entries.append(entry)
        entries.sort(key=lambda e: e.get("last_watched") or 0, reverse=True)
        self.entries = entries[:6]
        self._history = history
        return True
