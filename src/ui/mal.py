"""MyAnimeList settings and a separate, account-bound list editor."""
import secrets
import webbrowser

from PySide6.QtCore import Qt, Signal, QSignalBlocker, QSize
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton, QSpinBox, QVBoxLayout)

from ..anime.mal import MALLogin, REDIRECT_URI, STATUSES, valid_client
from ..core.media_identity import media_id
from .dialogs import ReferenceDialog


def note(text=""):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setObjectName("subLabel")
    label.setWordWrap(True)
    return label


class MALPanel(QFrame):
    login_done = Signal(object, object)

    def __init__(self, owner):
        super().__init__()
        self.setObjectName("card")
        self.owner = owner
        self.sync = owner.controller.mal
        self.flow = self.dialog = self.bound = None
        body = QVBoxLayout(self)
        body.setContentsMargins(owner._pad, owner._pad, owner._pad, owner._pad)
        body.setSpacing(10)
        self.account = note()
        body.addWidget(self.account)
        body.addWidget(note("Register a MyAnimeList app of type “other” with this redirect URL. "
                            "Paste the client ID below for posters or account access."))
        callback = QHBoxLayout()
        uri = note(REDIRECT_URI)
        uri.setTextInteractionFlags(Qt.TextSelectableByMouse)
        callback.addWidget(uri, 1)
        copy = QPushButton("Copy URL")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(REDIRECT_URI))
        callback.addWidget(copy)
        register = QPushButton("Register app")
        register.clicked.connect(lambda: webbrowser.open("https://myanimelist.net/apiconfig"))
        callback.addWidget(register)
        body.addLayout(callback)
        self.client = QLineEdit(owner.cfg.data.mal_client_id)
        self.client.setPlaceholderText("MyAnimeList client ID · 32 characters")
        self.client.setAccessibleName("MyAnimeList client ID")
        self.client.editingFinished.connect(self.save_client)
        body.addWidget(self.client)
        buttons = QHBoxLayout()
        self.connect_button = QPushButton("Connect MAL")
        self.connect_button.clicked.connect(self.login)
        self.disconnect_button = QPushButton("Disconnect")
        self.disconnect_button.clicked.connect(self.unlink)
        self.open_button = QPushButton("Open MAL list")
        self.open_button.clicked.connect(lambda: self.open_list())
        for button in (self.connect_button, self.open_button, self.disconnect_button):
            buttons.addWidget(button)
        buttons.addStretch()
        body.addLayout(buttons)
        self.auto = QCheckBox("Sync watched episodes to MyAnimeList")
        self.auto.toggled.connect(self.toggle)
        body.addWidget(self.auto)
        body.addWidget(note("After 90% measured playback, advance MAL progress for matched episodes. "
                            "AniList sync is separate. To use MAL posters, choose MyAnimeList in Artwork & metadata."))
        self.status = note()
        body.addWidget(self.status)
        self.login_done.connect(self.finish)
        owner.bridge.mal_status.connect(self.receive)
        self.refresh()

    def save_client(self):
        value = self.client.text().strip()
        if value and not valid_client(value):
            self.status.setText("Use the 32-character client ID, not a client secret.")
            return False
        if value != self.owner.cfg.data.mal_client_id:
            self.owner.cfg.set(mal_client_id=value)
            self.owner._artwork.configure(self.owner.cfg.data.tmdb_credential, mal_client_id=value)
            self.owner._refresh_artwork_views()
            self.status.setText("Client ID saved." if value else "Client ID removed.")
        return True

    def cancel(self):
        if self.flow:
            self.flow.cancel()
            self.flow = None
        if self.dialog:
            self.dialog.reject()

    def refresh(self):
        binding = self.sync.binding()
        if self.bound != binding:
            self.cancel()
            self.bound = binding
            self.status.clear()
        item = self.sync.session()
        paused = self.owner.controller.privacy.blocked("sync")
        profile = self.owner.controller.active_anilist_account or "Default"
        name = item.get("name", "Not connected")
        count = len(item.get("pending", {}))
        self.account.setText(f"{profile}  ·  MyAnimeList: {name}" + (f"  ·  {count} pending" if count else ""))
        self.connect_button.setVisible(not item)
        self.connect_button.setText("Cancel login" if self.flow else "Connect MAL")
        self.connect_button.setEnabled(not paused)
        self.client.setEnabled(not self.flow and not item)
        self.open_button.setEnabled(bool(item) and not paused)
        self.disconnect_button.setVisible(bool(item))
        with QSignalBlocker(self.auto):
            self.auto.setChecked(bool(item.get("enabled")))
        self.auto.setEnabled(bool(item) and not paused)
        if paused:
            self.status.setText("Incognito has paused synchronization.")

    def toggle(self, checked):
        if self.bound == self.sync.binding():
            self.sync.enable(checked)
            self.sync.tick()
        self.refresh()

    def unlink(self):
        if self.bound == self.sync.binding():
            self.sync.disconnect(self.owner.controller.active_anilist_account)
        self.refresh()

    def login(self):
        if self.flow:
            self.cancel()
            self.status.clear()
            self.refresh()
            return
        if not self.save_client():
            return
        binding = self.sync.binding()
        try:
            flow = MALLogin(self.owner.cfg.data.mal_client_id,
                            lambda result: self.login_done.emit(flow, result))
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self.bound, self.flow = binding, flow
        self.refresh()
        self.status.setText("Approve access in your browser within three minutes.")
        flow.start()
        if not webbrowser.open(flow.launch_url):
            self.cancel()
            self.refresh()
            self.status.setText("Could not open your browser. Try again.")

    def finish(self, flow, result):
        if self.flow is not flow:
            return
        self.flow = None
        message = result.get("message")
        if not message:
            try:
                self.sync.connect(self.bound, result["session"])
                message = "Connected. Open your MAL list or enable automatic progress updates."
            except (ValueError, OSError) as exc:
                message = str(exc)
        self.refresh()
        self.status.setText(message)

    def receive(self, event):
        if event["binding"] != self.sync.binding():
            return
        self.refresh()
        self.status.setText(event.get("error") or event.get("message", ""))

    def open_list(self, entry=None):
        self.refresh()
        if not self.sync.session() or self.owner.controller.privacy.blocked("sync"):
            self.owner._navigate(self.owner._settings_tab_index)
            section = self.owner._mal_section
            self.owner._settings_page.open_control(section, section.toggle)
            return
        if self.dialog:
            self.dialog.raise_()
            return
        dialog = self.dialog = MALList(self.owner, entry)
        dialog.finished.connect(self.closed)
        dialog.open()
        dialog.reload()

    def closed(self):
        self.dialog.deleteLater()
        self.dialog = None


