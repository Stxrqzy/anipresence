"""Desktop anime assistant. Workers receive snapshots, never widgets or callable model actions."""
import copy
import threading
import uuid
from datetime import datetime
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QRectF, QSignalBlocker, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QMenu, QMessageBox, QPlainTextEdit,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from ..anime.assistant import MAX_QUESTION, answer, anime, facts, question_text
from ..anime.assistant_history import MAX_CHATS, MAX_TURNS, history
from ..anime.recommendation_engine import MODELS
from ..core.media_identity import media_id
from ..core.privacy import outbound_context
from ..core.spoilers import level_for
from ..core.streaming import SITES, anime_url, valid_search_template
from .cinema import action
from .details import artwork_placeholder, text
from .discover import save_taste, taste_preferences
from .poster import draw_filled_pixmap
from .tasks import LatestTask

LOCAL, OFFLINE, GEMINI = range(3)
# Feedback can sync to Companion; even queue and details dialogs can fetch artwork.
ONLINE_ACTIONS = {"details", "stream", "anilist", "order", "plan", "queue", "like", "hide", "undo"}
PROMPTS = (
    ("Pick for me", "What anime should I watch next?"),
    ("My taste", "Analyze my taste"),
    ("Plan tonight", "Plan a 60 minute session"),
    ("Continue watching", "What should I continue?"),
    ("Airing soon", "What’s airing next?"),
    ("Hidden gems", "Recommend hidden gems"),
    ("Cozy picks", "Find short cozy anime"),
    ("A comparison", "Compare Frieren and Violet Evergarden"),
    ("Similar titles", "Anime like Cowboy Bebop"),
    ("Watch order", "Watch order for Fullmetal Alchemist"),
)


def _session(controller, config):
    account = controller.active_anilist_account
    return (account, controller._account_generation, controller.privacy.epoch,
            controller.privacy.active() or config.privacy_mode, level_for(config, account))


def _gemini(config, account):
    settings = config.recommendation_settings.get(account.casefold(), {})
    key = config.gemini_keys.get(account.casefold(), "") if settings.get("enabled") else ""
    return key, settings.get("model", MODELS[0])


def _library(owner):
    """A stale widget can still contain another profile's list during an account transition."""
    controller = owner.controller
    account = controller.active_anilist_account
    payload = getattr(owner, "_last_library_payload", None) or {}
    if (getattr(owner, "_library_account_generation", None) == controller._account_generation
            and payload.get("username", "") == account and not payload.get("message")):
        return [dict(row) for row in owner._library_modern.entries]
    log = getattr(controller, "watchlog", None)
    if log is not None and log.account == account:
        return [dict(row) for rows in log.anilist_sections().values() for row in rows]
    return []


class _Composer(QPlainTextEdit):
    submit = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
            if not event.isAutoRepeat():
                self.submit.emit()
            event.accept()
        else:
            super().keyPressEvent(event)


class _Cover(QWidget):
    """Use the shared, bounded poster loader only for visible, online cards."""
    def __init__(self, page, row):
        super().__init__()
        self.page = page
        self.url = row.get("cover")
        self.setFixedSize(68, 96)
        self.setAccessibleName("Cover for " + row["title"])
        if self.url:
            page.owner._image_repaint_timer.timeout.connect(self.update)
            page.mode.currentIndexChanged.connect(self.update)

    def paintEvent(self, event):
        owner = self.page.owner
        painter = QPainter(self)
        area = QRectF(self.rect())
        if self.url and self.page._current():
            path = owner._cover_cache_path(self.url)
            if path.is_file():
                pixmap = owner._images.get(path, 136, 192)
                if not pixmap.isNull():
                    draw_filled_pixmap(painter, area, pixmap, 8)
                    return
            elif self.page._online():
                owner._request_library_poster(self.url)
        artwork_placeholder(painter, area, owner._applied_theme == "light")


def _label(value, name="subLabel"):
    label = text(value, name)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return label


