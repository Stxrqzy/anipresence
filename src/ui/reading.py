"""Account-scoped reading library with asynchronous storage and catalogue work."""
import webbrowser
import uuid

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLineEdit,
                               QComboBox, QListWidgetItem, QPlainTextEdit, QCheckBox,
                               QStackedWidget)

from .cinema import Page, action
from .details import Hero, Artwork, text
from .library import PosterGrid
from .tasks import LatestTask
from ..anime.reading import ReadingClient
from ..core.media import MediaKey
from ..core.reading import ReadingLibrary, safe_reading_url
from ..config import APP_DIR

STATUS_LABELS = (("CURRENT", "Reading"), ("REPEATING", "Rereading"), ("PLANNING", "Plan to read"),
                 ("COMPLETED", "Completed"), ("PAUSED", "On hold"), ("DROPPED", "Dropped"))


class ReadingPage(QWidget):
    def __init__(self):
        super().__init__()
        self.generation = 0
        self.entries = []
        self.entry = {}
        self.account = None
        self.page = 1
        self.mode = "local"
        self.busy = False
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0)
        self.pages = QStackedWidget(); layout.addWidget(self.pages)
        self.library_page = Page(); self.pages.addWidget(self.library_page)
        body = self.library_page.body
        body.addWidget(text("A new chapter awaits.", "cinemaHeroTitle"))
        body.addWidget(text("Manga, manhwa, manhua & novels · Metadata from AniList", "cinemaMuted"))
        controls = QGridLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Find a title in your library or AniList")
        self.search.setAccessibleName("Reading title search")
        self.search.returnPressed.connect(self.search_catalogue)
        controls.addWidget(self.search, 0, 0)
        controls.addWidget(action("Search AniList", self.search_catalogue), 0, 1)
        self.filter = QComboBox()
        for label, value in (("All reading", ""), ("Continue Reading", "continue"), ("Reading queue", "queue"),
                             *((label, value) for value, label in STATUS_LABELS)):
            self.filter.addItem(label, value)
        self.filter.currentIndexChanged.connect(self.filter_changed)
        controls.addWidget(self.filter, 1, 0, 1, 2)
        controls.addWidget(action("Local library", self.refresh), 2, 0)
        controls.addWidget(action("Refresh AniList", self.import_library), 2, 1)
        controls.addWidget(action("Insights & Wrapped", lambda: self.window()._open_insights()), 3, 0)
        controls.addWidget(action("Find a read", lambda: self.window()._open_smart_search("MANGA")), 3, 1)
        controls.addWidget(action("Smart Queue & collections", lambda: self.window()._open_organization()), 4, 0, 1, 2)
        body.addLayout(controls)
        self.notice = text("Your reading library is stored privately on this device.", "cinemaMuted")
        body.addWidget(self.notice)
        preferences = QWidget(); options = QVBoxLayout(preferences); options.setContentsMargins(0, 0, 0, 0)
        self.measure = QCheckBox("Measure foreground reading")
        self.measure.setToolTip("Uses the browser extension on explicitly saved reader URLs.")
        self.measure.toggled.connect(lambda enabled: self.window().cfg.set(reading_measurement_enabled=enabled))
        options.addWidget(self.measure)
        self.presence = QCheckBox("Share focused reading in Discord / Vencord")
        self.presence.toggled.connect(lambda enabled: self.window().cfg.set(reading_presence_enabled=enabled))
        options.addWidget(self.presence)
        self.overlay_toggle = QCheckBox("Show anime / reading browser overlay")
        self.overlay_toggle.toggled.connect(lambda enabled: self.window().cfg.set(browser_overlay_enabled=enabled))
        options.addWidget(self.overlay_toggle)
        self.skip_metadata = QCheckBox("Offer validated AniSkip intervals")
        self.skip_metadata.setToolTip("Opening, ending and recap timings require an exact media, episode and duration match.")
        self.skip_metadata.toggled.connect(lambda enabled: self.window().cfg.set(aniskip_enabled=enabled))
        options.addWidget(self.skip_metadata)
        self.auto_skip = QCheckBox("Automatically skip validated intervals")
        self.auto_skip.setToolTip("Off by default; requires the overlay and validated AniSkip metadata.")
        self.auto_skip.toggled.connect(lambda enabled: self.window().cfg.set(automatic_skipping=enabled))
        options.addWidget(self.auto_skip)
        options.addWidget(action("Reset hidden overlay sites", lambda: self.window().cfg.set(browser_overlay_exclusions=[])))
        from .settings import SettingsSection
        self.options = SettingsSection("Reading & browser options", preferences)
        body.addWidget(self.options)
        self.measured = text("", "cinemaMuted"); body.addWidget(self.measured)
        self.grid = PosterGrid()
        self.grid.itemClicked.connect(lambda item: self.open(item.data(Qt.UserRole)))
        self.grid.itemActivated.connect(lambda item: self.open(item.data(Qt.UserRole)))
        self.grid.status_requested.connect(lambda entry, _: self.open(entry))
        body.addWidget(self.grid, 1)
        paging = QHBoxLayout()
        self.previous = action("Previous page", lambda: self.change_page(-1))
        self.next = action("Next page", lambda: self.change_page(1))
        paging.addWidget(self.previous); paging.addStretch(); paging.addWidget(self.next)
        body.addLayout(paging)
        self.detail_page = Page(); self.pages.addWidget(self.detail_page)
        detail = self.detail_page.body
        detail.addWidget(action("← Reading library", self.back))
        self.hero = Hero(); self.hero.setMinimumHeight(250)
        hero_layout = QHBoxLayout(self.hero)
        self.cover = Artwork(); self.cover.setFixedSize(120, 180)
        hero_layout.addWidget(self.cover)
        titles = QVBoxLayout()
        self.title = text("", "cinemaHeroTitle"); self.facts = text("", "cinemaMuted")
        self.facts.setStyleSheet("color:#eeeeee;background:rgba(0,0,0,155);border-radius:8px;padding:6px;")
        titles.addWidget(self.title); titles.addWidget(self.facts)
        hero_layout.addLayout(titles, 1); detail.addWidget(self.hero)
        self.synopsis = text(""); self.synopsis.hide()
        detail.addWidget(action("Show / hide synopsis", lambda: self.synopsis.setVisible(not self.synopsis.isVisible())))
        detail.addWidget(self.synopsis)
        self.authors = text(""); detail.addWidget(self.authors)
        editor = QGridLayout()
        self.chapter = QLineEdit(); self.chapter.setMaxLength(80)
        self.volume = QLineEdit(); self.volume.setMaxLength(80)
        self.status = QComboBox()
        for value, label in STATUS_LABELS:
            self.status.addItem(label, value)
        for column, (label, widget) in enumerate((("Chapter / special", self.chapter), ("Volume", self.volume),
                                                 ("List status", self.status))):
            widget.setAccessibleName(label)
            editor.addWidget(text(label), 0, column); editor.addWidget(widget, 1, column)
        detail.addLayout(editor)
        detail.addWidget(text("Decimal and special chapters stay local. Only whole-number progress can sync to AniList.", "cinemaMuted"))
        self.destination = QLineEdit(); self.destination.setPlaceholderText("Optional reader URL for Continue Reading")
        self.destination.setAccessibleName("Reader destination URL"); detail.addWidget(self.destination)
        self.note = QPlainTextEdit(); self.note.setPlaceholderText("Private reading notes")
        self.note.setAccessibleName("Private reading notes"); self.note.setMaximumHeight(130); detail.addWidget(self.note)
        self.reveal_notes = action("Reveal private reading note", lambda: (self.note.show(), self.reveal_notes.hide()))
        detail.addWidget(self.reveal_notes)
        self.queued = QCheckBox("Keep in my reading queue"); detail.addWidget(self.queued)
        self.sync = QCheckBox("Sync whole-number progress and status to AniList")
        detail.addWidget(self.sync)
        buttons = QGridLayout()
        self.save_button = action("Save reading progress", self.save, "cinemaPrimary")
        self.resume_button = action("Continue reading", self.resume)
        buttons.addWidget(self.save_button, 0, 0); buttons.addWidget(self.resume_button, 0, 1)
        buttons.addWidget(action("View on AniList", self.anilist), 1, 0, 1, 2)
        buttons.addWidget(action("Add to Smart Queue", lambda: self.window()._open_organization(entry=self.entry)
                                 if self.entry else None), 2, 0, 1, 2)
        detail.addLayout(buttons)
        extras = QHBoxLayout()
        extras.addWidget(action("Private journal", self.open_journal))
        extras.addWidget(action("Cross-media franchise", self.open_franchise))
        detail.addLayout(extras)
        detail.addWidget(action("Scene bookmarks", lambda: self.window()._open_bookmarks(dict(self.entry, media_type="MANGA"))
                                if self.entry else None))
        completions = QHBoxLayout()
        completions.addWidget(action("Confirm chapter read", self.confirm_chapter))
        completions.addWidget(action("Record a reread", lambda: self.confirm_chapter(repeat=True)))
        detail.addLayout(completions)
        self.feedback = text(""); detail.addWidget(self.feedback)
        self.relations = QVBoxLayout(); detail.addLayout(self.relations)
        detail.addStretch()
        self.task = LatestTask(self); self.task.completed.connect(self.receive)
        self.write_task = LatestTask(self); self.write_task.completed.connect(self.saved)
        self.sync_task = LatestTask(self); self.sync_task.completed.connect(self.sync_finished)
        self.completion_task = LatestTask(self); self.completion_task.completed.connect(self.completed)
        self.sync_timer = QTimer(self); self.sync_timer.setInterval(60_000)
        self.sync_timer.timeout.connect(self.retry_pending); self.sync_timer.start()
        self.measure_timer = QTimer(self); self.measure_timer.setInterval(3000)
        self.measure_timer.timeout.connect(self.refresh_measurement); self.measure_timer.start()
        self.search_timer = QTimer(self); self.search_timer.setSingleShot(True); self.search_timer.setInterval(250)
        self.search_timer.timeout.connect(self.filter_changed)
        self.search.textChanged.connect(lambda: self.search_timer.start() if self.mode == "local" else None)

    def context(self):
        w = self.window()
        account = w.controller.active_anilist_account
        generation = w.controller._account_generation
        token = w.cfg.data.anilist_sessions.get(account.casefold(), "")
        if not token and w.cfg.data.anilist_sync_account.casefold() == account.casefold():
            token = w.cfg.data.anilist_access_token
        captured_token = token
        privacy_epoch = w.controller.privacy.epoch
        current = lambda: (w.controller._account_generation == generation
                           and w.controller.privacy.epoch == privacy_epoch
                           and w.controller.active_anilist_account == account
                           and (w.cfg.data.anilist_sessions.get(account.casefold(), "")
                                or (w.cfg.data.anilist_access_token
                                    if w.cfg.data.anilist_sync_account.casefold() == account.casefold() else "")) == captured_token)
        return account, token, current

    @staticmethod
    def library(account):
        return ReadingLibrary(APP_DIR / "private.sqlite3", account)

    def invalidate(self):
        self.generation += 1; self.task.cancel_pending()
        self.search_timer.stop()
        self.entries = []; self.entry = {}; self.grid.clear()
        self.title.clear(); self.facts.clear(); self.note.clear(); self.feedback.clear()
        self.chapter.clear(); self.volume.clear(); self.destination.clear()
        self.authors.clear(); self.synopsis.clear()
        from .cinema import clear
        clear(self.relations)
        self.cover.url = ""; self.hero.url = ""; self.pages.setCurrentIndex(0)
        self.account = None

    def request(self, operation, work):
        self.generation += 1
        self.notice.setText("Loading…")
        self.task.submit((self.generation, operation, self.window().controller.privacy.epoch), work)

    def refresh(self):
        self.measure.setChecked(self.window().cfg.data.reading_measurement_enabled)
        self.presence.setChecked(self.window().cfg.data.reading_presence_enabled)
        self.overlay_toggle.setChecked(self.window().cfg.data.browser_overlay_enabled)
        self.skip_metadata.setChecked(self.window().cfg.data.aniskip_enabled)
        self.auto_skip.setChecked(self.window().cfg.data.automatic_skipping)
        self.pages.setCurrentIndex(0); self.mode = "local"; self.page = 1
        account, _, current = self.context(); self.account = account
        self.load_page()

    def search_catalogue(self):
        self.mode = "catalogue"; self.page = 1; self.load_page()

    def import_library(self):
        self.mode = "remote"; self.page = 1; self.load_page()

    def change_page(self, delta):
        self.page = max(1, self.page+delta); self.load_page()

    def filter_changed(self):
        if self.mode == "local":
            self.page = 1; self.load_page()
        else:
            self.render()

    def load_page(self):
        account, token, current = self.context()
        mode, page, search = self.mode, self.page, self.search.text()
        status = self.filter.currentData()
        hide_adult = self.window().cfg.data.hide_adult_content
        if mode == "remote" and not account:
            self.notice.setText("Select an AniList account in Settings to load its reading list."); return
        def work():
            if not current():
                return {}
            if mode == "local":
                return self.library(account).page(search, status, hide_adult, page)
            client = ReadingClient(access_token=token if mode == "remote" else "")
            try:
                result = client.library_page(account, page) if mode == "remote" else client.catalogue(search, page, hide_adult)
                if mode == "remote" and current():
                    self.library(account).import_page(result["entries"], current)
                return result
            finally:
                client._session.close()
        self.request("entries", work)

    def receive(self, token, result):
        if len(token) > 2 and token[2] != self.window().controller.privacy.epoch:
            return
        if token[0] != self.generation:
            return
        if result.get("error"):
            self.notice.setText(result["error"]); self.feedback.setText(result["error"]); return
        if token[1] == "details":
            self.render_details(result["entry"]); return
        self.entries = result.get("entries", [])
        self.previous.setEnabled(self.page > 1); self.next.setEnabled(bool(result.get("more")))
        self.render()

    def render(self):
        self.grid.clear()
        status = self.filter.currentData()
        hide_adult = self.window().cfg.data.hide_adult_content
        query = self.search.text().strip().casefold() if self.mode == "local" else ""
        rows = [e for e in self.entries if not (hide_adult and e.get("is_adult"))
                and (not query or query in " ".join([e.get("title", ""), *e.get("aliases", [])]).casefold())
                and (not status or (status == "queue" and e.get("queued"))
                     or (status == "continue" and e.get("list_status") in ("CURRENT", "REPEATING"))
                     or e.get("list_status") == status)]
        for row in rows:
            row = dict(row, suggestion_reason=f"Chapter {row.get('chapter') or row.get('progress') or '—'} · {row.get('format') or 'Reading'}")
            item = QListWidgetItem(row["title"]); item.setData(Qt.UserRole, row)
            item.setToolTip(row["title"]); self.grid.addItem(item)
        self.notice.setText(f"{len(rows)} titles on page {self.page} · AniList metadata · Private notes stay on this device."
                            if rows else "No titles here yet. Search AniList to add a title, or change the filter.")
        self.grid.reflow()

    def open(self, entry):
        account, _, current = self.context()
        self.account = account
        copied = dict(entry)
        def work():
            stored = self.library(account).store.get("reading", MediaKey("MANGA", copied["anilist_id"]).key)
            if stored:
                return {"entry": dict(stored["body"], revision=stored["revision"])}
            if "chapters" not in copied:
                client = ReadingClient()
                try:
                    copied.update(client.details(copied["anilist_id"]))
                finally:
                    client._session.close()
            return {"entry": dict(copied, revision=0)}
        self.request("details", lambda: work() if current() else {"entry": {}})

    def render_details(self, entry):
        if not entry:
            return
        from .cinema import clear
        self.entry = entry; self.pages.setCurrentIndex(1)
        self.title.setText(entry["title"])
        self.cover.url = entry.get("cover") or ""; self.cover.update()
        self.hero.url = entry.get("banner_url") or entry.get("cover") or ""; self.hero.update()
        self.facts.setText(f"{entry.get('format') or 'Reading'} · {entry.get('chapters') or 'Unknown'} chapters · "
                           f"{entry.get('volumes') or 'Unknown'} volumes\n{', '.join(entry.get('genres') or [])}")
        self.authors.setText(" · ".join(f"{a['name']} ({a['role']})" for a in entry.get("authors") or []) or "Creator credits unavailable.")
        self.synopsis.setText(entry.get("description") or "Synopsis unavailable."); self.synopsis.hide()
        self.chapter.setText(str(entry.get("chapter", entry.get("progress") or "")))
        self.volume.setText(str(entry.get("volume", entry.get("progress_volumes") or "")))
        self.status.setCurrentIndex(max(0, self.status.findData(entry.get("list_status") or "PLANNING")))
        self.note.setPlainText(entry.get("note") or "")
        from .spoilers import policy
        hidden_note = bool(entry.get("note") and policy(self.window()).hides("note", annotated=True))
        self.note.setVisible(not hidden_note); self.reveal_notes.setVisible(hidden_note)
        self.destination.setText(entry.get("url") or "")
        self.queued.setChecked(bool(entry.get("queued"))); self.sync.setChecked(False)
        self.feedback.setText(f"Last observed AniList progress: {entry.get('progress', 0)} chapters · "
                              f"{entry.get('progress_volumes', 0)} volumes. "
                              "Review this snapshot before explicitly syncing a different local value.")
        self.resume_button.setEnabled(safe_reading_url(entry.get("url") or ""))
        clear(self.relations)
        for related in entry.get("related") or []:
            if self.window().cfg.data.hide_adult_content and related.get("is_adult"):
                continue
            self.relations.addWidget(action(f"{related['relation'].replace('_', ' ').title()} · {related['title']}",
                                            lambda checked=False, row=related: self.window()._open_anime(row)))

    def save(self):
        if self.busy or not self.entry:
            return
        account, token, current = self.context()
        if account != self.account:
            self.invalidate(); return
        entry = dict(self.entry)
        values = dict(chapter=self.chapter.text(), volume=self.volume.text(), status=self.status.currentData(),
                      note=self.note.toPlainText(), url=self.destination.text().strip(), queued=self.queued.isChecked(),
                      sync=self.sync.isChecked(), expected=entry.get("revision", 0))
        if values["sync"] and not token:
            self.feedback.setText("Connect this AniList account in Settings before enabling sync."); return
        self.busy = True; self.save_button.setEnabled(False)
        self.feedback.setText("Saving…")
        generation = self.generation
        def work():
            if not current():
                raise ValueError("Reading account changed")
            library = self.library(account)
            library.save(entry, **values)
            result = library.sync(token, current) if values["sync"] else {"synced": 0, "errors": []}
            stored = library.store.get("reading", MediaKey("MANGA", entry["anilist_id"]).key)
            return dict(result, entry=dict(stored["body"], revision=stored["revision"]))
        self.write_task.submit((generation, account, self.window().controller.privacy.epoch), work)

    def saved(self, token, result):
        self.busy = False; self.save_button.setEnabled(True)
        if token != (self.generation, self.context()[0], self.window().controller.privacy.epoch):
            return
        if result.get("error"):
            self.feedback.setText(result["error"]); return
        self.render_details(result["entry"])
        self.feedback.setText("Saved locally. " + ("Synced to AniList." if result["synced"] else "")
                              + " ".join(result["errors"]))

    def back(self):
        self.refresh()

    def resume(self):
        url = self.entry.get("url") or ""
        if safe_reading_url(url):
            webbrowser.open(url)

    def anilist(self):
        if self.entry:
            webbrowser.open(f"https://anilist.co/manga/{self.entry['anilist_id']}")

    def open_journal(self):
        if self.entry:
            from .journal import JournalDialog
            dialog = JournalDialog(self.window(), self.entry)
            dialog.exec(); dialog.deleteLater()

    def open_franchise(self):
        if self.entry:
            from .franchise import FranchiseDialog
            dialog = FranchiseDialog(self.window(), self.entry)
            dialog.exec(); dialog.deleteLater()

    def confirm_chapter(self, repeat=False):
        if not self.entry or self.completion_task.running:
            return
        account, _, current = self.context()
        if account != self.account:
            return
        identity, chapter, volume = self.entry["anilist_id"], self.chapter.text(), self.volume.text()
        repeat_id = uuid.uuid4().hex if repeat else None
        def work():
            if not current():
                raise ValueError("Reading account changed")
            self.library(account).complete(identity, chapter, volume, repeat_id)
            return {"message": "Reread recorded." if repeat else "Chapter confirmed. Reconfirming it will not duplicate completion."}
        self.completion_task.submit((self.generation, account, self.window().controller.privacy.epoch), work)

    def completed(self, token, result):
        if token == (self.generation, self.context()[0], self.window().controller.privacy.epoch):
            self.feedback.setText(result.get("error") or result["message"]+" Measured time and AniList progress are separate.")

    def retry_pending(self):
        if self.busy or self.sync_task.running or not (APP_DIR / "private.sqlite3").exists():
            return
        account, token, current = self.context()
        if not account or not token:
            return
        self.sync_task.submit((self.generation, account, self.window().controller.privacy.epoch),
                              lambda: self.library(account).sync(token, current))

    def sync_finished(self, token, result):
        if token != (self.generation, self.context()[0], self.window().controller.privacy.epoch):
            return
        if result.get("error") or result.get("errors"):
            self.notice.setText(result.get("error") or " · ".join(result["errors"]))
        elif result.get("synced"):
            self.notice.setText(f"Synced {result['synced']} queued reading changes to AniList.")

    def refresh_measurement(self):
        if not self.isVisible():
            return
        enabled = self.window().cfg.data.reading_measurement_enabled
        self.measured.setVisible(enabled)
        if not enabled:
            return
        state = self.window().controller.reading_state
        if state and state.get("generation") != self.window().controller._account_generation:
            state = None
        if state:
            self.measured.setText(f"Reading {state['entry']['title']} · Chapter {state['chapter'] or 'unknown'} · "
                                  f"{int(state['seconds'])}s measured"
                                  + (" · Reached the end; confirm progress in details." if state["completion_suggested"] else ""))
        else:
            self.measured.setText("Reading measurement waits for a saved reader URL, a focused tab and recent interaction.")
