"""Lazy, account-bound Home modules sharing local workspace and catalogue services."""
import time
from PySide6.QtCore import QObject, Qt, QSize
from PySide6.QtWidgets import QFrame, QVBoxLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem

from .tasks import LatestTask
from .quick_search import SearchResultDelegate
from .overview_rows import PosterRow, RowControls, RowSkeleton
from ..core.dashboard import SECTIONS
from ..core.private_store import PrivateStore
from ..core.workspace import build_workspace
from ..core.collections import collection_entries

REMOTE = {"recommendations", "trending"}


def allowed(entry, hide_adult):
    return (entry.get("media_type", "ANIME") == "ANIME"
            and not (hide_adult and (entry.get("is_adult") or entry.get("isAdult"))))


class HomeSection(QFrame):
    def __init__(self, overview, key):
        super().__init__(overview)
        self.setObjectName("homePanel")
        self.overview, self.key = overview, key
        self.row_height = 96
        body = QVBoxLayout(self); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(8)
        row = QHBoxLayout()
        heading = QLabel(SECTIONS[key]); heading.setObjectName("cinemaSection")
        heading.setWordWrap(True)
        row.addWidget(heading, 1)
        body.addLayout(row)
        self.notice = QLabel("Your workspace is ready when you are.")
        self.notice.setWordWrap(True); self.notice.setObjectName("cinemaMuted"); body.addWidget(self.notice)
        self.skeleton = RowSkeleton(SECTIONS[key])
        body.addWidget(self.skeleton)
        if key in REMOTE:
            self.results = PosterRow()
        else:
            self.results = QListWidget()
            self.results.setFlow(QListWidget.LeftToRight)
            self.results.setWrapping(False)
            self.results.setUniformItemSizes(True)
            self.results.setFrameShape(QFrame.NoFrame)
            self.results.setHorizontalScrollMode(QListWidget.ScrollPerPixel)
            self.results.setItemDelegate(SearchResultDelegate(self))
        self.controls = RowControls(self.results, SECTIONS[key])
        row.addWidget(self.controls)
        self.results.itemActivated.connect(self.activate)
        self.results.itemClicked.connect(self.activate)
        body.addWidget(self.results)
        self.results.hide()
        self.rows = []

    @property
    def owner(self):
        return self.overview.window()

    def cell_size(self):
        profile = self.overview.dashboard_profile
        compact = profile["densities"].get(self.key) == "compact"
        size = profile["sizes"].get(self.key, "medium")
        if self.key in REMOTE:
            width = {"small": 164, "medium": 196, "large": 224}[size] - (16 if compact else 0)
            return QSize(width, int((width-14)*1.5)+38)
        return QSize({"small": 260, "medium": 328, "large": 396}[size], 78 if compact else 96)

    def loading(self):
        self.notice.hide()
        self.results.hide()
        self.controls.hide()
        self.skeleton.start(self.cell_size())

    def display(self, rows, note=""):
        self.skeleton.hide()
        cell = self.cell_size()
        self.row_height = cell.height()
        self.results.setGridSize(cell)
        self.results.setFixedHeight(cell.height()+2)
        if self.rows != rows:
            self.rows = rows
            self.results.clear()
            for row in rows:
                item = QListWidgetItem(row.get("title") or "")
                item.setData(Qt.UserRole, row)
                reason = row.get("search_source") or ""
                item.setToolTip(reason)
                item.setData(Qt.AccessibleTextRole, item.text())
                item.setData(Qt.AccessibleDescriptionRole, reason)
                self.results.addItem(item)
        self.results.setVisible(bool(rows))
        self.controls.sync()
        empty = {"queue": "Add anime to Smart Queue to plan what to watch next.",
                 "upcoming": "No upcoming episodes in your watchlist.",
                 "collections": "Pin a collection to see it here.",
                 "recommendations": "No matches yet. Try adjusting your taste preferences in Browse.",
                 "trending": "No trending titles available.",
                 "backlog": "No backlog suggestions right now."}
        self.notice.setText(note or ("" if rows else empty.get(self.key, "Your recorded activity will appear here.")))
        self.notice.setVisible(bool(self.notice.text()))

    def activate(self, item):
        row, owner = item.data(Qt.UserRole), self.owner
        action = row.get("home_action")
        if action == "collections":
            owner._open_organization("Collections", collection_id=row.get("workspace_id"))
        elif action == "statistics":
            owner._open_insights()
        elif action == "queue":
            owner._open_organization()
        else:
            if row.get("unit") and row.get("media_type") == "ANIME":
                row = dict(row, episode=int(row["unit"]))
            owner._open_anime(row)


