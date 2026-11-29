"""Credits navigation without fabricated biographies or character spoilers."""
import webbrowser
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QComboBox, QListWidget, QListWidgetItem
from .cinema import action
from .details import text
from .tasks import LatestTask
from ..anime.people import credits, LANGUAGES
from ..core.media_identity import media_id


class PeopleDialog(QDialog):
    def __init__(self, owner, entry):
        super().__init__(owner)
        self.identity = media_id(entry); self.generation = 0; self.page = 1
        self.setWindowTitle("Characters & production"); self.setObjectName("themeEditor"); self.resize(720, 580)
        body = QVBoxLayout(self)
        body.addWidget(text(entry.get("title") or "Credits", "cardHeading"))
        row = QHBoxLayout()
        self.section = QComboBox(); self.section.addItem("Characters & voice actors", "characters"); self.section.addItem("Staff", "staff")
        self.language = QComboBox(); self.language.addItems(LANGUAGES)
        row.addWidget(self.section); row.addWidget(self.language); body.addLayout(row)
        self.notice = text("Credits from AniList · Character descriptions are hidden to avoid spoilers.")
        body.addWidget(self.notice)
        self.list = QListWidget(); self.list.setWordWrap(True); body.addWidget(self.list, 1)
        self.list.itemActivated.connect(self.open_credit)
        self.list.itemDoubleClicked.connect(self.open_credit)
        row = QHBoxLayout()
        self.previous = action("Previous", lambda: self.move(-1)); self.next = action("Next", lambda: self.move(1))
        row.addWidget(self.previous); row.addWidget(self.next); row.addStretch()
        row.addWidget(action("Open selected credit", lambda: self.open_credit(self.list.currentItem())))
        body.addLayout(row)
        self.task = LatestTask(self); self.task.completed.connect(self.receive)
        self.section.currentIndexChanged.connect(self.reset); self.language.currentIndexChanged.connect(self.reset)
        self.finished.connect(lambda _: self.task.cancel_pending())
        self.load()

    def reset(self):
        self.page = 1; self.load()

    def move(self, delta):
        self.page = max(1, self.page+delta); self.load()

    def load(self):
        if not self.identity:
            self.notice.setText("Match this title with AniList to load its credits."); return
        self.generation += 1
        section, language, page = self.section.currentData(), self.language.currentText(), self.page
        self.language.setEnabled(section == "characters")
        self.previous.setEnabled(False); self.next.setEnabled(False)
        self.task.submit(self.generation, lambda: credits(self.identity, section, page, language))

    def receive(self, generation, result):
        if generation != self.generation:
            return
        if result.get("error"):
            self.notice.setText(result["error"]); return
        self.list.clear()
        kind = "character" if self.section.currentData() == "characters" else "staff"
        for edge in result["entries"]:
            node = edge["node"]
            item = QListWidgetItem(f"{node['name']['full']} · {edge['role'].replace('_', ' ').title()}")
            item.setData(Qt.UserRole, f"https://anilist.co/{kind}/{int(node['id'])}"); self.list.addItem(item)
            for actor in edge.get("voiceActors") or []:
                item = QListWidgetItem(f"    Voice: {actor['name']['full']} · {actor.get('languageV2') or ''}")
                item.setData(Qt.UserRole, f"https://anilist.co/staff/{int(actor['id'])}"); self.list.addItem(item)
        self.notice.setText(f"AniList credits · Page {self.page}" if result["entries"] else "No credits available for this filter.")
        self.previous.setEnabled(self.page > 1); self.next.setEnabled(result["more"])

    def open_credit(self, item):
        if item:
            webbrowser.open(item.data(Qt.UserRole))
