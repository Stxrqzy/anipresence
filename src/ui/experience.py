"""Small, explicit experience controls shared by all layouts."""
from PySide6.QtCore import Qt, QSignalBlocker, QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QCheckBox, QPushButton, QLabel

PROFILES = {
    "balanced": {"budget": 96, "workers": 2},
    "low": {"budget": 32, "workers": 1},
    "quality": {"budget": 192, "workers": 2},
}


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
    order = list(dict.fromkeys([*(i for i in cfg.sidebar_order if type(i) is int and 0 <= i < len(owner._nav_buttons)),
                               *range(len(owner._nav_buttons))]))
    hidden = {i for i in cfg.sidebar_hidden_pages if type(i) is int and i != owner._settings_tab_index}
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
    for i in order:
        if not cfg.sidebar_order and i == owner._settings_tab_index:
            layout.addStretch(1)
        button = owner._nav_buttons[i]
        layout.addWidget(button); button.setVisible(i not in hidden)
    if cfg.sidebar_order:
        layout.addStretch(1)
    layout.addSpacing(14); layout.addWidget(owner._sidebar_account)
    bar = owner._cinema_nav.layout()
    for button in owner._cinema_nav_buttons:
        bar.removeWidget(button)
    for position, i in enumerate(order):
        button = owner._cinema_nav_buttons[i]
        bar.insertWidget(position, button); button.setVisible(i not in hidden)


class ExperienceSettings(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        self.sidebar = QComboBox()
        for label, value in (("Responsive sidebar", "automatic"), ("Compact icons", "compact"), ("Expanded labels", "expanded")):
            self.sidebar.addItem(label, value)
        self.sidebar.setCurrentIndex(max(0, self.sidebar.findData(owner.cfg.data.sidebar_mode)))
        self.sidebar.setAccessibleName("Sidebar width")
        body.addWidget(self.sidebar)
        self.sidebar.currentIndexChanged.connect(self.sidebar_changed)
        customize = QPushButton("Customize sidebar order…"); customize.clicked.connect(self.customize_sidebar)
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
        self.tv = QCheckBox("TV / keyboard mode")
        self.tv.setToolTip("Larger controls and visible keyboard focus.")
        self.tv.setChecked(owner.cfg.data.tv_mode); self.tv.toggled.connect(self.tv_changed)
        body.addWidget(self.tv)
        self.controller = QCheckBox("Enable XInput controller in TV mode")
        self.controller.setChecked(owner.cfg.data.controller_navigation)
        self.controller.toggled.connect(self.controller_changed); body.addWidget(self.controller)
        self.controller_status = QLabel(); self.controller_status.setWordWrap(True); body.addWidget(self.controller_status)
        self.controller_timer = QTimer(self); self.controller_timer.setInterval(1000)
        self.controller_timer.timeout.connect(self.update_controller_status); self.controller_timer.start()
        hint = QLabel("Tab / Shift+Tab moves focus; arrows select list items; Enter activates; Esc closes dialogs. "
                      "XInput: D-pad/stick moves, A accepts, B closes dialogs; shoulders move focus. "
                      "Input is handled only while AniPresence is the active window.")
        hint.setWordWrap(True); body.addWidget(hint)
        dashboard = QPushButton("Customize V3 dashboard…")
        dashboard.clicked.connect(lambda: owner._cinema_overview.customize())
        body.addWidget(dashboard)
        for field, label in (("spoiler_protection", "Protect unwatched episode spoilers"),
                             ("spoiler_synopsis", "Hide title synopses"),
                             ("spoiler_episode_titles", "Hide unwatched episode titles"),
                             ("spoiler_episode_images", "Hide unwatched episode artwork"),
                             ("spoiler_episode_descriptions", "Hide unwatched episode descriptions")):
            checkbox = QCheckBox(label); checkbox.setChecked(getattr(owner.cfg.data, field))
            checkbox.toggled.connect(lambda enabled, key=field: owner.cfg.set(**{key: enabled}))
            body.addWidget(checkbox)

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
