"""Sidebar, performance and accessibility settings."""
from PySide6.QtCore import Qt, QSignalBlocker, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QCheckBox, QPushButton, QLabel

PROFILES = {
    "balanced": {"budget": 96, "workers": 2},
    "low": {"budget": 32, "workers": 1},
    "quality": {"budget": 192, "workers": 2},
}
NAVIGATION_GROUPS = {"Explore": (0, 1, 8), "Activity": (2,), "Library": (3,), "Statistics": (4,)}


def navigation_order(cfg, top=False):
    defaults = [i for group in NAVIGATION_GROUPS.values() for i in group]
    saved = cfg.sidebar_order
    if saved in (list(range(8)), list(range(9)), [0,1,3,7,8,2,4,6,5]):
        saved = []
    if top and not saved:
        defaults.sort()
    return list(dict.fromkeys([*(i for i in saved if type(i) is int and i in defaults), *defaults]))


def accessibility_qss(enabled):
    if not enabled:
        return ""
    return """
    QPushButton, QComboBox, QLineEdit { min-height: 36px; font-size: 18px; }
    QCheckBox { font-size: 18px; spacing: 12px; min-height: 36px; }
    QPushButton:focus, QComboBox:focus, QLineEdit:focus, QListWidget:focus {
        border: 3px solid #e5ae44; }
    QScrollBar:vertical { width: 18px; }
    """


def apply_profile(owner):
    profile = PROFILES.get(owner.cfg.data.performance_profile, PROFILES["balanced"])
    owner._images.set_budget(profile["budget"]*1024*1024)
    owner._images.pool.setMaxThreadCount(profile["workers"])


def apply_navigation(owner):
    cfg = owner.cfg.data
    defaults = [i for group in NAVIGATION_GROUPS.values() for i in group]
    order = navigation_order(cfg)
    bottom = (owner._extensions_tab_index, owner._settings_tab_index, owner._log_tab_index)
    hidden = {i for i in cfg.sidebar_hidden_pages if type(i) is int and i in defaults}
    signature = tuple(order), tuple(sorted(hidden))
    if signature == getattr(owner, "_sidebar_custom_signature", None):
        return
    owner._sidebar_custom_signature = signature
    layout = owner._sidebar_layout
    brand = getattr(owner, "_brand", None)
    keep_brand = brand is not None and layout.indexOf(brand) >= 0
    while layout.count():
        layout.takeAt(0)
    if keep_brand:
        layout.addWidget(brand)
    for label in getattr(owner, "_navigation_groups", []):
        label.deleteLater()
    owner._navigation_groups = []
    previous = None
    for i in order:
        group = next(name for name, indices in NAVIGATION_GROUPS.items() if i in indices)
        if group != previous and i not in hidden:
            from .sidebar import SidebarGroup
            label = SidebarGroup(group, owner); label.setObjectName("navigationGroup")
            layout.addWidget(label); owner._navigation_groups.append(label)
            label.setVisible(owner._sidebar_target_width() != 80 and owner.height() >= 850)
            previous = group
        button = owner._nav_buttons[i]
        layout.addWidget(button); button.setVisible(i not in hidden)
    layout.addStretch(1)
    for i in bottom:
        layout.addWidget(owner._nav_buttons[i])
        owner._nav_buttons[i].show()
    layout.addSpacing(6); layout.addWidget(owner._sidebar_account)
    owner._update_header_for_width()