class HomeSections(QObject):
    def __init__(self, overview):
        super().__init__(overview)
        self.overview = overview
        self.sections = {}
        self.session = self.library = self.preferences = None
        self.local_at = 0; self.remote_at = {}; self.signature = None
        self.local_cache = {}; self.remote_cache = {}
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.remote = LatestTask(self); self.remote.completed.connect(self.remote_loaded)
        for key in SECTIONS:
            if key not in overview.sections:
                section = HomeSection(overview, key)
                overview.sections[key] = section; self.sections[key] = section
                overview.body.insertWidget(overview.body.count()-1, section)

    def suspend(self):
        self.task.cancel_pending()
        self.remote.cancel_pending()
        self.signature = None

    def current(self):
        owner = self.overview.window()
        ctl = owner.controller
        return (ctl._account_generation, ctl.active_anilist_account, ctl.privacy.epoch,
                owner.cfg.data.privacy_mode, owner.cfg.data.hide_adult_content)

    def refresh(self):
        overview, owner = self.overview, self.overview.window()
        session = self.current()
        hide_adult = owner.cfg.data.hide_adult_content
        if session != self.session:
            self.suspend()
            self.session = session
            self.local_at = 0; self.remote_at = {}
            self.local_cache = {}; self.remote_cache = {}
            for section in self.sections.values():
                section.display([])
        visible = set(self.sections)-set(overview.dashboard_profile["hidden"])
        if not overview.isVisible() or owner.isMinimized() or not visible:
            self.suspend()
            return
        private = owner.controller.privacy.active() or owner.cfg.data.privacy_mode
        preferences = owner.cfg.data.taste_profiles.get(owner.controller.active_anilist_account.casefold()) or {}
        library = overview.library_entries()
        if self.library is not library or self.preferences != preferences:
            self.suspend()
            self.library = library
            self.preferences = dict(preferences)
            self.remote_cache.pop("recommendations", None)
            self.remote_at.pop("recommendations", None)
            self.sections["recommendations"].display([])
        changed = self.signature is None or visible != self.signature[1]
        layout = repr(overview.dashboard_profile)
        if changed:
            self.suspend()
            self.signature = (session, visible, object())
            for key in visible & REMOTE:
                if key not in self.remote_cache:
                    self.remote_at.pop(key, None)
        signature = self.signature
        if changed or layout != self.layout:
            self.layout = layout
            cache = {**self.local_cache, **self.remote_cache}
            for key in visible:
                if key in REMOTE and private:
                    self.sections[key].display([], "Catalogue requests are paused for privacy.")
                elif key in cache:
                    self.sections[key].display(cache[key])
                else:
                    self.sections[key].loading()
        local = visible-REMOTE
        if local and (changed or time.monotonic()-self.local_at >= 30):
            self.local_at = time.monotonic()
            account, path = owner.controller.active_anilist_account, owner.controller.private_path
            log, recent = owner.controller.watchlog, owner.controller.recent
            anime = [dict(e) for e in library if allowed(e, hide_adult)]
            def work():
                store = PrivateStore(path, account)
                history = log.history(recent.items()) if local & {"queue", "activity"} else []
                snapshot = build_workspace(store, anime, history, hide_adult=hide_adult, sections=local,
                    corrections={e["anilist_id"]: log.progress_edit(e["anilist_id"]) for e in anime
                                 if "queue" in local and e.get("anilist_id")})
                entries = snapshot["entries"]
                result = {}
                if "queue" in local:
                    result["queue"] = [dict(e, search_source="Episode "+e["unit"]+
                        " · "+e["reasons"][0]) for e in snapshot.get("queue", [])[:16]]
                if "backlog" in local:
                    result["backlog"] = [dict(e, search_source=" · ".join(e["backlog_reasons"][:2]))
                                         for e in snapshot.get("backlog", [])[:16]]
                if "collections" in local:
                    result["collections"] = [{"title": r["body"].get("icon", "")+" "+r["body"]["name"],
                        "search_source": f"{len(collection_entries(r['body'], entries))} titles · "+r["body"].get("description", ""),
                        "home_action": "collections", "workspace_id": r["identity"]}
                        for r in snapshot.get("collections", []) if r["body"].get("pinned")][:16]
                if "upcoming" in local:
                    from ..core.airing import scheduled_entries, countdown
                    schedule = scheduled_entries({"Watching": [e for e in anime if e.get("status") in {"CURRENT", "REPEATING"}]})
                    result["upcoming"] = [dict(e, search_source=f"Episode {e['next_airing_episode']} · {countdown(e['next_airing_at'])}")
                                          for e in schedule if e["next_airing_at"] >= time.time()-600][:16]
                if "activity" in local:
                    result["activity"] = [dict(e, search_source=f"Episode {e.get('episode') or '—'} · {e.get('history_source') or 'Local playback'}")
                                          for e in history[:16] if allowed(e, hide_adult)]
                if "statistics" in local:
                    from ..core.watchlog import format_hours
                    result["statistics"] = [
                        {"title": "Recorded anime playback", "search_source": format_hours(sum(log.days().values()))+" measured",
                         "home_action": "statistics"}]
                return result
            self.task.submit(signature, work)
        network = [key for key in sorted(visible & REMOTE)
                   if not private and (key not in self.remote_at or time.monotonic()-self.remote_at[key] >= 600)]
        if network:
            for key in network:
                self.remote_at[key] = time.monotonic()
            seeds = [dict(e) for e in library if allowed(e, hide_adult)] if "recommendations" in network else []
            controller, cfg = owner.controller, owner.cfg
            def fetch():
                from ..anime.browse import recommendations, catalogue
                result, errors = {}, {}
                for key in network:
                    if (signature is not self.signature or controller.privacy.active() or cfg.data.privacy_mode
                            or controller.privacy.epoch != session[2] or controller._account_generation != session[0]):
                        break
                    try:
                        response = (recommendations(seeds, hide_adult, preferences) if key == "recommendations"
                                    else catalogue({"sort": ["TRENDING_DESC"], "adult": False if hide_adult else None}))
                    except Exception:
                        response = {"error": True}
                    if response.get("error"):
                        errors[key] = "AniList is unavailable. Reopen Home to retry."
                    else:
                        fallback = "Trending on AniList" if key == "trending" else "Recommended for you"
                        result[key] = [dict(e, search_source=e.get("suggestion_reason") or fallback)
                                       for e in response.get("entries", [])[:20] if allowed(e, hide_adult)]
                return {"sections": result, "errors": errors}
            self.remote.submit(signature, fetch)

    def loaded(self, signature, result):
        if signature is not self.signature or signature[0] != self.current():
            return
        if result.get("error"):
            for key in set(self.sections)-set(self.overview.dashboard_profile["hidden"])-{"trending", "recommendations"}:
                self.sections[key].display([], "Workspace unavailable. Reopen Home to retry.")
            self.local_at = 0
            return
        self.local_cache = result
        for key, rows in result.items():
            if key not in self.overview.dashboard_profile["hidden"]:
                self.sections[key].display(rows)
        self.overview.refresh_features()

    def remote_loaded(self, signature, result):
        if signature is not self.signature or signature[0] != self.current():
            return
        if result.get("error"):
            for key in {"trending", "recommendations"}-set(self.overview.dashboard_profile["hidden"]):
                self.sections[key].display([], "AniList is unavailable. Reopen Home to retry.")
                self.remote_at.pop(key, None)
            return
        self.remote_cache.update(result.get("sections", {}))
        for key, message in result.get("errors", {}).items():
            if key not in self.overview.dashboard_profile["hidden"]:
                self.sections[key].display([], message)
                self.remote_at.pop(key, None)
        for key, rows in result.get("sections", {}).items():
            if key not in self.overview.dashboard_profile["hidden"]:
                self.sections[key].display(rows)
        self.overview.refresh_features()
