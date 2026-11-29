"""Explainable search and a library-aware next-title picker."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QComboBox, QLineEdit, QListWidget, QListWidgetItem, QSpinBox
from .cinema import action
from .details import text
from .tasks import LatestTask
from ..anime.smart_search import interpret
from ..anime.browse import catalogue
from ..anime.taste import profile, rank_candidates
from ..core.reading import ReadingLibrary
from ..core.private_store import PrivateStore


class SmartSearchDialog(QDialog):
    def __init__(self, owner, kind="ANIME"):
        super().__init__(owner)
        self.owner = owner; self.generation = 0; self.page = 1; self.entries = []
        self.account = owner.controller.active_anilist_account
        self.account_generation = owner.controller._account_generation
        self.path = owner.controller.reading_tracker.path
        self.setWindowTitle("Find your next story"); self.setObjectName("themeEditor"); self.resize(740, 620)
        body = QVBoxLayout(self)
        body.addWidget(text("Tell us what you feel like.", "cardHeading"))
        body.addWidget(text("Local, deterministic interpretation · No AI service or API key"))
        row = QHBoxLayout(); self.kind = QComboBox(); self.kind.addItems(["ANIME", "MANGA"]); self.kind.setCurrentText(kind)
        self.search = QLineEdit(); self.search.setPlaceholderText("short completed fantasy rated 8+")
        row.addWidget(self.kind); row.addWidget(self.search, 1); row.addWidget(action("Search", self.reset)); body.addLayout(row)
        self.interpreted = text(); body.addWidget(self.interpreted)
        body.addWidget(action("Edit this media type's taste profile", self.edit_profile, "ghost"))
        row = QHBoxLayout(); row.addWidget(text("Picker time budget (anime only)"))
        self.budget = QSpinBox(); self.budget.setRange(0, 1440); self.budget.setSpecialValueText("Any length")
        self.budget.setSuffix(" min"); self.budget.setAccessibleName("Available watching time")
        row.addWidget(self.budget); body.addLayout(row)
        self.list = QListWidget(); self.list.setWordWrap(True); body.addWidget(self.list, 1)
        self.list.itemActivated.connect(self.open_entry)
        row = QHBoxLayout()
        self.more = action("Next results", self.next_page); row.addWidget(self.more)
        row.addWidget(action("Pick from my queue", self.pick)); row.addWidget(action("Open selected", lambda: self.open_entry(self.list.currentItem())))
        body.addLayout(row)
        row = QHBoxLayout()
        for label, vote in (("Like", "like"), ("Less like this", "dislike"), ("Hide", "hide"), ("Undo feedback", None)):
            row.addWidget(action(label, lambda checked=False, v=vote: self.feedback(v), "ghost"))
        body.addLayout(row)
        self.notice = text(); body.addWidget(self.notice)
        self.task = LatestTask(self); self.task.completed.connect(self.receive)
        self.write_task = LatestTask(self); self.write_task.completed.connect(self.feedback_saved)
        self.profile_task = LatestTask(self); self.profile_task.completed.connect(self.profile_loaded)
        self.search.returnPressed.connect(self.reset)
        self.timer = QTimer(self); self.timer.setInterval(500); self.timer.timeout.connect(self.check_account); self.timer.start()

    def check_account(self):
        if self.owner.controller._account_generation != self.account_generation:
            self.generation += 1; self.task.cancel_pending(); self.reject()

    def reset(self):
        self.page = 1; self.load()

    def next_page(self):
        self.page += 1; self.load()

    def library(self, kind, anime):
        return anime if kind == "ANIME" else [dict(e, status=e.get("list_status")) for e in ReadingLibrary(self.path, self.account).all_entries()]

    def preferences(self, kind):
        if kind == "ANIME":
            return dict(self.owner.cfg.data.taste_profiles.get(self.account.casefold()) or {})
        return (PrivateStore(self.path, self.account).get("taste", kind) or {}).get("body") or {}

    def edit_profile(self):
        if self.write_task.running or self.profile_task.running:
            self.notice.setText("Wait for the current preference operation to finish."); return
        kind = self.kind.currentText()
        if kind == "ANIME":
            self.profile_loaded((self.account_generation, kind), {"body": self.preferences(kind)})
        else:
            self.profile_task.submit((self.account_generation, kind),
                                     lambda: PrivateStore(self.path, self.account).get("taste", kind) or {"body": {}, "revision": 0})

    def profile_loaded(self, token, record):
        if token != (self.owner.controller._account_generation, self.kind.currentText()):
            return
        if record.get("error"):
            self.notice.setText(record["error"]); return
        from .discover import TasteDialog, save_taste
        from ..anime.smart_search import GENRES
        kind = token[1]
        dialog = TasteDialog(self, GENRES, record["body"], "Your anime taste" if kind == "ANIME" else "Your reading taste")
        accepted = dialog.exec()
        if accepted and token[0] == self.owner.controller._account_generation:
            preferences = dialog.preferences(self.preferences(kind) if kind == "ANIME" else record["body"])
            if kind == "ANIME":
                save_taste(self.owner, preferences); self.notice.setText("Anime taste profile saved.")
            else:
                def work():
                    PrivateStore(self.path, self.account).put("taste", kind, preferences, expected=record.get("revision", 0))
                    return {"message": "Reading taste profile saved privately for this account."}
                self.write_task.submit(self.account_generation, work)
        dialog.deleteLater()

    def load(self):
        self.check_account()
        if self.owner.controller._account_generation != self.account_generation:
            return
        kind = self.kind.currentText(); parsed = interpret(self.search.text(), kind)
        filters = dict(parsed.filters, adult=False if self.owner.cfg.data.hide_adult_content else None)
        self.interpreted.setText("Interpreted filters: "+(" · ".join(parsed.labels) or "Popular titles"))
        self.generation += 1; page = self.page
        anime = [dict(e) for e in self.owner._library_modern.entries]
        self.notice.setText("Searching AniList…"); self.more.setEnabled(False)
        def work():
            result = catalogue(filters, page)
            library = self.library(kind, anime); preferences = self.preferences(kind)
            ranked = rank_candidates(result["entries"], library, preferences)
            weights = profile(library, preferences)
            result.update(entries=ranked, profile=weights.most_common(5))
            return result
        self.task.submit(self.generation, work)

    def receive(self, generation, result):
        if generation != self.generation or self.owner.controller._account_generation != self.account_generation:
            return
        if result.get("error"):
            self.notice.setText(result["error"]); return
        self.entries = [e for e in result.get("entries", [])
                        if not (self.owner.cfg.data.hide_adult_content and e.get("is_adult"))]
        self.list.clear()
        for entry in self.entries:
            item = QListWidgetItem(f"{entry['title']}\n{entry.get('suggestion_reason') or 'From your queue'}")
            item.setData(Qt.UserRole, entry); self.list.addItem(item)
        self.more.setEnabled(bool(result.get("hasNextPage")))
        self.notice.setText(f"{len(self.entries)} candidates · Ranking is within this page, not the whole catalogue.\n"
                            "Profile signals: "+(", ".join(f"{name} {weight:+.1f}" for name, weight in result.get("profile", [])) or "Not enough preferences yet"))
        if self.entries:
            self.list.setCurrentRow(0)

    def pick(self):
        self.check_account()
        if self.owner.controller._account_generation != self.account_generation:
            return
        kind = self.kind.currentText(); anime = [dict(e) for e in self.owner._library_modern.entries]
        budget = self.budget.value() if kind == "ANIME" else 0
        hide_adult = self.owner.cfg.data.hide_adult_content
        self.generation += 1
        def work():
            library = self.library(kind, anime); preferences = self.preferences(kind)
            pool = [e for e in library if (e.get("status") in {"PLANNING", "CURRENT", "REPEATING"} or e.get("queued"))
                    and not (hide_adult and e.get("is_adult"))
                    and (not budget or 0 < (e.get("duration") or 0) <= budget)]
            # A picker must include the user's queued titles, unlike discovery recommendations.
            scored = rank_candidates(pool, library, preferences, include_listed=True)
            return {"entries": scored[:1], "hasNextPage": False, "profile": profile(library, preferences).most_common(5)}
        self.interpreted.setText("Picker: current / planned titles and your reading queue. "
                                + (f"Known movie or episode runtime ≤{budget} minutes; unknown runtimes excluded."
                                   if budget else "No reading time is inferred from chapter counts."))
        self.task.submit(self.generation, work)

    def feedback(self, vote):
        item = self.list.currentItem()
        if not item or self.write_task.running:
            return
        entry = item.data(Qt.UserRole); kind = entry.get("media_type") or self.kind.currentText()
        identity = str(entry["anilist_id"])
        if self.owner.controller._account_generation != self.account_generation:
            return
        if kind == "ANIME":
            from .discover import save_taste
            preferences = self.preferences(kind); feedback = dict(preferences.get("feedback") or {})
            if vote is None:
                feedback.pop(identity, None)
            else:
                feedback[identity] = {"vote": vote, "genres": entry.get("genres") or []}
            preferences["feedback"] = feedback; save_taste(self.owner, preferences)
            self.notice.setText("Anime feedback saved. Undo feedback removes this title's preference.")
            return
        def work():
            store = PrivateStore(self.path, self.account); previous = store.get("taste", kind)
            preferences = dict((previous or {}).get("body") or {}); feedback = dict(preferences.get("feedback") or {})
            if vote is None:
                feedback.pop(identity, None)
            else:
                feedback[identity] = {"vote": vote, "genres": entry.get("genres") or []}
            preferences["feedback"] = feedback
            store.put("taste", kind, preferences, expected=(previous or {}).get("revision", 0))
            return {"message": "Feedback removed." if vote is None else "Feedback saved for this account and media type."}
        self.write_task.submit(self.account_generation, work)

    def feedback_saved(self, generation, result):
        if generation == self.owner.controller._account_generation:
            self.notice.setText(result.get("error") or result.get("message", ""))

    def open_entry(self, item):
        if item and self.owner.controller._account_generation == self.account_generation:
            entry = item.data(Qt.UserRole); self.accept(); self.owner._open_anime(entry)
