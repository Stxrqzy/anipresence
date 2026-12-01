"""Persisted dashboard section ordering with keyboard and drag reordering."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
                               QAbstractItemView, QDialogButtonBox, QPushButton, QLabel, QComboBox, QCheckBox)
from ..core.dashboard import SECTIONS, PRESETS, layout_for, save_layout, preset



def section_order(config):
    return list(dict.fromkeys([*(key for key in config.dashboard_order if key in SECTIONS), *SECTIONS]))


class DashboardEditor(QDialog):
    def __init__(self, owner, sections=None, order=None, hidden=None):
        super().__init__(owner)
        self.owner = owner
        self.account_generation = owner.controller._account_generation
        self.account = owner.controller.active_anilist_account
        self.workspace = sections is None
        self.profile = layout_for(owner.cfg, self.account) if self.workspace else {}
        self.sections = SECTIONS if sections is None else sections
        self.setWindowTitle("Customize dashboard")
        self.resize(460, 420)
        body = QVBoxLayout(self)
        hint = QLabel("Check sections to show. Drag to reorder, or use Move up / Move down.")
        hint.setWordWrap(True); body.addWidget(hint)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setAccessibleName("Dashboard section order and visibility")
        body.addWidget(self.list)
        self.populate(self.profile["order"] if order is None else order,
                      self.profile["hidden"] if hidden is None else hidden)
        if self.workspace:
            self.presets = QComboBox(); self.presets.addItems(list(PRESETS)); self.presets.setAccessibleName("Dashboard preset")
            body.addWidget(self.presets)
            apply_preset = QPushButton("Apply preset to draft")
            apply_preset.clicked.connect(self.apply_preset); body.addWidget(apply_preset)
            row = QHBoxLayout()
            self.size = QComboBox(); self.size.addItems(["small", "medium", "large"]); self.size.setAccessibleName("Section size")
            self.density = QComboBox(); self.density.addItems(["comfortable", "compact"]); self.density.setAccessibleName("Section density")
            self.pinned = QCheckBox("Pin section")
            row.addWidget(self.size); row.addWidget(self.density); row.addWidget(self.pinned); body.addLayout(row)
            self.list.currentItemChanged.connect(self.selection_changed)
            self.size.currentTextChanged.connect(self.section_changed)
            self.density.currentTextChanged.connect(self.section_changed)
            self.pinned.toggled.connect(self.section_changed)
            self.selection_changed()
        row = QHBoxLayout()
        for caption, delta in (("Move up", -1), ("Move down", 1)):
            button = QPushButton(caption); button.clicked.connect(lambda checked=False, d=delta: self.move(d))
            row.addWidget(button)
        reset = QPushButton("Restore defaults"); reset.clicked.connect(self.restore_defaults)
        row.addWidget(reset); body.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save); buttons.rejected.connect(self.reject)
        body.addWidget(buttons)

    def populate(self, order, hidden):
        self.list.clear()
        for key in order:
            item = QListWidgetItem(self.sections[key])
            item.setData(Qt.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked if key in hidden else Qt.Checked)
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    def move(self, delta):
        index = self.list.currentRow()
        if 0 <= index+delta < self.list.count():
            item = self.list.takeItem(index)
            self.list.insertItem(index+delta, item); self.list.setCurrentRow(index+delta)

    def save(self):
        if self.account_generation != self.owner.controller._account_generation:
            self.reject(); return
        items = [self.list.item(i) for i in range(self.list.count())]
        self.profile.update(order=[i.data(Qt.UserRole) for i in items],
                            hidden=[i.data(Qt.UserRole) for i in items if i.checkState() != Qt.Checked])
        save_layout(self.owner.cfg, self.account, self.profile)
        self.accept()

    def restore_defaults(self):
        if self.workspace:
            self.profile = preset()
            self.populate(self.profile["order"], self.profile["hidden"])
        else:
            self.populate(self.sections, [])

    def apply_preset(self):
        self.profile = preset(self.presets.currentText())
        self.populate(self.profile["order"], self.profile["hidden"])

    def selection_changed(self, *_):
        item = self.list.currentItem()
        if not item:
            return
        key = item.data(Qt.UserRole)
        for widget in (self.size, self.density, self.pinned):
            widget.blockSignals(True)
        self.size.setCurrentText(self.profile["sizes"].get(key, "medium"))
        self.density.setCurrentText(self.profile["densities"].get(key, "comfortable"))
        self.pinned.setChecked(key in self.profile["pinned"])
        for widget in (self.size, self.density, self.pinned):
            widget.blockSignals(False)

    def section_changed(self, *_):
        item = self.list.currentItem()
        if item:
            key = item.data(Qt.UserRole)
            self.profile["sizes"][key] = self.size.currentText()
            self.profile["densities"][key] = self.density.currentText()
            pinned = set(self.profile["pinned"])
            pinned.add(key) if self.pinned.isChecked() else pinned.discard(key)
            self.profile["pinned"] = sorted(pinned)


class NavigationEditor(DashboardEditor):
    def __init__(self, owner):
        sections = {i: name for i, name in enumerate(owner._page_names)
                    if i not in (owner._settings_tab_index, owner._log_tab_index)}
        from .experience import navigation_order
        order = navigation_order(owner.cfg.data)
        super().__init__(owner, sections, order, owner.cfg.data.sidebar_hidden_pages)
        self.setWindowTitle("Customize sidebar")
        self.layout().itemAt(0).widget().setText(
            "Reorder or hide main pages. Settings and Activity log stay fixed at the bottom.")
        self.list.setAccessibleName("Sidebar page order and visibility")

    def populate(self, order, hidden):
        super().populate(order, hidden)
        for index in range(self.list.count()):
            item = self.list.item(index)
            if item.data(Qt.UserRole) == self.owner._settings_tab_index:
                item.setCheckState(Qt.Checked)
                item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)

    def save(self):
        items = [self.list.item(i) for i in range(self.list.count())]
        self.owner.cfg.set(sidebar_order=[i.data(Qt.UserRole) for i in items],
                           sidebar_hidden_pages=[i.data(Qt.UserRole) for i in items
                                                 if i.checkState() != Qt.Checked and i.data(Qt.UserRole) != self.owner._settings_tab_index])
        from .experience import apply_navigation
        apply_navigation(self.owner)
        self.accept()
