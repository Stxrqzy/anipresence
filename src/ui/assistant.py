"""Desktop anime assistant. Workers receive snapshots, never widgets or callable model actions."""
import copy
import threading
import uuid
from datetime import datetime
from urllib.parse import urlsplit

from PySide6.QtCore import QEvent, QRectF, QSignalBlocker, QTimer, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QMessageBox,
    QPlainTextEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from ..anime.assistant import MAX_QUESTION, answer, anime, facts, question_text
from ..anime.assistant_history import MAX_CHATS, MAX_TURNS, history
from ..anime.recommendation_engine import MODELS
from ..core.media_identity import media_id
from ..core.privacy import outbound_context
from ..core.streaming import SITES, anime_url, valid_search_template
from ..logo import logo_pixmap
from .assistant_widgets import Bubble, ChatRail, apply_icons, button, day_title, divider, icon, paint_background, stylesheet
from .details import artwork_placeholder, text
from .discover import save_taste, taste_preferences
from .poster import draw_filled_pixmap
from .tasks import LatestTask

LOCAL, OFFLINE, GEMINI = range(3)
# Feedback can sync to Companion; even queue and details dialogs can fetch artwork.
ONLINE_ACTIONS = {"details", "stream", "anilist", "plan", "queue", "like", "hide", "undo"}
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
)


def _session(controller, config):
    account = controller.active_anilist_account
    return (account, controller._account_generation, controller.privacy.epoch,
            controller.privacy.active() or config.privacy_mode)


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

    def __init__(self):
        super().__init__()
        self.setTabChangesFocus(True)
        self.setAccessibleName("Ask the anime assistant")
        self.setPlaceholderText("Ask about anime…")
        self.setToolTip("Enter to send · Shift+Enter for a new line")
        self.document().documentLayout().documentSizeChanged.connect(self.adjust_height)
        self.adjust_height()

    def adjust_height(self, *_):
        lines = min(4, max(1, self.document().lineCount()))
        self.setFixedHeight(self.fontMetrics().lineSpacing() * lines + 14)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded if lines >= 4 else Qt.ScrollBarAlwaysOff)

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
        self.setFixedSize(58, 82)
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


def _label(value, name="chatBody"):
    label = text(value, name)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return label


