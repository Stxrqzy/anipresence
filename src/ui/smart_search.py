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
from ..core.decision import decide, MOODS
from ..core.organization import library_snapshot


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
        row = QHBoxLayout(); row.addWidget(text("Time for one episode / chapter"))
        self.budget = QSpinBox(); self.budget.setRange(0, 1440); self.budget.setSpecialValueText("Any length")
        self.budget.setSuffix(" min"); self.budget.setAccessibleName("Available watching time")
        row.addWidget(self.budget); body.addLayout(row)
        row = QHBoxLayout()
        self.mood = QComboBox(); self.mood.addItems(list(MOODS)); self.mood.setAccessibleName("Current mood")
        self.novelty = QComboBox(); self.novelty.addItems(["Familiar tastes", "Something different"])
        self.novelty.setAccessibleName("Taste familiarity")
        row.addWidget(self.mood); row.addWidget(self.novelty)
        self.scope = QComboBox(); self.scope.addItems(["Full catalogue", "My library"])
        self.scope.setAccessibleName("Recommendation source"); row.addWidget(self.scope)
        body.addLayout(row)
        self.list = QListWidget(); self.list.setWordWrap(True); body.addWidget(self.list, 1)
        from .quick_search import SearchResultDelegate
        self.results = self.list; self.list.setItemDelegate(SearchResultDelegate(self)); self.list.setUniformItemSizes(True)
        owner._images.ready.connect(self.list.viewport().update)
        self.list.itemActivated.connect(self.open_entry)
        row = QHBoxLayout()
        self.more = action("Next results", self.next_page); row.addWidget(self.more)
        row.addWidget(action("Pick from my queue", self.pick)); row.addWidget(action("Open selected", lambda: self.open_entry(self.list.currentItem())))
        body.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(action("Surprise me", lambda: self.pick(surprise=True)))
        row.addWidget(action("Add selected to Smart Queue", self.add_to_queue))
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
        if self.scope.currentIndex() == 1:
            self.pick(); return
        kind = self.kind.currentText(); parsed = interpret(self.search.text(), kind)
        filters = dict(parsed.filters, adult=False if self.owner.cfg.data.hide_adult_content else None)
        self.interpreted.setText("Interpreted filters: "+(" · ".join(parsed.labels) or "Popular titles"))
        self.generation += 1; page = self.page
        anime = [dict(e) for e in self.owner._library_modern.entries]
        self.notice.setText("Searching AniList…"); self.more.setEnabled(False)
        mood, familiar, budget = self.mood.currentText(), self.novelty.currentIndex() == 0, self.budget.value()
        def work():
            result = catalogue(filters, page)
            library = self.library(kind, anime); preferences = self.preferences(kind)
            normalized = library_snapshot(library if kind == "ANIME" else [], library if kind == "MANGA" else [])
            candidates = library_snapshot(result["entries"] if kind == "ANIME" else [], result["entries"] if kind == "MANGA" else [])
            listed = {e["media_key"]: e["status"] for e in normalized}
            candidates = [dict(e, status=listed.get(e["media_key"], e["status"])) for e in candidates]
            rules = (PrivateStore(self.path, self.account).get("workspace", "queue") or {}).get("body") or {}
            ranked = decide(candidates, normalized, preferences, kind=kind, mood=mood, minutes=budget,
                            familiar=familiar, reading_minutes=rules.get("reading_minutes", 10))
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
            reasons = entry.get("decision_reasons") or [entry.get("suggestion_reason") or "From your library"]
            commitment = entry.get("commitment_minutes")
            entry["search_source"] = ("~" if entry.get("time_estimated") else "")+f"{commitment:g} min" if commitment else "Time unknown"
            entry["search_source"] += " · "+reasons[0]
            item = QListWidgetItem(f"{entry['title']}\n"+"\n".join(reasons))
            item.setToolTip("\n".join(reasons)+("\nReading time is an estimate per chapter." if entry.get("time_estimated") else ""))
            item.setData(Qt.UserRole, entry); self.list.addItem(item)
        self.more.setEnabled(bool(result.get("hasNextPage")))
        self.notice.setText(f"{len(self.entries)} candidates · Ranking is within this page, not the whole catalogue.\n"
                            "Profile signals: "+(", ".join(f"{name} {weight:+.1f}" for name, weight in result.get("profile", [])) or "Not enough preferences yet"))
        if self.entries:
            self.list.setCurrentRow(0)

    def pick(self, surprise=False):
        self.check_account()
        if self.owner.controller._account_generation != self.account_generation:
            return
        kind = self.kind.currentText(); anime = [dict(e) for e in self.owner._library_modern.entries]
        budget = self.budget.value()
        hide_adult = self.owner.cfg.data.hide_adult_content
        parsed = interpret(self.search.text(), kind); filters = parsed.filters
        mood, familiar = self.mood.currentText(), self.novelty.currentIndex() == 0
        import uuid
        seed = uuid.uuid4().hex if surprise else ""
        self.generation += 1
        def work():
            library = self.library(kind, anime); preferences = self.preferences(kind)
            normalized = library_snapshot(library if kind == "ANIME" else [], library if kind == "MANGA" else [])
            pool = [e for e in normalized if e["status"] in {"PLANNING", "CURRENT", "REPEATING", "PAUSED"}
                    and not (hide_adult and e.get("is_adult"))
                    and not set(filters.get("exclude_genres", [])) & set(e.get("genres") or [])
                    and (not filters.get("format") or e.get("format") == filters["format"])
                    and (not filters.get("country") or e.get("country") == filters["country"])
                    and (not parsed.remainder or parsed.remainder.casefold() in e.get("title", "").casefold())]
            rules = (PrivateStore(self.path, self.account).get("workspace", "queue") or {}).get("body") or {}
            scored = decide(pool, normalized, preferences, kind=kind, mood=mood, minutes=budget,
                genres=[filters["genre"]] if filters.get("genre") else [],
                minimum_score=filters["score"]+1 if "score" in filters else 0,
                year_from=filters.get("year"), year_to=filters.get("year"),
                max_units=filters.get("episodes_max", filters.get("chapters_max")),
                releasing=filters.get("status", ""), familiar=familiar, surprise=seed,
                reading_minutes=rules.get("reading_minutes", 10))
            return {"entries": scored[:1] if surprise else scored, "hasNextPage": False,
                    "profile": profile(library, preferences).most_common(5)}
        self.interpreted.setText("Your current / planned / paused library · "+(" · ".join(parsed.labels) or "All eligible titles")+
                                "\nReading time uses your configured estimate. Unknown anime runtimes are excluded when a time budget is set.")
        self.task.submit(self.generation, work)

    def add_to_queue(self):
        item = self.list.currentItem()
        if item and self.owner.controller._account_generation == self.account_generation:
            self.owner._open_organization(entry=item.data(Qt.UserRole))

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
