"""Short-lived view of the main window's existing playback and account state."""
from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QSize, Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .sidebar import AccountPopup, colors


def position(rect, size, anchor):
    x = anchor.x() - size.width() // 2
    y = anchor.y() - size.height() - 10
    if y < rect.top():
        y = anchor.y()+10
    return QPoint(max(rect.left(), min(x, rect.right()-size.width()+1)),
                  max(rect.top(), min(y, rect.bottom()-size.height()+1)))


class TrayPanel(QFrame):
    def __init__(self, owner):
        super().__init__(owner, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.owner = owner
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAccessibleName("AniPresence quick controls")
        self.command = None
        self.timer = QTimer(self)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self.refresh)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.setDuration(125)
        self.fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fade.setStartValue(.25)
        self.fade.setEndValue(1.)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        layout.addWidget(scroll)
        self.host = QWidget()
        self.host.setObjectName("traySheet")
        scroll.setWidget(self.host)
        body = QVBoxLayout(self.host)
        body.setContentsMargins(15, 15, 15, 15)
        body.setSpacing(9)
        self.account = QPushButton()
        self.account.setIconSize(QSize(30, 30))
        self.account.clicked.connect(self.switch)
        body.addWidget(self.account)
        playback = QHBoxLayout()
        self.cover = QLabel()
        self.cover.setFixedSize(64, 94)
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        playback.addWidget(self.cover)
        info = QVBoxLayout()
        self.title, self.detail, self.source = QLabel(), QLabel(), QLabel()
        self.title.setObjectName("nowTitle")
        for label in (self.title, self.detail, self.source):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setMinimumWidth(0)
            label.setMaximumWidth(266)
            info.addWidget(label)
        playback.addLayout(info, 1)
        body.addLayout(playback)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFixedHeight(5)
        self.progress.setTextVisible(False)
        body.addWidget(self.progress)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        body.addWidget(self.status)
        grid = QGridLayout()
        body.addLayout(grid)
        self.buttons = {}
        for i, (name, text, action) in enumerate((
                ("rpc", "Discord presence", owner.rpc_check.toggle),
                ("tracking", "Detection", owner.detection_check.toggle),
                ("sync", "Auto sync", owner.anilist_sync_check.toggle),
                ("private", "Incognito", owner._toggle_incognito),
                ("clear", "Clear presence", owner.controller.clear_rpc),
                ("correct", "Correct match", lambda: self.open_main(owner._on_wrong_match)),
                ("mini", "Mini Companion", lambda: self.leave(owner._open_mini_companion)),
                ("settings", "Settings", lambda: self.open_main(lambda: owner._navigate(owner._settings_tab_index))),
                ("open", "Open AniPresence", self.open_main),
                ("quit", "Exit AniPresence", lambda: self.leave(owner._quit_app)),
                ("player", "Pause playback", self.player))):
            button = QPushButton(text)
            self.buttons[name] = button
            button.setCheckable(i < 4)
            button.setMinimumHeight(36)
            button.clicked.connect(lambda checked=False, fn=action: self.run(fn))
            grid.addWidget(button, i//2, i%2, 1, 2 if name=="player" else 1)
        self.buttons["tracking"].setToolTip("Pause detection only. Playback continues.")
        self.buttons["clear"].setToolTip("Clear the current presence once. Detection remains enabled.")

    def leave(self, fn):
        self.hide()
        fn()

    def open_main(self, action=None):
        self.leave(self.owner._animated_restore)
        if action:
            action()

    def switch(self):
        self.hide()
        menu = AccountPopup(self.owner)
        self.owner._account_menu = menu
        menu.destroyed.connect(lambda: setattr(self.owner, "_account_menu", None)
                               if self.owner._account_menu is menu else None)
        menu.present(self.account)
        menu.move(position(self.area, menu.size(), self.anchor))

    def run(self, action):
        action()
        if self.isVisible():
            self.refresh()

    def player(self):
        try:
            self.command = self.owner.controller.request_player_action("togglePause", self.generation)
        except ValueError:
            self.buttons["player"].hide()

    def present(self, anchor=None):
        self.anchor = anchor or QCursor.pos()
        screen = QApplication.screenAt(self.anchor) or self.owner.screen()
        self.area = screen.availableGeometry().adjusted(8, 8, -8, -8)
        self.theme = None
        self.generation = self.owner.controller._account_generation
        self.refresh()
        self.resize(min(392, self.area.width()), min(self.host.sizeHint().height()+4, self.area.height()))
        self.move(position(self.area, self.size(), self.anchor))
        self.show()
        self.account.setFocus()
        cfg = self.owner.cfg.data
        if cfg.smooth_animations and cfg.performance_profile != "low":
            self.fade.start()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        self.fade.stop()
        self.setWindowOpacity(1)
        self.command = None
        self.cover.clear()
        super().hideEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)

    def refresh(self):
        owner = self.owner
        ctl, cfg = owner.controller, owner.cfg.data
        if ctl._account_generation != self.generation:
            self.hide()
            return
        theme = owner._applied_theme, cfg.accent
        if theme != self.theme:
            self.theme = theme
            c = {k:v.name() for k,v in colors(owner).items()}
            if theme[0] == "oled":
                c["background"] = "#000000"
            self.setStyleSheet("""  /* tray palette */
                QScrollArea,QScrollArea>QWidget>QWidget {background:transparent;}
                QWidget#traySheet {background:%(background)s;border:1px solid %(edge)s;border-radius:15px;}
                QLabel {color:%(muted)s;background:transparent;font-size:13px;}
                QLabel#nowTitle {color:%(text)s;font-size:16px;font-weight:700;}
                QPushButton {color:%(text)s;background:%(surface)s;border:1px solid %(edge)s;
                             border-radius:9px;padding:6px;font-size:13px;}
                QPushButton:checked,QPushButton:focus,QPushButton:hover {border:1px solid %(accent)s;}
                QPushButton:disabled {color:%(muted)s;background:%(background)s;}
                QProgressBar {background:%(surface)s;border:0;}
                QProgressBar::chunk {background:%(accent)s;}
            """ % c)  # noqa: UP031
        private = ctl.privacy.active()
        row = owner._current_payload or {}
        if private or not cfg.detection_enabled or row.get("_account_generation", self.generation) != self.generation:
            row = {}
        self.account.setText((ctl.active_anilist_account or "Local profile") + "   ·   Switch account  ▾")
        self.account.setIcon(owner._sidebar_account.icon())
        title = row.get("title") or ("Incognito" if private else "Waiting for playback" if cfg.detection_enabled else "Detection paused")
        episode = row.get("episode")
        detail = f"Episode {episode} / {row.get('episodes_total') or '?'}" if episode else ""
        if row.get("episode_title"):
            detail += " · "+row["episode_title"]
        for widget, value in ((self.title,title), (self.detail,detail)):
            widget.setText(widget.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight, 254))
            widget.setToolTip(value)
        self.detail.setVisible(bool(detail))
        self.source.setText(("Paused" if row.get("paused") else "Playing") + " · " + row.get("website","")
                            if row else "Quick controls")
        duration = row.get("duration") or 0
        self.progress.setVisible(duration > 0)
        self.progress.setValue(min(1000, int(1000*(row.get("current_time") or 0)/(duration or 1))))
        url = row.get("cover_url") or row.get("cover")
        self.cover.setVisible(bool(url))
        self.cover.clear()
        if url:
            pm = owner._images.get(owner._cover_cache_path(url), 144, 216)
            if not pm.isNull():
                self.cover.setPixmap(pm.scaled(self.cover.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
        sync = getattr(owner, "_tray_sync", {})
        if sync.get("account") != ctl.active_anilist_account:
            sync = {}
        label = ("Not connected" if not cfg.anilist_access_token else "Paused" if ctl.privacy.blocked("sync")
                 else "Off" if not cfg.anilist_sync_enabled else "Retry needed" if sync.get("error")
                 else "Pending" if sync.get("pending") else "Synced" if cfg.anilist_last_sync else "Ready")
        self.status.setText(owner.discord_chip.text()+"\nAniList · "+label)
        for key, caption, on in (("rpc","Presence",cfg.rpc_enabled),("tracking","Detection",cfg.detection_enabled),
                                 ("sync","Auto sync",cfg.anilist_sync_enabled),("private","Incognito",private)):
            self.buttons[key].setChecked(on)
            self.buttons[key].setText(caption + (" · On" if on else " · Off"))
        self.buttons["correct"].setEnabled(bool(row.get("url")))
        player = self.buttons["player"]
        player.setVisible(bool(row and len(ctl._player_targets()) == 1))
        player.setText("Resume playback" if row.get("paused") else "Pause playback")
        if self.command:
            result = ctl.player_commands.result(self.command)
            if result["status"] in ("done","error"):
                self.command = None
                if result["status"] == "error":
                    self.status.setText(result["error"])
        player.setEnabled(not self.command)