class AssistantPage(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.closed = False
        self.session = None
        self.pending = None
        self.saved = False
        self.loading = False
        self.pending_plan = None
        self.task = LatestTask(self)
        self.task.completed.connect(self._receive)
        self.storage = LatestTask(self)
        self.storage.completed.connect(self._stored)
        self.setObjectName("surfaceContent")
        body = QVBoxLayout(self)
        body.setContentsMargins(20, 12, 20, 14)
        body.setSpacing(10)
        head = QHBoxLayout()
        self.profile = _label("", "pageTitle")
        head.addWidget(self.profile, 1)
        self.mode = QComboBox()
        self.mode.setAccessibleName("Assistant provider")
        self.mode.addItems(["Local + AniList", "Library only", "Gemini + AniList"])
        self.mode.currentIndexChanged.connect(self._mode_changed)
        head.addWidget(self.mode)
        head.addWidget(action("AI settings", self._settings, "ghost"))
        body.addLayout(head)
        bar = QHBoxLayout()
        self.chats = QComboBox()
        self.chats.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.chats.setAccessibleName("Conversation history")
        self.chats.currentIndexChanged.connect(self._selected)
        bar.addWidget(self.chats, 1)
        self.new = action("New chat", self._new)
        bar.addWidget(self.new)
        self.manage = action("History", lambda: None, "ghost")
        menu = QMenu(self.manage)
        self.remove = menu.addAction("Delete this chat…", lambda: self._delete(False))
        self.clear = menu.addAction("Clear all chats…", lambda: self._delete(True))
        self.manage.setMenu(menu)
        bar.addWidget(self.manage)
        self.temporary = QCheckBox("Temporary")
        self.temporary.setToolTip("Start a fresh conversation without reading or writing saved chats.")
        self.temporary.toggled.connect(self._temporary)
        self.safe = QCheckBox("Spoiler guard")
        self.safe.setToolTip("Use verified metadata only. Your account’s spoiler protection takes priority.")
        self.safe.toggled.connect(self._guard)
        body.addLayout(bar)
        self.bar = bar
        self.options = QHBoxLayout()
        body.addLayout(self.options)
        self.narrow = None
        self.disclosure = text()
        body.addWidget(self.disclosure)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setAccessibleName("Conversation")
        body.addWidget(self.scroll, 1)
        self.notice = text()
        body.addWidget(self.notice)
        suggestions = QHBoxLayout()
        for label, prompt in PROMPTS[:3]:
            suggestions.addWidget(action(label, lambda checked=False, q=prompt: self._prompt(q)))
        extra = action("Ideas", lambda: None, "ghost")
        menu = QMenu(extra)
        for label, prompt in PROMPTS[3:]:
            menu.addAction(label, lambda checked=False, q=prompt: self._prompt(q))
        extra.setMenu(menu)
        suggestions.addWidget(extra)
        suggestions.addStretch()
        self.retry = action("Retry", self._retry, "ghost")
        suggestions.addWidget(self.retry)
        body.addLayout(suggestions)
        composer = QHBoxLayout()
        self.input = _Composer()
        self.input.setAccessibleName("Ask the anime assistant")
        self.input.setPlaceholderText("Ask about anime…   Enter to send · Shift+Enter for a new line")
        self.input.setFixedHeight(max(68, self.fontMetrics().height()*3+16))
        self.input.submit.connect(self.send)
        self.input.textChanged.connect(self._count)
        composer.addWidget(self.input, 1)
        controls = QVBoxLayout()
        self.send_button = action("Send", self.send, "cinemaPrimary")
        self.stop_button = action("Stop", self.stop)
        self.count = text()
        self.count.setAlignment(Qt.AlignCenter)
        for widget in (self.send_button, self.stop_button, self.count):
            controls.addWidget(widget)
        composer.addLayout(controls)
        body.addLayout(composer)
        owner.bridge.privacy_changed.connect(self.account_changed)
        self.account_changed()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = event.size().width() < 690
        if narrow != self.narrow:
            self.narrow = narrow
            target = self.options if narrow else self.bar
            for control in (self.temporary, self.safe):
                target.addWidget(control)
            self.profile.setObjectName("cardHeading" if narrow else "pageTitle")
            self.profile.style().unpolish(self.profile)
            self.profile.style().polish(self.profile)

    def showEvent(self, event):
        super().showEvent(event)
        self.account_changed()

    def _current(self):
        return not self.closed and self.session == _session(self.owner.controller, self.owner.cfg.data)

    def _online(self):
        return self.mode.currentIndex() != OFFLINE and not self.session[3] and self._current()

    def account_changed(self, *_):
        if self.closed:
            return
        # MainWindow preserves this page across a UI rebuild but resets bridge connections.
        self.owner.bridge.library_changed.connect(self._library_changed, Qt.UniqueConnection)
        current = _session(self.owner.controller, self.owner.cfg.data)
        if current == self.session:
            self._mode_changed()
            self._load()
            return
        self._cancel()
        self.storage.cancel_pending()
        self.session = current
        self.pending_plan = None
        account, _, _, private, level = current
        self.profile.setText("AI Assistant  ·  " + (account or "Default"))
        self.saved = self.loading = False
        self.revision = 0
        self.records = []
        with QSignalBlocker(self.mode), QSignalBlocker(self.temporary), QSignalBlocker(self.safe):
            self.mode.setCurrentIndex(OFFLINE if private else LOCAL)
            self.temporary.setChecked(private)
            self.safe.setChecked(level != "off")
        self._new()
        self._mode_changed()
        self._load()

    def shutdown(self):
        self.closed = True
        self._cancel()
        self.storage.cancel_pending()
        self.input.clear()
        self.records = self.turns = []
        self.online_controls = []
        self.chats.clear()
        self.scroll.setWidget(QWidget())

    def _mode_changed(self, *_):
        if self.closed:
            return
        self._sync_online_controls()
        mode = self.mode.currentIndex()
        key, model = _gemini(self.owner.cfg.data, self.session[0])
        if self.session[3]:
            message = "Private session · Library only. Gemini and saved chats are off."
        elif mode == GEMINI and not key:
            message = "Gemini isn’t enabled for this profile. Using local answers. Connect a key in AI settings."
        elif mode == GEMINI:
            message = (f"{model} · Send shares your question, recent Gemini exchanges and selected library facts "
                       "with Google. Quotas apply. Avoid personal details. AI can make mistakes.")
            if self.safe.isChecked():
                message += " Spoiler guard uses Gemini only to select titles."
        elif mode == OFFLINE:
            message = "On this device · Answers use your saved anime library and taste profile."
        else:
            message = "Local answers · AniList may receive title searches, filters and anime IDs. No chat sent to Google."
        if not self.temporary.isChecked():
            message += " History on this PC · up to 16 chats."
        self.disclosure.setText(message)

    def _sync_online_controls(self):
        online = self._online()
        site = self.owner.cfg.data.streaming_site
        for control, command in self.online_controls:
            control.setEnabled(online)
            if command == "stream":
                control.setText(f"Search on {site}" if site in SITES else "Search custom streaming site")
            if command == "details":
                control.setToolTip("" if online else "Switch to an online mode for details and streaming.")

    def _settings(self):
        self.owner._navigate(self.owner._settings_tab_index)
        self.owner.settings_search.setText("AI Recommendations")

    def _guard(self, *_):
        if self._current():
            self._mode_changed()
            self._render()

    def _temporary(self, *_):
        if not self._current():
            self.account_changed()
            return
        self.records = []
        self.saved = False
        self._new()
        self._mode_changed()
        self._load()

    def _load(self):
        if (not self.closed and self.isVisible() and not self.saved and not self.loading
                and not self.temporary.isChecked()):
            self._store(None)

    def _store(self, chats, deleting=False):
        session = self.session
        ctl, cfg = self.owner.controller, self.owner.cfg
        path, revision = ctl.private_path, self.revision
        self.loading = True
        self._controls()
        if chats is None:
            self.notice.setText("Opening your conversations…")
        def work():
            return history(path, session[0], lambda: session == _session(ctl, cfg.data) and not session[3],
                           chats=chats, revision=revision)
        self.storage.submit((session, chats is None, deleting), work)

    def _stored(self, token, result):
        session, reading, deleting = token
        if session != self.session or not self._current():
            return
        self.loading = False
        if "revision" not in result:
            self.saved = False
            self.notice.setText("History unavailable. Changes weren’t saved. Reopen this page to reload.")
            self._controls()
            return
        self.saved = True
        self.revision, self.records = result["revision"], result["chats"]
        if reading or deleting:
            self._select(self.records[0] if self.records else None)
        else:
            self._sync_chats()
            self._controls()

    def _sync_chats(self):
        with QSignalBlocker(self.chats):
            self.chats.clear()
            for chat in self.records:
                first, last = chat["turns"][0], chat["turns"][-1]
                date = datetime.fromtimestamp(last["at"]).strftime("%d %b")
                self.chats.addItem(f"{date}  ·  " + " ".join(first["question"].split())[:65], chat["id"])
            if self.chats.findData(self.identity) < 0:
                self.chats.insertItem(0, "Temporary chat" if self.temporary.isChecked() else "New conversation", self.identity)
            self.chats.setCurrentIndex(self.chats.findData(self.identity))

    def _selected(self, index):
        if self._current() and index >= 0:
            identity = self.chats.itemData(index)
            self._select(next((r for r in self.records if r["id"] == identity), None))

    def _new(self):
        self._select(None)

    def _select(self, chat):
        self.identity = chat["id"] if chat else uuid.uuid4().hex
        self.turns = list(chat["turns"]) if chat else []
        self.input.clear()
        self.notice.clear()
        self._sync_chats()
        self._render()
        self._controls()

    def _confirm(self, title, message):
        session, identity = self.session, self.identity
        dialog = QMessageBox(QMessageBox.Question, title, "", QMessageBox.Yes | QMessageBox.Cancel, self)
        dialog.setTextFormat(Qt.PlainText)
        dialog.setText(message)
        dialog.setDefaultButton(QMessageBox.Cancel)
        ok = dialog.exec() == QMessageBox.Yes
        dialog.deleteLater()
        return ok and self._current() and session == self.session and self.identity == identity

    def _delete(self, all_chats):
        if not self._current() or not self.saved or self.loading or self.pending:
            return
        description = "all saved conversations" if all_chats else "this conversation"
        if self._confirm("Delete history", f"Delete {description} for {self.session[0] or 'Default'} on this PC?"):
            self._store([] if all_chats else [c for c in self.records if c["id"] != self.identity], deleting=True)

    def _controls(self):
        idle = not self.pending and not self.loading
        self.mode.setEnabled(idle and not self.session[3])
        self.safe.setEnabled(idle and self.session[4] == "off")
        self.temporary.setEnabled(idle and not self.session[3])
        self.chats.setEnabled(idle and bool(self.records))
        self.manage.setEnabled(idle and self.saved and bool(self.records))
        self.remove.setEnabled(any(c["id"] == self.identity for c in self.records))
        self.new.setEnabled(idle)
        self.retry.setVisible(bool(self.turns))
        self.retry.setEnabled(idle)
        self.send_button.setVisible(not self.pending)
        self.stop_button.setVisible(bool(self.pending))
        self._count()

    def _count(self):
        length = len(self.input.toPlainText().strip())
        self.count.setText(f"{length}/{MAX_QUESTION}")
        self.send_button.setEnabled(not self.pending and not self.loading and 0 < length <= MAX_QUESTION)

    def _prompt(self, question):
        if not self.pending and self._current():
            self.input.setPlainText(question)
            self.input.setFocus()
            self.input.selectAll()

    def _retry(self):
        if self.turns:
            self._ask(self.turns[-1]["question"], retry=True)

    def send(self):
        self._ask(self.input.toPlainText())

    def _ask(self, question, retry=False):
        if not self._current():
            self.account_changed()
            return
        if self.pending or self.loading:
            return
        try:
            question = question_text(question)
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        session = self.session
        ctl, cfg = self.owner.controller, self.owner.cfg
        mode = self.mode.currentIndex()
        online = mode != OFFLINE and not session[3]
        key, model = _gemini(cfg.data, session[0]) if online and mode == GEMINI else ("", MODELS[0])
        library, prefs = _library(self.owner), copy.deepcopy(taste_preferences(self.owner))
        protected = self.safe.isChecked() or session[4] != "off"
        previous = self.turns[:-1] if retry else self.turns[:]
        cancelled = threading.Event()
        def allowed():
            return (not cancelled.is_set() and session == _session(ctl, cfg.data)
                    and (not key or (key, model) == _gemini(cfg.data, session[0])))
        def work():
            if not allowed():
                return None
            try:
                with outbound_context(ctl.privacy, session[2], "cloud" if online else "assistant"):
                    result = answer(question, library, prefs, previous, online=online, key=key, model=model,
                                    protected=protected, allowed=allowed)
                return result if allowed() else None
            except Exception:
                return None
        self.pending = (cancelled, question, retry)
        if not retry:
            self.input.clear()
        self.notice.setText("Choosing anime with Gemini…" if key else "Checking anime and your preferences…")
        self._controls()
        self._render()
        self.task.submit(cancelled, work)

    def _cancel(self):
        if self.pending:
            self.pending[0].set()
            self.pending = None
        self.task.cancel_pending()

    def stop(self):
        if self.pending and self._current():
            _, question, retry = self.pending
            self._cancel()
            if not retry and not self.input.toPlainText():
                self.input.setPlainText(question)
            self.notice.setText("Stopped. This turn wasn’t saved.")
            self._controls()
            self._render()

    def _receive(self, token, result):
        if not self.pending or token is not self.pending[0]:
            return
        if not self._current():
            self.account_changed()
            return
        _, question, retry = self.pending
        self.pending = None
        if not result or "error" in result:
            self.notice.setText("I couldn’t finish that reply. Check your settings or try Library only.")
            if not retry and not self.input.toPlainText():
                self.input.setPlainText(question)
        else:
            if retry:
                self.turns.pop()
            self.turns = [*self.turns, result][-MAX_TURNS:]
            self.notice.clear()
            if self.saved and not self.temporary.isChecked():
                chats = [{"id": self.identity, "turns": self.turns}]
                chats.extend(c for c in self.records if c["id"] != self.identity)
                self._store(chats[:MAX_CHATS])
            elif not self.temporary.isChecked():
                self.notice.setText("History is unavailable. This chat is in memory only.")
        self._render()
        self._controls()

    def _render(self):
        self.online_controls = []
        host = QWidget()
        host.setObjectName("surfaceContent")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 6, 10, 6)
        layout.setSpacing(12)
        if not self.turns and not self.pending:
            layout.addStretch()
            layout.addWidget(text("What are you in the mood for?", "cardHeading"))
            layout.addWidget(text("Compare two shows, explore your taste or build a plan for tonight. "
                                  "Pick a prompt below to edit it before sending."))
            layout.addWidget(text("Try “Recommend short finished fantasy without horror” or "
                                  "“Watch order for Cowboy Bebop”."))
            layout.addStretch()
        for turn in self.turns:
            self._turn(layout, turn)
        if self.pending:
            layout.addWidget(_label("You   ·   " + self.pending[1], "cardHeading"))
            layout.addWidget(text("Working on your reply…"))
        layout.addStretch()
        self.scroll.setWidget(host)
        self._sync_online_controls()
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _turn(self, layout, turn):
        layout.addWidget(_label("You   ·   " + turn["question"], "cardHeading"))
        frame = QFrame()
        frame.setObjectName("card")
        chat = QVBoxLayout(frame)
        head = QHBoxLayout()
        stamp = datetime.fromtimestamp(turn["at"]).strftime("%H:%M")
        head.addWidget(text(f"{turn['provider']}  ·  {turn['source']}  ·  {stamp}"), 1)
        guarded = self.safe.isChecked() and not turn["protected"] and turn["provider"] == "Gemini"
        reply = "Previous Gemini commentary hidden by Spoiler guard." if guarded else turn["text"]
        content = "\n".join([reply, *(r["title"] + " · " + facts(r) for r in turn["cards"])])
        head.addWidget(action("Copy", lambda: QApplication.clipboard().setText(content), "ghost"))
        chat.addLayout(head)
        chat.addWidget(_label(reply, "detailSynopsis"))
        if turn["notice"]:
            chat.addWidget(text(turn["notice"]))
        for i, row in enumerate(turn["cards"], 1):
            item = QHBoxLayout()
            item.addWidget(_Cover(self, row))
            info = QVBoxLayout()
            info.addWidget(_label(f"{i}.  {row['title']}", "cardHeading"))
            if detail := facts(row):
                info.addWidget(_label(detail))
            if row["reason"]:
                info.addWidget(_label(row["reason"]))
            item.addLayout(info, 1)
            details = action("Details", lambda checked=False, r=row: self._act(r, "details"))
            details.setAccessibleName("Open " + row["title"])
            self.online_controls.append((details, "details"))
            item.addWidget(details)
            more = action("Actions", lambda: None, "ghost")
            more.setAccessibleName("Actions for " + row["title"])
            menu = QMenu(more)
            for title, command in (("Search streaming site", "stream"), ("More like this", "similar"),
                                   ("Add to Smart Queue…", "queue"),
                                   ("Plan to watch on AniList…", "plan"), ("Watch order", "order"),
                                   ("Open on AniList", "anilist"), ("Like this pick", "like"),
                                   ("Not interested", "hide"), ("Undo feedback", "undo")):
                option = menu.addAction(title, lambda checked=False, r=row, c=command: self._act(r, c))
                if command in ONLINE_ACTIONS:
                    self.online_controls.append((option, command))
            more.setMenu(menu)
            item.addWidget(more)
            chat.addLayout(item)
        layout.addWidget(frame)

    def _act(self, row, command):
        if not self._current() or row not in [r for t in self.turns for r in t["cards"]]:
            return
        if command in ONLINE_ACTIONS and not self._online():
            self.notice.setText("Switch to an online mode for this action.")
            return
        entry = anime(row)
        if not entry:
            return
        identity, name = media_id(entry), entry["title"]
        ctl, config = self.owner.controller, self.owner.cfg.data
        account = self.session[0]
        current = next((e for e in _library(self.owner) if media_id(e) == identity), None)
        if current is not None:
            entry = anime(current)
            if not entry:
                return
        if command == "details":
            self.owner._open_anime(entry)
        elif command == "stream":
            site, custom = config.streaming_site, config.streaming_search_url
            try:
                if site == "Custom":
                    parts = urlsplit(custom)
                    if not valid_search_template(custom) or parts.username is not None or "{query}" in parts.netloc:
                        raise ValueError()
                elif site not in SITES:
                    raise ValueError()
                # Pass a title only: never resume an arbitrary saved episode or use a model URL.
                url = QUrl(anime_url({"title": entry["title"]}, site, custom))
                if not url.isValid() or url.scheme() not in ("http", "https") or not url.host():
                    raise ValueError()
                if not QDesktopServices.openUrl(url):
                    self.notice.setText("Couldn’t open your browser.")
            except (TypeError, ValueError):
                self.notice.setText("Check the streaming destination in Settings.")
        elif command == "anilist":
            QDesktopServices.openUrl(QUrl(f"https://anilist.co/anime/{identity}"))
        elif command == "order":
            from .franchise import FranchiseDialog
            dialog = FranchiseDialog(self.owner, entry)
            dialog.exec()
            dialog.deleteLater()
        elif command == "similar":
            self._prompt("More like " + name)
        elif self.session[3]:
            self.notice.setText("Saving actions are off in a private session.")
        elif command == "queue":
            if self._confirm("Smart Queue", f"Add {name} to this profile’s Smart Queue?"):
                self.owner._open_organization(entry=entry)
        elif command == "plan":
            if self.pending_plan:
                self.notice.setText("An AniList change is still in progress.")
            elif current:
                self.notice.setText("Already in your library. Open Details to edit its status.")
            elif (not account or not config.anilist_access_token or config.anilist_sync_account.casefold() != account.casefold()):
                self.notice.setText("Connect this AniList account in Settings to edit its library.")
            elif self._confirm("Plan to watch", f"Set {name} to Plan to watch on AniList for {account}?"):
                if any(media_id(e) == identity for e in _library(self.owner)):
                    self.notice.setText("This title is already listed. Refresh your library.")
                    return
                self.pending_plan = identity
                self.notice.setText("Updating AniList…")
                ctl.change_library_status(entry, "PLANNING")
        elif command in ("like", "hide", "undo"):
            prefs = dict(taste_preferences(self.owner))
            votes = dict(prefs.get("feedback", {}))
            if command == "undo":
                votes.pop(str(identity), None)
            else:
                votes[str(identity)] = {"vote": command, "genres": entry.get("genres", [])}
            try:
                save_taste(self.owner, dict(prefs, feedback=votes))
                self.notice.setText("Feedback updated for this profile.")
            except (ValueError, OSError):
                self.notice.setText("Couldn’t save your feedback.")

    @Slot(dict)
    def _library_changed(self, result):
        if (self._current() and self.pending_plan and result.get("account") == self.session[0]
                and result.get("media_id") == self.pending_plan and not result.get("loading")
                and result.get("_privacy_epoch") == self.session[2]):
            self.pending_plan = None
            confirmed = (result.get("result") or {}).get("status") == "PLANNING"
            self.notice.setText("Added to Plan to watch." if confirmed and not result.get("error")
                                else "AniList couldn’t confirm the change. Refresh Library to check.")
