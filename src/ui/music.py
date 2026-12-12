"""Attributed music metadata and provider-supplied listening links."""
import webbrowser
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QComboBox, QListWidget, QListWidgetItem, QCheckBox, QLineEdit
from .cinema import action
from .details import text
from .tasks import LatestTask
from ..anime.music import editions, themes, safe_link
from ..core.media_identity import media_id


class MusicDialog(QDialog):
    def __init__(self, owner, entry):
        super().__init__(owner)
        self.identity = media_id(entry); self.rows = []; self.limit = 20; self.generation = 0
        self.hide_adult = owner.cfg.data.hide_adult_content
        self.owner = owner
        self.account_generation = owner.controller._account_generation
        self.setWindowTitle("Openings, endings & music"); self.setObjectName("themeEditor"); self.resize(740, 620)
        body = QVBoxLayout(self)
        body.addWidget(text(entry.get("title") or "Music", "cardHeading"))
        body.addWidget(text("Metadata from AnimeThemes · Exact AniList mapping · Listening links open at their source"))
        row = QHBoxLayout(); self.edition = QComboBox(); self.edition.setAccessibleName("Mapped AnimeThemes edition")
        row.addWidget(self.edition, 1); row.addWidget(action("Load themes", self.load)); body.addLayout(row)
        self.reveal = QCheckBox("Reveal theme names, credits and episode ranges"); body.addWidget(self.reveal)
        self.reveal.toggled.connect(self.render)
        self.list = QListWidget(); self.list.setWordWrap(True); body.addWidget(self.list, 1)
        self.list.currentItemChanged.connect(self.selected)
        self.links = QComboBox(); self.links.setAccessibleName("Provider-supplied music links"); body.addWidget(self.links)
        row = QHBoxLayout(); row.addWidget(action("Open source / listening link", self.open_link))
        self.more = action("Show more", self.show_more); row.addWidget(self.more)
        row.addWidget(action("Retry mappings", self.mappings)); body.addLayout(row)
        row = QHBoxLayout()
        self.collection = QLineEdit("Favorites")
        self.collection.setMaxLength(80)
        self.collection.setAccessibleName("Soundtrack collection name")
        row.addWidget(self.collection, 1)
        row.addWidget(action("Save theme to collection", self.save_theme))
        body.addLayout(row)
        self.notice = text(); body.addWidget(self.notice)
        self.task = LatestTask(self); self.task.completed.connect(self.receive)
        self.mappings()

    def save_theme(self):
        if self.task.running or not self.list.currentItem():
            return
        ctrl = self.owner.controller
        if ctrl._account_generation != self.account_generation:
            self.reject()
            return
        from ..core.anime_hub import save_soundtrack
        from ..core.private_store import PrivateStore
        row = self.list.currentItem().data(Qt.UserRole)
        account, path, anime = ctrl.active_anilist_account, ctrl.private_path, self.identity
        name, epoch = self.collection.text(), ctrl.privacy.epoch
        def work():
            store = PrivateStore(path, account)
            if ctrl.privacy.epoch != epoch:
                raise ValueError("Account or privacy changed")
            return {"saved": save_soundtrack(store, anime, row, name)}
        self.task.submit((self.generation, "save"), work)

    def mappings(self):
        self.generation += 1; self.notice.setText("Checking exact AniList mappings…")
        self.task.submit((self.generation, "editions"), lambda: editions(self.identity))

    def load(self):
        slug = self.edition.currentData()
        if not slug:
            return
        self.generation += 1; self.rows = []; self.list.clear(); self.links.clear()
        self.notice.setText("Loading AnimeThemes metadata…")
        self.task.submit((self.generation, "themes"), lambda: themes(self.identity, slug))

    def receive(self, token, result):
        if self.account_generation != self.owner.controller._account_generation:
            self.reject()
            return
        if token[0] != self.generation:
            return
        if result.get("error"):
            self.notice.setText(result["error"]); return
        if token[1] == "save":
            self.notice.setText("Saved privately. Open Anime Universe → Soundtracks to browse collections.")
        elif token[1] == "editions":
            self.edition.clear()
            for row in result["editions"]:
                self.edition.addItem(row["title"], row["slug"])
            self.notice.setText("Select a mapped edition and load its themes." if self.edition.count()
                                else "No exact AnimeThemes mapping is available.")
        else:
            self.rows = [r for r in result["themes"] if not (self.hide_adult and r["adult"])]
            self.limit = 20; self.render()
            self.notice.setText(f"{len(self.rows)} themes · Episode ranges are provider-reported, not adaptation mappings.")

    def render(self):
        self.list.clear()
        for row in self.rows[:self.limit]:
            label = f"{row['type']} {row['sequence'] or ''}"
            if self.reveal.isChecked():
                label += " · "+row["title"]
                label += "\n"+(" · ".join(f"{c['name']} ({c['role']})" for c in row["credits"]) or "Credits unavailable")
                label += "\nEpisodes: "+(", ".join(row["episodes"]) or "Unknown")
                if row["spoiler"]:
                    label += " · Provider spoiler flag"
            else:
                label += " · Details hidden"
            item = QListWidgetItem(label); item.setData(Qt.UserRole, row); self.list.addItem(item)
        self.more.setEnabled(len(self.rows) > self.limit)
        if self.list.count():
            self.list.setCurrentRow(0)

    def selected(self, item, previous=None):
        self.links.clear()
        if not item:
            return
        row = item.data(Qt.UserRole)
        self.links.addItem("AnimeThemes source", row["source"])
        for link in row["links"]:
            self.links.addItem(link["site"], link["url"])

    def show_more(self):
        self.limit += 20; self.render()

    def open_link(self):
        url = self.links.currentData()
        if safe_link(url):
            webbrowser.open(url)
