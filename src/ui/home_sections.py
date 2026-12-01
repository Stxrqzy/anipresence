"""Lazy, account-bound Home modules sharing local workspace and catalogue services."""
import time
from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QListWidget, QListWidgetItem

from .tasks import LatestTask
from .quick_search import SearchResultDelegate
from ..core.dashboard import SECTIONS
from ..core.private_store import PrivateStore
from ..core.organization import Organization
from ..core.workspace import build_workspace
from ..core.collections import collection_entries
from ..core.media import MediaKey


class HomeSection(QWidget):
    def __init__(self, overview, key):
        super().__init__(overview)
        self.overview, self.key = overview, key
        self.row_height = 96
        body = QVBoxLayout(self); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(12)
        heading = QLabel(SECTIONS[key]); heading.setObjectName("cinemaSection"); body.addWidget(heading)
        self.notice = QLabel("Your workspace is ready when you are.")
        self.notice.setWordWrap(True); self.notice.setObjectName("cinemaMuted"); body.addWidget(self.notice)
        self.results = QListWidget(); self.results.setUniformItemSizes(True)
        self.results.setItemDelegate(SearchResultDelegate(self))
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.itemActivated.connect(self.activate)
        self.results.itemClicked.connect(self.activate)
        body.addWidget(self.results)

    @property
    def owner(self):
        return self.overview.window()

    def display(self, rows, note=""):
        profile = self.overview.dashboard_profile
        self.row_height = 76 if profile["densities"].get(self.key) == "compact" else 96
        limit = {"small": 2, "medium": 4, "large": 6}[profile["sizes"].get(self.key, "medium")]
        self.results.clear()
        for row in rows[:limit]:
            item = QListWidgetItem(row.get("title") or "")
            item.setData(Qt.UserRole, row); item.setToolTip(row.get("search_source") or "")
            self.results.addItem(item)
        self.results.setVisible(bool(rows))
        self.results.setFixedHeight(min(limit, len(rows))*self.row_height+6)
        self.notice.setText(note or ("" if rows else "Nothing to show yet. Your recorded activity will appear here."))
        self.notice.setVisible(bool(self.notice.text()))

    def activate(self, item):
        row, owner = item.data(Qt.UserRole), self.owner
        action = row.get("home_action")
        if action == "collections":
            owner._open_organization("Collections", collection_id=row.get("workspace_id"))
        elif action == "statistics":
            owner._open_insights()
        elif action == "journal":
            from .journal import JournalDialog
            key = "chapter" if row.get("media_type") == "MANGA" else "episode"
            row = dict(row, **{key: row.get("unit", "")})
            dialog = JournalDialog(owner, row); dialog.exec(); dialog.deleteLater()
        elif action == "bookmark":
            owner._open_bookmarks(identity=row["workspace_id"])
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
        self.generation = None
        self.hide_adult = None
        self.local_at = 0; self.remote_at = {}; self.signature = None
        self.local_cache = {}; self.remote_cache = {}
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.remote = LatestTask(self); self.remote.completed.connect(self.remote_loaded)
        for key in SECTIONS:
            if key not in overview.sections:
                section = HomeSection(overview, key)
                overview.sections[key] = section; self.sections[key] = section
                overview.body.insertWidget(overview.body.count()-1, section)

    def refresh(self):
        overview, owner = self.overview, self.overview.window()
        generation = owner.controller._account_generation
        if generation != self.generation or owner.cfg.data.hide_adult_content != self.hide_adult:
            self.generation = generation; self.local_at = 0; self.remote_at = {}
            self.hide_adult = owner.cfg.data.hide_adult_content
            self.local_cache = {}; self.remote_cache = {}; self.signature = None
            for section in self.sections.values():
                section.display([])
        visible = set(self.sections)-set(overview.dashboard_profile["hidden"])
        if not overview.isVisible() or owner.isMinimized() or not visible:
            self.task.cancel_pending(); self.remote.cancel_pending()
            self.signature = None
            return
        signature = (generation, tuple(sorted(visible)), repr(overview.dashboard_profile), owner.cfg.data.hide_adult_content)
        changed = signature != self.signature
        self.signature = signature
        if changed:
            for key in visible & {"recommendations", "trending"}:
                if key not in self.remote_cache:
                    self.remote_at.pop(key, None)
            for key, rows in {**self.local_cache, **self.remote_cache}.items():
                if key in visible:
                    self.sections[key].display(rows)
        local = visible-{"recommendations", "trending"}
        if local and (changed or time.monotonic()-self.local_at >= 30):
            self.local_at = time.monotonic()
            account, path = owner.controller.active_anilist_account, owner.controller.reading_tracker.path
            log, recent = owner.controller.watchlog, owner.controller.recent
            anime = [dict(e) for e in owner._library_modern.entries]
            hide_adult = owner.cfg.data.hide_adult_content
            orders = {key.split(":", 1)[1]: list(value) for key, value in owner.cfg.data.franchise_orders.items()
                      if key.startswith(account.casefold()+":")}
            def work():
                store = PrivateStore(path, account); service = Organization(store)
                history = log.history(recent.items()) if local & {"queue", "activity"} else []
                snapshot = build_workspace(store, anime, history, hide_adult=hide_adult, saved_orders=orders, sections=local,
                    corrections={e["anilist_id"]: log.progress_edit(e["anilist_id"]) for e in anime
                                 if "queue" in local and e.get("anilist_id")})
                entries = snapshot["entries"]; reference = {e["media_key"]: e for e in entries}
                result = {}
                if "queue" in local:
                    result["queue"] = [dict(e, search_source=("Chapter " if e["media_type"] == "MANGA" else "Episode ")+e["unit"]+
                        " · "+e["reasons"][0]) for e in snapshot.get("queue", [])[:6]]
                if "backlog" in local:
                    result["backlog"] = [dict(e, search_source=" · ".join(e["backlog_reasons"][:2]))
                                         for e in snapshot.get("backlog", [])[:6]]
                if "collections" in local:
                    result["collections"] = [{"title": r["body"].get("icon", "")+" "+r["body"]["name"],
                        "search_source": f"{len(collection_entries(r['body'], entries))} titles · "+r["body"].get("description", ""),
                        "home_action": "collections", "workspace_id": r["identity"]}
                        for r in snapshot.get("collections", []) if r["body"].get("pinned")][:6]
                if "upcoming" in local:
                    from ..core.airing import scheduled_entries, countdown
                    schedule = scheduled_entries({"Watching": [e for e in anime if e.get("status") in {"CURRENT", "REPEATING"}]})
                    result["upcoming"] = [dict(e, search_source=f"Episode {e['next_airing_episode']} · {countdown(e['next_airing_at'])}")
                                          for e in schedule if e["next_airing_at"] >= time.time()-600][:6]
                if "chapters" in local:
                    result["chapters"] = []
                if "activity" in local:
                    result["activity"] = [dict(e, search_source=f"Episode {e.get('episode') or '—'} · {e.get('history_source') or 'Local playback'}")
                                          for e in history[:6]]
                if "statistics" in local:
                    from ..core.watchlog import format_hours
                    with store.connect() as db:
                        reading = db.execute("SELECT sum(seconds) FROM reading_sessions WHERE owner=?", (store.owner,)).fetchone()[0] or 0
                    result["statistics"] = [
                        {"title": "Recorded anime playback", "search_source": format_hours(sum(log.days().values()))+" measured",
                         "home_action": "statistics"},
                        {"title": "Recorded reading", "search_source": format_hours(reading)+" measured", "home_action": "statistics"}]
                for section, collection in (("journals", "journal"), ("bookmarks", "bookmarks")):
                    if section not in local:
                        continue
                    if section == "bookmarks":
                        from ..core.bookmarks import Bookmarks
                        records = Bookmarks(store).records(limit=6)
                    else:
                        records = store.list(collection, 6)
                    result[section] = []
                    for record in records:
                        body = record["body"]
                        try:
                            media = MediaKey.parse(body["media"])
                        except (ValueError, KeyError):
                            continue
                        entry = reference.get(media.key) or {"anilist_id": media.anilist_id, "media_type": media.kind.value,
                                                            "title": f"Title #{media.anilist_id}"}
                        result[section].append(dict(entry, home_action="bookmark" if section == "bookmarks" else "journal",
                            workspace_id=record["identity"], unit=body.get("unit", ""),
                            search_source=f"Private {'journal' if section == 'journals' else 'moment'} · {body.get('unit') or 'Whole title'}"))
                return result
            self.task.submit(signature, work)
        network = [key for key in visible & {"recommendations", "trending"} if time.monotonic()-self.remote_at.get(key, 0) >= 600]
        if network:
            for key in network:
                self.remote_at[key] = time.monotonic()
            library = [dict(e) for e in owner._library_modern.entries]
            preferences = dict(owner.cfg.data.taste_profiles.get(owner.controller.active_anilist_account.casefold()) or {})
            hide_adult = owner.cfg.data.hide_adult_content
            def fetch():
                from ..anime.browse import recommendations, catalogue
                result, errors = {}, {}
                for key in network:
                    if signature != self.signature:
                        break
                    response = (recommendations(library, hide_adult, preferences) if key == "recommendations"
                                else catalogue({"sort": ["TRENDING_DESC"], "adult": False if hide_adult else None}))
                    if response.get("error"):
                        errors[key] = "AniList is unavailable. Reopen Home to retry."
                    else:
                        result[key] = [dict(e, search_source=e.get("suggestion_reason") or "Trending on AniList")
                                       for e in response.get("entries", [])[:6]]
                return {"sections": result, "errors": errors}
            self.remote.submit(signature, fetch)

    def loaded(self, signature, result):
        if signature != self.signature or signature[0] != self.overview.window().controller._account_generation:
            return
        if result.get("error"):
            for key in set(self.sections)-set(self.overview.dashboard_profile["hidden"])-{"trending", "recommendations"}:
                self.sections[key].display([], "Workspace unavailable. Reopen Home to retry.")
            self.local_at = 0
            return
        self.local_cache = result
        for key, rows in result.items():
            if key not in self.overview.dashboard_profile["hidden"]:
                self.sections[key].display(rows, "No reliable chapter-release provider is configured." if key == "chapters" else "")

    def remote_loaded(self, signature, result):
        if signature != self.signature or signature[0] != self.overview.window().controller._account_generation:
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
