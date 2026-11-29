"""Saved custom themes with independent banner and sidebar artwork."""
import uuid

from PySide6.QtCore import Qt, QRectF, QSize, QSignalBlocker
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QComboBox, QDialog, QLineEdit, QColorDialog, QFileDialog,
                               QDialogButtonBox)

from .theme_art import PALETTES, theme_art, theme_definition, read_art, import_art
from .v3_widgets import illustrated_surface


class ThemePreview(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setMinimumHeight(178)
        self.setMinimumWidth(0)

    def paintEvent(self, event):
        e = self.editor
        p = QPainter(self)
        sidebar = QRectF(0, 0, 66, self.height())
        banner = QRectF(74, 0, self.width()-74, 90)
        for rect, role in ((sidebar, "sidebar"), (banner, "top_banner")):
            art = e.images.get(role)
            if art is None:
                art = theme_art(e.base, sidebar=role == "sidebar")
            rendered = illustrated_surface(QSize(int(rect.width()), int(rect.height())), self.devicePixelRatioF(),
                                            e.base, e.accent, e.owner._applied_theme, art, role == "sidebar")
            p.drawPixmap(rect.topLeft(), rendered)
        p.setPen(QColor("#26232c" if e.owner._applied_theme == "light" else "#f3f1f7"))
        p.drawText(banner.adjusted(16, 0, -10, 0), Qt.AlignVCenter, e.name.text() or "My theme")
        p.drawText(QRectF(90, 102, self.width()-100, 60), Qt.TextWordWrap,
                   "Your artwork, framed by quiet surfaces.\nPreview of the top banner and sidebar.")
        p.setPen(Qt.NoPen); p.setBrush(QColor(e.accent))
        p.drawRoundedRect(QRectF(12, 46, 42, 5), 2, 2)
        p.end()


class ThemeEditor(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setObjectName("themeEditor")
        self.setWindowTitle("Customize theme")
        self.resize(560, 590)
        definition = theme_definition(owner.cfg.data)
        self.key = owner.cfg.data.artwork_theme if owner.cfg.data.artwork_theme.startswith("custom:") else ""
        self.base = definition.get("base", "Midnight Violet")
        self.accent = owner.cfg.data.accent
        self.paths = {role: definition.get(role, "") for role in ("top_banner", "sidebar")}
        self.images = {role: theme_art(self.base, sidebar=role == "sidebar", custom=definition) for role in self.paths}
        layout = QVBoxLayout(self); layout.setSpacing(12)
        title = QLabel("Make it yours"); title.setObjectName("cardHeading"); layout.addWidget(title)
        self.name = QLineEdit(definition.get("name", "My theme") if self.key else "My " + self.base)
        self.name.setMaxLength(60); self.name.setAccessibleName("Theme name")
        layout.addWidget(QLabel("Theme name")); layout.addWidget(self.name)
        self.preview = ThemePreview(self); layout.addWidget(self.preview)
        self.name.textChanged.connect(self.preview.update)
        row = QHBoxLayout()
        row.addWidget(QLabel("Fallback artwork"))
        self.base_combo = QComboBox(); self.base_combo.addItems(PALETTES)
        self.base_combo.setCurrentText(self.base); self.base_combo.currentTextChanged.connect(self.change_base)
        row.addWidget(self.base_combo, 1)
        self.color = QPushButton("Accent color…"); self.color.clicked.connect(self.choose_color); row.addWidget(self.color)
        layout.addLayout(row)
        self.labels = {}
        for role, title in (("top_banner", "Top banner"), ("sidebar", "Sidebar art")):
            row = QHBoxLayout()
            label = QLabel(title); label.setMinimumWidth(80); row.addWidget(label)
            pick = QPushButton("Choose image…"); pick.clicked.connect(lambda checked=False, r=role: self.choose_image(r))
            pick.setAccessibleName("Choose " + title.lower()); row.addWidget(pick, 1)
            reset = QPushButton("Reset"); reset.setToolTip("Use the fallback theme's artwork")
            reset.clicked.connect(lambda checked=False, r=role: self.reset_image(r)); row.addWidget(reset)
            layout.addLayout(row)
            self.labels[role] = QLabel(); self.labels[role].setWordWrap(True)
            self.labels[role].setObjectName("subLabel"); layout.addWidget(self.labels[role])
        hint = QLabel("PNG, JPEG or WebP. Wide banners and portrait sidebars work best. Images are copied into AniPresence when saved.")
        hint.setWordWrap(True); hint.setObjectName("subLabel"); layout.addWidget(hint)
        self.message = QLabel(); self.message.setWordWrap(True); layout.addWidget(self.message)
        portable = QHBoxLayout()
        import_button = QPushButton("Import theme…"); import_button.clicked.connect(self.import_portable)
        export_button = QPushButton("Export theme…"); export_button.clicked.connect(self.export_portable)
        portable.addWidget(import_button); portable.addWidget(export_button); layout.addLayout(portable)
        from .tasks import LatestTask
        self.portable_task = LatestTask(self); self.portable_task.completed.connect(self.portable_result)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Save && apply")
        buttons.accepted.connect(self.save); buttons.rejected.connect(self.reject)
        if self.key:
            copy = buttons.addButton("Save as new", QDialogButtonBox.ActionRole)
            copy.clicked.connect(lambda: self.save(as_new=True))
            delete = buttons.addButton("Delete theme", QDialogButtonBox.DestructiveRole)
            delete.clicked.connect(self.delete)
        layout.addWidget(buttons)
        self.refresh()

    def refresh(self):
        from pathlib import Path
        for role, label in self.labels.items():
            label.setText(Path(self.paths[role]).name if self.paths[role] else "Using " + self.base)
        self.color.setStyleSheet(f"border: 2px solid {self.accent};")
        self.preview.update()

    def import_portable(self):
        if self.portable_task.running:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import portable theme", "", "AniPresence theme (*.json)")
        if path:
            from .theme_portable import import_theme
            directory = self.owner.cfg.path.parent
            self.message.setText("Validating theme and artwork…")
            self.portable_task.submit("import", lambda: import_theme(path, directory))

    def export_portable(self):
        if self.portable_task.running:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export portable theme", "theme.json", "JSON (*.json)")
        if path:
            from .theme_portable import export_theme
            definition = dict(name=self.name.text(), base=self.base, accent=self.accent, **self.paths)
            def work():
                export_theme(definition, path)
                return {"message": "Theme exported with embedded artwork."}
            self.portable_task.submit("export", work)

    def portable_result(self, operation, result):
        if result.get("error"):
            self.message.setText(result["error"]); return
        if operation == "import":
            self.name.setText(result["name"]); self.base = result["base"]; self.accent = result["accent"]
            self.base_combo.setCurrentText(self.base); self.key = ""
            self.paths = {role: result.get(role, "") for role in ("top_banner", "sidebar")}
            self.images = {role: theme_art(self.base, sidebar=role == "sidebar", custom=result) for role in self.paths}
            self.refresh(); self.message.setText("Theme imported into this draft. Save & apply to use it.")
        else:
            self.message.setText(result["message"])

    def change_base(self, name):
        self.base = name
        for role in self.paths:
            if not self.paths[role]:
                self.images[role] = theme_art(name, sidebar=role == "sidebar")
        self.refresh()

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.accent), self, "Theme accent")
        if color.isValid():
            self.accent = color.name(); self.refresh()

    def choose_image(self, role):
        path, _ = QFileDialog.getOpenFileName(self, "Choose theme artwork", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        try:
            self.images[role] = QPixmap.fromImage(read_art(path))
        except (ValueError, OSError) as exc:
            self.message.setText(str(exc)); return
        self.paths[role] = path; self.message.clear(); self.refresh()

    def reset_image(self, role):
        self.paths[role] = ""
        self.images[role] = theme_art(self.base, sidebar=role == "sidebar")
        self.refresh()

    def save(self, as_new=False):
        name = self.name.text().strip()
        if not name:
            self.message.setText("Give your theme a name."); return
        definition = {"name": name, "base": self.base, "accent": self.accent}
        try:
            for role, path in self.paths.items():
                definition[role] = import_art(path, self.owner.cfg.path.parent) if path else ""
        except (OSError, ValueError) as exc:
            self.message.setText(str(exc)); return
        key = self.key if self.key and not as_new else "custom:" + uuid.uuid4().hex
        themes = dict(self.owner.cfg.data.custom_themes); themes[key] = definition
        self.owner.cfg.set(custom_themes=themes, artwork_theme=key)
        self.owner._apply_accent(self.accent)
        self.accept()

    def delete(self):
        themes = dict(self.owner.cfg.data.custom_themes); themes.pop(self.key, None)
        self.owner.cfg.set(custom_themes=themes, artwork_theme=self.base)
        self.owner._apply_accent(PALETTES[self.base]); self.accept()


class ThemeSettings(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0)
        label = QLabel("Atmospheric artwork"); label.setObjectName("sectionLabel"); layout.addWidget(label)
        row = QHBoxLayout()
        self.combo = QComboBox(); self.combo.setMinimumWidth(0)
        self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(10); self.combo.setAccessibleName("Artwork theme")
        row.addWidget(self.combo, 1)
        customize = QPushButton("Customize…"); customize.clicked.connect(self.edit); row.addWidget(customize)
        layout.addLayout(row)
        hint = QLabel("Eight matching banner & sidebar pairs, or create and save your own.")
        hint.setWordWrap(True); hint.setObjectName("subLabel"); layout.addWidget(hint)
        self.refresh()
        self.combo.currentIndexChanged.connect(self.select)

    def refresh(self):
        with QSignalBlocker(self.combo):
            self.combo.clear()
            for name in PALETTES:
                self.combo.addItem(name, name)
            for key, definition in self.owner.cfg.data.custom_themes.items():
                self.combo.addItem(definition.get("name", "Custom theme"), key)
            self.combo.setCurrentIndex(max(0, self.combo.findData(self.owner.cfg.data.artwork_theme)))

    def select(self, index):
        key = self.combo.itemData(index)
        if not key:
            return
        self.owner.cfg.set(artwork_theme=key)
        accent = PALETTES.get(key) or theme_definition(self.owner.cfg.data).get("accent", "#7c5cff")
        self.owner._apply_accent(accent)

    def edit(self):
        dialog = ThemeEditor(self.owner)
        dialog.exec()
        dialog.deleteLater()
        self.refresh()
