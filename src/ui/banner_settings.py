"""Per-profile Overview banner artwork and sizing, separate from portable layouts."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QPushButton, QSlider, QSpinBox)

from ..core.media_identity import media_id, normalized_title
from ..core.private_store import account_key
from .dialogs import ReferenceDialog
from .theme_art import import_art


def preferences(owner):
    profiles = owner.cfg.data.banner_preferences
    key = account_key(owner.controller.active_anilist_account)
    settings = profiles.get(key) if isinstance(profiles, dict) else None
    if not isinstance(settings, dict):
        return {}
    if not isinstance(settings.get("images", {}), dict):
        return dict(settings, images={})
    return settings


def artwork_key(entry):
    if media_id(entry):
        return f"anime:{media_id(entry)}"
    return "title:" + normalized_title(entry["title"]) if entry.get("title") else ""


def bounded(settings, field, default, low, high):
    value = settings.get(field)
    return max(low, min(value, high)) if type(value) is int else default


class BannerSettings(ReferenceDialog):
    def __init__(self, owner, entry):
        super().__init__(owner, "Dashboard banner", entry.get("title") or "Current profile")
        self.resize(min(owner.width()-24, 540), 410)
        self.generation = owner.controller._account_generation
        self.key = artwork_key(entry)
        self.settings = preferences(owner)
        self.images = dict(self.settings.get("images") or {})
        form = QFormLayout()
        self.height_box = QSpinBox()
        self.height_box.setRange(0, 850)
        self.height_box.setSpecialValueText("Use widget size")
        self.height_box.setSuffix(" px")
        self.height_box.setSingleStep(10)
        self.height_box.setValue(bounded(self.settings, "height", 0, 0, 850))
        self.height_box.setToolTip("Minimum height. Set to zero to use your widget size.")
        form.addRow("Minimum height", self.height_box)
        self.sliders = {}
        for name, label, default, low, high in (("brightness", "Brightness", 100, 25, 150),
                                                 ("gradient", "Gradient strength", 100, 40, 150)):
            slider = QSlider(Qt.Horizontal)
            slider.setRange(low, high)
            slider.setValue(bounded(self.settings, name, default, low, high))
            slider.setAccessibleName(label)
            self.sliders[name] = slider
            form.addRow(label, slider)
        self.ambient = QCheckBox("Match ambient color to the artwork")
        self.ambient.setChecked(self.settings.get("ambient", True))
        form.addRow(self.ambient)
        self.body.addLayout(form)
        art = QHBoxLayout()
        self.choose = QPushButton("Choose image for this anime…")
        self.choose.setEnabled(bool(self.key) and not owner.controller.privacy.active())
        self.choose.clicked.connect(self.pick)
        self.remove = QPushButton("Remove image")
        self.remove.setEnabled(self.key in self.images)
        self.remove.clicked.connect(self.clear_image)
        art.addWidget(self.choose)
        art.addWidget(self.remove)
        self.body.addLayout(art)
        actions = QHBoxLayout()
        reset = QPushButton("Reset appearance")
        reset.clicked.connect(self.reset_values)
        save = QPushButton("Save")
        save.setObjectName("primaryAction")
        save.clicked.connect(self.save)
        actions.addWidget(reset)
        actions.addStretch()
        actions.addWidget(save)
        self.body.addLayout(actions)
        owner.bridge.privacy_changed.connect(self.reject)
        owner.bridge.recent.connect(self.check_account)

    def check_account(self, *_):
        if self.owner.controller._account_generation != self.generation:
            self.reject()

    def reset_values(self):
        self.height_box.setValue(0)
        for slider in self.sliders.values():
            slider.setValue(100)
        self.ambient.setChecked(True)

    def pick(self):
        from ..config import APP_DIR
        path, _ = QFileDialog.getOpenFileName(self, "Banner artwork", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if path and self.isVisible():
            try:
                self.images[self.key] = import_art(path, APP_DIR / "banners")
            except (OSError, ValueError) as exc:
                self.notice.setText(str(exc))
                return
            self.remove.setEnabled(True)
            self.notice.setText("Image selected. Save to apply it to this anime.")

    def clear_image(self):
        self.images.pop(self.key, None)
        self.remove.setEnabled(False)
        self.notice.setText("Save to restore the original artwork.")

    def save(self):
        ctrl = self.owner.controller
        if ctrl._account_generation != self.generation:
            self.reject()
            return
        settings = {name: slider.value() for name, slider in self.sliders.items()}
        settings.update(height=self.height_box.value(), ambient=self.ambient.isChecked(), images=self.images)
        saved = self.owner.cfg.data.banner_preferences
        profiles = dict(saved) if isinstance(saved, dict) else {}
        profiles[account_key(ctrl.active_anilist_account)] = settings
        self.owner.cfg.set(banner_preferences=profiles)
        self.accept()
