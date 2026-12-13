"""Anime Universe: explainable snapshots with no additional refresh worker."""
import webbrowser
from datetime import datetime

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import QComboBox, QPushButton, QCheckBox, QLineEdit, QListWidgetItem, QHBoxLayout
from .dialogs import ReferenceDialog
from .tasks import LatestTask
from .anime_list import OwnedList
from .discover import taste_preferences
from ..core.anime_hub import snapshot
from ..core.private_store import PrivateStore


class AnimeHub(ReferenceDialog):
    PAGES = ("Universe", "Taste DNA", "Radar", "Ratings & favorites", "Soundtracks", "Achievements")

    def __init__(self, owner, page="Universe"):
        super().__init__(owner, "Anime Universe", "Loading your local anime snapshot…")
        self.resize(830, 670)
        self.generation = owner.controller._account_generation
        self.data = {}
        self.page = QComboBox()
        self.page.addItems(self.PAGES)
        self.page.setCurrentText(page)
        self.page.setAccessibleName("Anime experience")
        self.body.addWidget(self.page)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter results…")
        self.body.addWidget(self.search)
        self.achievements = QCheckBox("Show private achievements for this account")
        self.reveal = QCheckBox("Reveal saved theme names")
        self.body.addWidget(self.achievements)
        self.body.addWidget(self.reveal)
        self.results = OwnedList()
        self.results.setWordWrap(True)
        self.results.setSpacing(6)
        self.body.addWidget(self.results, 1)
        bar = QHBoxLayout()
        self.open = QPushButton("Open selection")
        self.remove = QPushButton("Remove from collection")
        self.personal = QPushButton("Explore For you")
        self.personal.clicked.connect(self.show_recommendations)
        bar.addWidget(self.personal)
        self.refresh_button = QPushButton("Refresh")
        for widget in (self.open, self.remove, self.refresh_button):
            bar.addWidget(widget)
        self.body.addLayout(bar)
        self.page.currentIndexChanged.connect(self.changed_page)
        self.search.textChanged.connect(self.render)
        self.reveal.toggled.connect(self.render)
        self.achievements.toggled.connect(lambda enabled: self.refresh(("achievements", enabled)))
        self.open.clicked.connect(self.activate)
        self.results.itemActivated.connect(self.activate)
        self.remove.clicked.connect(self.remove_selected)
        self.refresh_button.clicked.connect(lambda: self.refresh())
        self.task = LatestTask(self)
        self.task.completed.connect(self.receive)
        owner.bridge.recent.connect(self.check_account)
        owner.bridge.privacy_changed.connect(self.reject)
        self.group = None
        self.refresh()

    def show_recommendations(self):
        if self.check_account():
            self.accept()
            self.owner._navigate(self.owner._browse_tab_index)
            self.owner._browse.select_discovery("personal")

    def check_account(self, *_):
        if self.owner.controller._account_generation != self.generation:
            self.task.cancel_pending()
            self.reject()
            return False
        return True

    def refresh(self, change=None):
        if not self.check_account() or self.task.running:
            return
        controller = self.owner.controller
        account, path, epoch = controller.active_anilist_account, controller.private_path, controller.privacy.epoch
        entries = [dict(row) for row in self.owner._library_modern.entries]
        if not entries:
            entries = [dict(row) for rows in controller.watchlog.anilist_sections().values() for row in rows]
        prefs, hide = taste_preferences(self.owner), self.owner.cfg.data.hide_adult_content
        self.achievements.setEnabled(False)
        def work():
            store = PrivateStore(path, account)
            if controller.privacy.epoch != epoch:
                raise ValueError("Account or privacy changed")
            if change and change[0] == "achievements":
                store.put("workspace", "achievements", {"enabled": change[1]})
            elif change:
                store.delete("soundtracks", change[1], change[2])
            return snapshot(store, entries, prefs, hide_adult=hide)
        self.task.submit(epoch, work)

    def receive(self, epoch, result):
        if not self.check_account() or epoch != self.owner.controller.privacy.epoch:
            return
        self.achievements.setEnabled(True)
        if result.get("error"):
            self.notice.setText(result["error"])
            return
        self.data = result
        with QSignalBlocker(self.achievements):
            self.achievements.setChecked(result["enabled"])
        self.group = None
        self.render()

    def changed_page(self):
        self.group = None
        self.search.clear()
        self.render()

    def render(self, *_):
        self.results.clear()
        page = self.page.currentText()
        self.remove.setVisible(page == "Soundtracks")
        self.reveal.setVisible(page == "Soundtracks")
        self.achievements.setVisible(page == "Achievements")
        if not self.data:
            return
        data, rows = self.data, []
        def name(anime):
            return data["titles"].get(anime, {}).get("title") or f"AniList #{anime}"
        if page == "Universe":
            self.notice.setText("Explore titles linked by shared genres, studios and creators in your library.")
            if self.group:
                rows = [("← All connections", {"back": True})]
                rows += [(name(identity), {"anime": identity}) for identity in self.group]
            else:
                rows = [(f"{label} · {group}   —   {len(ids)} titles", {"group": ids})
                        for label, group, ids in data["universe"]]
        elif page == "Taste DNA":
            self.notice.setText("Taste DNA 2.0 · Local genre, theme, studio and format signals. Negative values lower affinity. Private ratings stay here.")
            rows = [(f"{genre}   ·   {score:+.2f}", {}) for genre, score in data["dna"]]
        elif page == "Radar":
            self.notice.setText("AniList schedule from your last library refresh. Local dates; streaming availability may differ. Open a row for the source.")
            rows = [(f"{row['title']} · Episode {row['episode']} · {datetime.fromtimestamp(row['at']):%b %d, %H:%M} · AniList",
                     {"url": row["source"]}) for row in data["radar"]]
        elif page == "Ratings & favorites":
            self.notice.setText("Private episode and story arc feedback · Open a title to edit it in the timeline.")
            for row in data["reactions"]:
                unit = f"Episode {row['unit']}" if row["kind"] == "episode" else "TMDB story arc"
                rating = f"{row['rating']:g}/10" if row.get("rating") is not None else "Unrated"
                rows.append((f"{'★ ' if row['favorite'] else ''}{name(row['anime'])} · {unit} · {rating}", {"anime": row["anime"]}))
        elif page == "Soundtracks":
            self.notice.setText("Saved AnimeThemes metadata · Open the provider source. Search by collection name.")
            for row in data["music"]:
                title = row["title"] if self.reveal.isChecked() else "Details hidden"
                rows.append((f"{row['collection']} · {name(row['anime'])} · {row['type']} {row['sequence']} · {title}",
                             {"url": row["source"], "identity": row["identity"], "revision": row["revision"]}))
        else:
            self.notice.setText("Optional local milestones from your most recent 10,000 measured episodes and viewing cycles. No imported estimates.")
            rows = [(f"{'✓ ' if count >= goal else ''}{label} · {count} / {goal}", {})
                    for label, count, goal in data["achievements"]]
        query = self.search.text().strip().casefold()
        for label, value in rows:
            if query and query not in label.casefold() and not value.get("back"):
                continue
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, value)
            self.results.addItem(item)
            if self.results.count() == 500:
                break
        if self.results.count():
            self.results.setCurrentRow(0)
        else:
            self.notice.setText(self.notice.text()+" No matching records.")
        self.open.setEnabled(bool(self.results.count()) and page not in ("Achievements", "Taste DNA"))
        self.personal.setVisible(page == "Taste DNA")

    def selected(self):
        item = self.results.currentItem()
        return item.data(Qt.UserRole) if item else {}

    def remove_selected(self):
        row = self.selected()
        if row.get("identity"):
            self.refresh(("remove", row["identity"], row["revision"]))

    def activate(self, *_):
        if not self.check_account():
            return
        row = self.selected()
        if row.get("group") or row.get("back"):
            self.group = row.get("group")
            self.search.clear()
            self.render()
        elif row.get("url"):
            from ..anime.music import safe_link
            if self.page.currentText() == "Radar" or safe_link(row["url"], provider_only=True):
                webbrowser.open(row["url"])
        elif row.get("anime"):
            self.accept()
            self.owner._open_anime(self.data["titles"].get(row["anime"], {"anilist_id": row["anime"]}))