class _Avatar(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setAccessibleName(page.session[0] or "Default")
        self.setFixedSize(34, 34)
        page.owner._image_repaint_timer.timeout.connect(self.update)

    def paintEvent(self, event):
        if self.page._current():
            # Reuse the shell's account-checked pixmap. No network request here.
            painter = QPainter(self)
            painter.drawPixmap(self.rect(), self.page.owner.account_avatar.pixmap())


class _Notice(QLabel):
    def __init__(self):
        super().__init__()
        self.setWordWrap(True)
        self.setTextFormat(Qt.PlainText)
        self.setObjectName("chatNotice")
        self.hide()

    def setText(self, value):
        super().setText(value)
        self.setVisible(bool(value))

    def clear(self):
        self.setText("")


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
        self.setObjectName("assistantPage")
        self.collapsed = False
        self.rail_open = False
        self.theme = None
        self.shell = QHBoxLayout(self)
        self.rail = ChatRail()
        self.rail.selected.connect(self._selected)
        self.rail.delete_requested.connect(self._delete)
        self.rail.collapse.clicked.connect(self._toggle_rail)
        self.new = self.rail.new
        self.new.clicked.connect(self._new)
        self.temporary = self.rail.temporary
        self.temporary.toggled.connect(self._temporary)
        self.shell.addWidget(self.rail)
        self.main = QWidget()
        self.shell.addWidget(self.main, 1)
        body = QVBoxLayout(self.main)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(8)
        self.header = QBoxLayout(QBoxLayout.LeftToRight)
        title = QHBoxLayout()
        title.setSpacing(9)
        self.expand = button("", self._toggle_rail, glyph="rail", hint="Show chats", role="chatTool")
        title.addWidget(self.expand)
        self.spark = QLabel()
        title.addWidget(self.spark)
        labels = QVBoxLayout()
        labels.setSpacing(1)
        labels.addWidget(text("AI Assistant", "pageTitle"))
        self.profile = text("", "chatSubtitle")
        self.profile.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        labels.addWidget(self.profile)
        title.addLayout(labels, 1)
        self.header.addLayout(title, 1)
        providers = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.setAccessibleName("Assistant provider")
        self.mode.addItems(["Local + AniList", "Library only", "Gemini + AniList"])
        self.mode.currentIndexChanged.connect(self._mode_changed)
        providers.addWidget(self.mode)
        providers.addWidget(button("AI Settings", self._settings, glyph=5))
        self.header.addLayout(providers)
        body.addLayout(self.header)
        body.addWidget(divider())
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setAccessibleName("Conversation")
        body.addWidget(self.scroll, 1)
        self.notice = _Notice()
        body.addWidget(self.notice)
        compose = QFrame()
        compose.setObjectName("chatComposer")
        composer = QHBoxLayout(compose)
        composer.setContentsMargins(12, 9, 9, 9)
        composer.setSpacing(6)
        self.input = _Composer()
        self.input.submit.connect(self.send)
        self.input.textChanged.connect(self._count)
        composer.addWidget(self.input, 1)
        self.count = text("", "chatStamp")
        self.count.setWordWrap(False)
        composer.addWidget(self.count)
        self.ideas = button("", glyph="sparkles", hint="Prompt suggestions", role="chatTool", size=36)
        menu = QMenu(self.ideas)
        for label, prompt in PROMPTS:
            menu.addAction(label, lambda checked=False, q=prompt: self._prompt(q))
        self.ideas.setMenu(menu)
        composer.addWidget(self.ideas)
        self.send_button = button("", self.send, glyph="send", hint="Send message", role="chatPrimary", size=40)
        self.stop_button = button("", self.stop, glyph="stop", hint="Stop reply", role="chatPrimary", size=40)
        composer.addWidget(self.send_button)
        composer.addWidget(self.stop_button)
        body.addWidget(compose)
        self.disclosure = text("", "chatStamp")
        self.disclosure.setAlignment(Qt.AlignCenter)
        body.addWidget(self.disclosure)
        self.apply_theme()
        owner.bridge.privacy_changed.connect(self.account_changed)
        self.account_changed()

    def paintEvent(self, event):
        paint_background(self, self.theme)

    def apply_theme(self):
        from .frost import enabled
        from .theme_art import effects
        glass = enabled(self.owner)
        style = effects(self.owner.cfg.data)
        if self.theme == self.owner._applied_theme and getattr(self, "_glass", None) == (glass, style):
            return
        self.theme = self.owner._applied_theme
        self._glass = glass, style
        self.setStyleSheet(stylesheet(self.theme, glass, style))
        self.rail.light = self.theme == "light"
        self.spark.setPixmap(icon("sparkles", "#935cff").pixmap(32, 32))
        self.rail.search_icon.setIcon(icon(1, "#877d9a"))
        apply_icons(self, self.rail.light)
        self.input.adjust_height()
        self.update()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.StyleChange and hasattr(self, "theme"):
            self.apply_theme()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()

    def _toggle_rail(self):
        if self.width() < 780:
            self.rail_open = not self.rail_open
        else:
            self.collapsed = not self.collapsed
        self._arrange()

    def _arrange(self):
        width = self.width()
        narrow = width < 780
        if not narrow:
            self.rail_open = False
        shown = self.rail_open if narrow else not self.collapsed
        pad = 12 if narrow else 20
        rail_width = max(210, min(276, width // 4))
        self.shell.setContentsMargins(pad, 14, pad, 14)
        self.shell.setSpacing(pad)
        self.rail.setVisible(shown)
        self.rail.setMinimumWidth(0)
        self.rail.setMaximumWidth(16777215 if narrow else rail_width)
        if shown and not narrow:
            self.rail.setMinimumWidth(rail_width)
        self.main.setVisible(not self.rail_open)
        self.expand.setVisible(not shown)
        space = width - pad*2 - (rail_width + pad if shown else 0)
        self.header.setDirection(QBoxLayout.TopToBottom if space < (510 if shown else 550) else QBoxLayout.LeftToRight)

    def showEvent(self, event):
        super().showEvent(event)
        self.apply_theme()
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
        account, _, _, private = current
        self.profile.setText("Anime picks for " + (account or "Default"))
        self.saved = self.loading = False
        self.revision = 0
        self.records = []
        with QSignalBlocker(self.mode), QSignalBlocker(self.temporary):
            self.mode.setCurrentIndex(OFFLINE if private else LOCAL)
            self.temporary.setChecked(private)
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
        self.rail.search.clear()
        self.rail.populate([], None)
        self.scroll.setWidget(QWidget())

    def _mode_changed(self, *_):
        if self.closed:
            return
        self._sync_online_controls()
        mode = self.mode.currentIndex()
        key, model = _gemini(self.owner.cfg.data, self.session[0])
        if self.session[3]:
            message = "Private session · Library only · Chats aren’t saved"
        elif mode == GEMINI and not key:
            message = "Gemini isn’t enabled for this profile. Using local answers. Connect a key in AI settings."
        elif mode == GEMINI:
            message = (f"{model} · Send shares your question, recent Gemini exchanges and selected library facts "
                       "with Google. Quotas apply. Avoid personal details. AI can make mistakes.")
        elif mode == OFFLINE:
            message = "On this device · Using your library and taste profile"
        else:
            message = "Local answers · AniList may receive searches, filters and anime IDs"
        if not self.session[3]:
            message += " · Temporary chat" if self.temporary.isChecked() else " · History on this PC"
        self.disclosure.setText(message)

    def _sync_online_controls(self):
        online = self._online()
        site = self.owner.cfg.data.streaming_site
        for control, command in self.online_controls:
            control.setEnabled(online)
            if command == "stream":
                control.setText(f"Search on {site}" if site in SITES else "Search custom streaming site")
            if command == "details":
                control.setToolTip("View details" if online else "Switch to an online mode for details and streaming.")

    def _settings(self):
        self.owner._navigate(self.owner._settings_tab_index)
        self.owner._settings_page.reset()
        self.owner.settings_search.setText("AI Recommendations")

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
        self.rail.populate(self.records, self.identity)

    def _selected(self, identity):
        if self._current() and not self.pending and not self.loading:
            if identity != self.identity:
                chat = next((c for c in self.records if c["id"] == identity), None)
                if chat:
                    self._select(chat)
            if self.rail_open:
                self._toggle_rail()

    def _new(self):
        self.rail.search.clear()
        self._select(None)
        if self.rail_open:
            self._toggle_rail()
        self.input.setFocus()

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

    def _delete(self, identity):
        if not self._current() or not self.saved or self.loading or self.pending:
            return
        if identity:
            chat = next((c for c in self.records if c["id"] == identity), None)
            if not chat:
                return
            description = "“" + " ".join(chat["turns"][0]["question"].split())[:80] + "”"
        else:
            description = "all saved conversations"
        if self._confirm("Delete history", f"Delete {description} for {self.session[0] or 'Default'} on this PC?"):
            remaining = [c for c in self.records if c["id"] != identity] if identity else []
            self._store(remaining, deleting=not identity or identity == self.identity)

    def _controls(self):
        idle = not self.pending and not self.loading
        self.mode.setEnabled(idle and not self.session[3])
        self.temporary.setEnabled(idle and not self.session[3])
        self.rail.list.setEnabled(idle and bool(self.records))
        self.rail.search.setEnabled(bool(self.records))
        self.rail.manage.setEnabled(idle and self.saved and bool(self.records))
        self.new.setEnabled(idle)
        self.ideas.setEnabled(not self.pending)
        if self.retry:
            self.retry.setEnabled(idle)
        self.send_button.setVisible(not self.pending)
        self.stop_button.setVisible(bool(self.pending))
        self._count()

    def _count(self):
        length = len(self.input.toPlainText().strip())
        self.count.setText(f"{length}/{MAX_QUESTION}")
        self.count.setVisible(length > 0)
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
                                    allowed=allowed)
                return result if allowed() else None
            except Exception:
                return None
        self.pending = (cancelled, question, retry)
        self.started = datetime.now()
        if not retry:
            self.input.clear()
        self.notice.clear()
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
        self.retry = None
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 4, 6, 6)
        layout.setSpacing(14)
        if not self.turns and not self.pending:
            layout.addStretch()
            logo = QLabel()
            logo.setPixmap(logo_pixmap(72))
            layout.addWidget(logo, 0, Qt.AlignCenter)
            for message, role in (("What are you in the mood for?", "chatHeading"),
                                  ("Choose a suggestion to edit or ask your own question.", "chatMeta")):
                label = text(message, role)
                label.setAlignment(Qt.AlignCenter)
                layout.addWidget(label)
            prompts = QWidget()
            grid = QGridLayout(prompts)
            for i, (caption, prompt) in enumerate(PROMPTS[:4]):
                grid.addWidget(button(caption, lambda checked=False, q=prompt: self._prompt(q)), i//2, i % 2)
            layout.addWidget(prompts, 0, Qt.AlignCenter)
        day = None
        turns = self.turns[:-1] if self.pending and self.pending[2] else self.turns
        for turn in turns:
            stamp = datetime.fromtimestamp(turn["at"])
            if day != stamp.date():
                day = stamp.date()
                self._date(layout, day)
            self._question(layout, turn["question"], stamp)
            self._reply(layout, turn, stamp)
        if self.pending:
            if day != self.started.date():
                self._date(layout, self.started.date())
            self._question(layout, self.pending[1], self.started)
            layout.addWidget(text("Working on your reply…", "chatMeta"))
        layout.addStretch()
        apply_icons(host, self.rail.light)
        self.scroll.setWidget(host)
        self._sync_online_controls()
        # Wait for wrapping and scrollbar geometry. Read long answers from
        # the start of the latest exchange, rather than landing on card five.
        QTimer.singleShot(0, host, self._scroll_latest)

    def _scroll_latest(self):
        bar = self.scroll.verticalScrollBar()
        questions = self.scroll.widget().findChildren(QLabel, "chatBubble")
        bar.setValue(max(0, questions[-1].y() - 10) if questions else 0)

    def _date(self, layout, day):
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(divider(), 1)
        label = text(day_title(day), "chatStamp")
        label.setWordWrap(False)
        row.addWidget(label)
        row.addWidget(divider(), 1)
        layout.addLayout(row)

    def _question(self, layout, question, stamp):
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        message = QVBoxLayout()
        message.setSpacing(4)
        message.addWidget(Bubble(question), 0, Qt.AlignRight)
        message.addWidget(text(stamp.strftime("%H:%M"), "chatStamp"), 0, Qt.AlignRight)
        row.addLayout(message, 5)
        row.addWidget(_Avatar(self), 0, Qt.AlignTop)
        layout.addLayout(row)

    def _copy(self, turn):
        if self._current() and turn in self.turns:
            lines = [turn["text"]]
            for i, row in enumerate(turn["cards"], 1):
                lines.extend((f"{i}. {row['title']}", facts(row), row["reason"]))
            QApplication.clipboard().setText("\n".join(filter(None, lines)))
            self.notice.setText("Reply copied.")

    def _reply(self, layout, turn, stamp):
        response = QHBoxLayout()
        response.setSpacing(10)
        logo = QLabel()
        logo.setObjectName("chatLogo")
        logo.setFixedSize(38, 38)
        logo.setAlignment(Qt.AlignCenter)
        logo.setAccessibleName("AniPresence")
        logo.setPixmap(logo_pixmap(30))
        response.addWidget(logo, 0, Qt.AlignTop)
        frame = QFrame()
        frame.setObjectName("chatReply")
        chat = QVBoxLayout(frame)
        chat.setContentsMargins(15, 13, 15, 8)
        chat.setSpacing(10)
        chat.addWidget(_label(turn["text"]))
        if turn["notice"]:
            chat.addWidget(text(turn["notice"], "chatNotice"))
        for i, row in enumerate(turn["cards"], 1):
            chat.addWidget(divider())
            item = QHBoxLayout()
            item.setSpacing(10)
            item.addWidget(_Cover(self, row))
            info = QVBoxLayout()
            info.setSpacing(3)
            info.addWidget(_label(f"{i}.  {row['title']}", "chatName"))
            if detail := facts(row):
                info.addWidget(_label(detail, "chatMeta"))
            if row["reason"]:
                info.addWidget(_label(row["reason"]))
            item.addLayout(info, 1)
            tools = QHBoxLayout()
            tools.setSpacing(1)
            details = button("", lambda checked=False, r=row: self._act(r, "details"),
                             glyph="details", hint="View details", role="chatTool")
            details.setAccessibleName("Open " + row["title"])
            self.online_controls.append((details, "details"))
            tools.addWidget(details)
            more = button("", glyph="more", hint="More actions", role="chatTool")
            more.setAccessibleName("Actions for " + row["title"])
            menu = QMenu(more)
            for title, command in (("Search streaming site", "stream"), ("More like this", "similar"),
                                   ("Add to Smart Queue…", "queue"),
                                   ("Plan to watch on AniList…", "plan"),
                                   ("Open on AniList", "anilist"), ("Like this pick", "like"),
                                   ("Not interested", "hide"), ("Undo feedback", "undo")):
                option = menu.addAction(title, lambda checked=False, r=row, c=command: self._act(r, c))
                if command in ONLINE_ACTIONS:
                    self.online_controls.append((option, command))
            more.setMenu(menu)
            tools.addWidget(more)
            item.addLayout(tools)
            chat.addLayout(item)
        footer = QHBoxLayout()
        footer.setSpacing(3)
        footer.addWidget(button("", lambda: self._copy(turn), glyph="copy", hint="Copy reply", role="chatTool"))
        if turn is self.turns[-1] and not self.pending:
            self.retry = button("", self._retry, glyph=12, hint="Regenerate reply", role="chatTool")
            footer.addWidget(self.retry)
        footer.addStretch()
        attribution = text(f"{turn['provider']}  ·  {turn['source']}  ·  {stamp:%H:%M}", "chatStamp")
        attribution.setWordWrap(False)
        footer.addWidget(attribution)
        chat.addLayout(footer)
        response.addWidget(frame, 1)
        layout.addLayout(response)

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