class ExperienceSettings(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        self.navigation = QComboBox()
        self.navigation.addItem("Navigation · Sidebar", "sidebar")
        self.navigation.addItem("Navigation · Top bar", "top")
        self.navigation.setAccessibleName("Navigation layout")
        self.navigation.setCurrentIndex(max(0, self.navigation.findData(owner.cfg.data.navigation_layout)))
        self.navigation.currentIndexChanged.connect(self.change_navigation)
        body.addWidget(self.navigation)
        privacy = QPushButton("Incognito privacy controls…"); privacy.clicked.connect(owner._open_incognito)
        body.addWidget(privacy)
        marketplace = QPushButton("Extensions"); marketplace.clicked.connect(owner._open_extensions)
        body.addWidget(marketplace)
        from .community import resources
        body.addWidget(resources(self))
        hub = QPushButton("Anime Universe · Taste DNA, Radar & collections")
        hub.clicked.connect(lambda: owner._open_anime_hub())
        body.addWidget(hub)
        mpv = QCheckBox("Track mpv · local AniPresence IPC pipe")
        mpv.setChecked(owner.cfg.data.mpv_enabled)
        mpv.toggled.connect(lambda enabled: owner.cfg.set(mpv_enabled=enabled))
        body.addWidget(mpv)
        from PySide6.QtWidgets import QLineEdit
        vlc = QCheckBox("Track VLC · local Web interface on port 8080")
        vlc.setChecked(owner.cfg.data.vlc_enabled)
        vlc.toggled.connect(lambda enabled: owner.cfg.set(vlc_enabled=enabled))
        body.addWidget(vlc)
        password = QLineEdit()
        password.setEchoMode(QLineEdit.Password)
        password.setPlaceholderText("VLC Web password")
        password.setText(owner.cfg.data.vlc_password)
        password.editingFinished.connect(lambda: owner.cfg.set(vlc_password=password.text()))
        body.addWidget(password)
        local_hint = QLabel(r"mpv: use --input-ipc-server=\\.\pipe\anipresence-mpv. VLC: enable the Web interface "
                            "on loopback. Only the parsed title is used for AniList matching. Playing local media takes priority.")
        local_hint.setWordWrap(True)
        body.addWidget(local_hint)
        touch = QComboBox()
        for label, value in (("Touch · Automatic", "automatic"), ("Touch · Always", "always"), ("Touch · Never", "never")):
            touch.addItem(label, value)
        touch.setCurrentIndex(max(0, touch.findData(owner.cfg.data.touch_mode)))
        touch.setAccessibleName("Touchscreen interaction mode")
        touch.currentIndexChanged.connect(lambda: owner._touch.configure(touch.currentData()))
        body.addWidget(touch)
        self.sidebar = QComboBox()
        for label, value in (("Responsive sidebar", "automatic"), ("Compact icons", "compact"), ("Expanded labels", "expanded")):
            self.sidebar.addItem(label, value)
        self.sidebar.setCurrentIndex(max(0, self.sidebar.findData(owner.cfg.data.sidebar_mode)))
        self.sidebar.setAccessibleName("Sidebar width")
        self.sidebar.setVisible(self.navigation.currentData() == "sidebar")
        body.addWidget(self.sidebar)
        self.sidebar.currentIndexChanged.connect(self.sidebar_changed)
        customize = QPushButton("Customize navigation order…"); customize.clicked.connect(self.customize_sidebar)
        body.addWidget(customize)
        self.performance = QComboBox()
        for label, value in (("Balanced · 96 MB image cache", "balanced"),
                             ("Low resource · 32 MB, reduced effects", "low"),
                             ("High quality · 192 MB image cache", "quality")):
            self.performance.addItem(label, value)
        self.performance.setCurrentIndex(max(0, self.performance.findData(owner.cfg.data.performance_profile)))
        self.performance.setAccessibleName("Performance profile")
        body.addWidget(self.performance)
        self.performance.currentIndexChanged.connect(self.performance_changed)
        self.speed = QComboBox()
        for speed in (50, 75, 100, 125, 150, 200):
            self.speed.addItem(f"Animation speed · {speed}%", speed)
        self.speed.setCurrentIndex(self.speed.findData(owner.cfg.data.animation_speed))
        self.speed.setAccessibleName("Animation speed")
        self.speed.currentIndexChanged.connect(lambda: owner.cfg.set(animation_speed=self.speed.currentData()))
        body.addWidget(self.speed)
        for key, label in (("resume_position", "Resume saved timestamps with Bridge"),
                           ("next_episode_prompt", "Show an up-next prompt in the last minute")):
            option = QCheckBox(label)
            option.setChecked(getattr(owner.cfg.data, key))
            option.toggled.connect(lambda enabled, name=key: owner.cfg.set(**{name: enabled}))
            body.addWidget(option)
        self.tv = QCheckBox("TV / keyboard mode")
        self.tv.setToolTip("Larger controls and visible keyboard focus.")
        self.tv.setChecked(owner.cfg.data.tv_mode); self.tv.toggled.connect(self.tv_changed)
        body.addWidget(self.tv)
        self.controller = QCheckBox("Enable XInput controller in TV mode")
        self.controller.setChecked(owner.cfg.data.controller_navigation)
        self.controller.toggled.connect(self.controller_changed); body.addWidget(self.controller)
        self.controller_status = QLabel(); self.controller_status.setWordWrap(True); body.addWidget(self.controller_status)
        self.controller_timer = QTimer(self); self.controller_timer.setInterval(1000)
        self.controller_timer.timeout.connect(self.update_controller_status)
        hint = QLabel("Tab / Shift+Tab moves focus; arrows select list items; Enter activates; Esc closes dialogs. "
                      "XInput: D-pad/stick moves, A accepts, B closes dialogs; shoulders move focus. "
                      "Input is handled only while AniPresence is the active window.")
        hint.setWordWrap(True); body.addWidget(hint)
        dashboard = QPushButton("Customize dashboard…")
        dashboard.clicked.connect(lambda: owner._cinema_overview.customize())
        body.addWidget(dashboard)
        mini = QPushButton("Open floating mini-player"); mini.clicked.connect(owner._open_mini_companion)
        body.addWidget(mini)
        backup = QPushButton("Backup & Restore"); backup.clicked.connect(owner._open_backup)
        body.addWidget(backup)

    def showEvent(self, event):
        super().showEvent(event)
        self.update_controller_status()
        self.controller_timer.start()

    def hideEvent(self, event):
        self.controller_timer.stop()
        super().hideEvent(event)

    def change_navigation(self):
        layout = self.navigation.currentData()
        self.owner.cfg.set(navigation_layout=layout)
        self.sidebar.setVisible(layout == "sidebar")
        self.owner._sync_sidebar()
        self.owner._update_header_for_width()

    def sidebar_changed(self):
        self.owner.cfg.set(sidebar_mode=self.sidebar.currentData())
        self.owner._update_header_for_width()

    def customize_sidebar(self):
        from .dashboard import NavigationEditor
        dialog = NavigationEditor(self.owner); dialog.exec(); dialog.deleteLater()

    def performance_changed(self):
        w = self.owner
        key = self.performance.currentData()
        w.cfg.set(performance_profile=key)
        if key == "low":
            w.cfg.set(smooth_animations=False, glass_effects=False, cinematic_backdrop=False, mica_backdrop=False)
            w._on_animations_changed(False)
            w._load_toggles_from_config()
            for name in ("animations_check", "glass_check"):
                widget = getattr(w, name, None)
                if widget:
                    with QSignalBlocker(widget):
                        widget.setChecked(False)
        apply_profile(w)
        w._apply_stylesheet()

    def tv_changed(self, enabled):
        self.owner.cfg.set(tv_mode=enabled)
        self.owner._apply_stylesheet()

    def controller_changed(self, enabled):
        self.owner.cfg.set(controller_navigation=enabled)
        if hasattr(self.owner, "_controller_navigation"):
            self.owner._controller_navigation.configure()

    def update_controller_status(self):
        if self.isVisible() and hasattr(self.owner, "_controller_navigation"):
            self.controller_status.setText(self.owner._controller_navigation.status)