class MALList(ReferenceDialog):
    def __init__(self, owner, entry):
        self.sync = owner.controller.mal
        super().__init__(owner, "MyAnimeList", f"Editing {self.sync.session()['name']} · Changes apply only to MAL.")
        self.bound, self.entry = self.sync.binding(), entry
        self.request = None
        self.rows = {}
        self.resize(690, 350 if entry else 600)
        tools = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by title")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        self.search.setVisible(not entry)
        tools.addWidget(self.search, 1)
        self.refresh = QPushButton("Refresh")
        self.refresh.clicked.connect(self.reload)
        tools.addWidget(self.refresh)
        self.body.addLayout(tools)
        self.list = QListWidget()
        self.list.setVisible(not entry)
        self.list.currentItemChanged.connect(self.select)
        self.body.addWidget(self.list, 1)
        self.title = note()
        self.body.addWidget(self.title)
        edit = QHBoxLayout()
        self.state = QComboBox()
        self.state.setAccessibleName("MAL list status")
        for status, label in STATUSES.items():
            self.state.addItem(label, status)
        self.progress = QSpinBox()
        self.progress.setPrefix("Ep ")
        self.progress.setAccessibleName("Episodes watched")
        self.save = QPushButton("Save to MAL")
        self.save.clicked.connect(self.apply)
        edit.addWidget(self.state, 1)
        edit.addWidget(self.progress, 1)
        edit.addWidget(self.save)
        self.body.addLayout(edit)
        self.state.currentIndexChanged.connect(self.completed)
        self.feedback = note()
        self.body.addWidget(self.feedback)
        self.select(None)
        owner.bridge.mal_status.connect(self.receive)

    def start(self, action, **params):
        if self.bound != self.sync.binding():
            self.reject()
            return
        self.request = secrets.token_hex(8)
        if not self.sync.submit(action, request=self.request, **params):
            self.feedback.setText("Sync is busy or paused. Try again shortly.")
            self.request = None
            return
        self.feedback.setText("Saving…" if action == "edit" else "Loading MyAnimeList…")
        for control in (self.refresh, self.save, self.state, self.progress, self.list, self.search):
            control.setEnabled(False)

    def reload(self):
        if self.entry:
            self.start("anime", identity=self.entry.get("mal_id"), anilist_id=media_id(self.entry))
        else:
            self.start("library")

    def receive(self, event):
        if event.get("request") != self.request or not self.request:
            return
        if self.bound != self.sync.binding():
            self.reject()
            return
        self.request = None
        for control in (self.refresh, self.list, self.search):
            control.setEnabled(True)
        self.feedback.setText(event.get("error") or event.get("message", ""))
        if event.get("error"):
            self.select(self.list.currentItem())
            return
        if "rows" in event:
            self.rows = event["rows"]
        else:
            row = event["row"]
            self.rows[row["id"]] = row
        self.filter()

    def filter(self):
        previous = self.current and self.current["id"]
        query = self.search.text().strip().casefold()
        self.list.clear()
        index = 0
        for row in self.rows.values():
            if query not in row["title"].casefold():
                continue
            if row["id"] == previous:
                index = self.list.count()
            status = STATUSES.get(row["status"], "New")
            item = QListWidgetItem(f"  {row['title']}    ·    {status}    ·    {row['progress']} / {row['total'] or '?'}")
            item.setSizeHint(QSize(0, 42))
            item.setData(Qt.UserRole, row)
            self.list.addItem(item)
        self.list.setCurrentRow(index)
        self.select(self.list.currentItem())

    def select(self, item):
        self.current = row = item.data(Qt.UserRole) if item else None
        for control in (self.save, self.progress, self.state):
            control.setEnabled(bool(row) and not self.request)
        self.title.setText(row["title"] if row else "No title selected")
        if row:
            with QSignalBlocker(self.state):
                self.state.setCurrentIndex(max(0, self.state.findData(row["status"])))
            self.progress.setMaximum(row["total"] or 99999)
            self.progress.setSuffix(f" / {row['total']}" if row["total"] else "")
            self.progress.setValue(row["progress"])

    def completed(self):
        if self.current and self.state.currentData() == "completed" and self.current["total"]:
            self.progress.setValue(self.current["total"])

    def apply(self):
        if self.current:
            self.start("edit", expected=self.current, status=self.state.currentData(), progress=self.progress.value())
