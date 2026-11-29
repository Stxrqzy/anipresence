"""Persisted dashboard section ordering with keyboard and drag reordering."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
                               QAbstractItemView, QDialogButtonBox, QPushButton, QLabel)

SECTIONS = {"hero": "Now watching", "watching": "Continue Watching", "reading": "Continue Reading",
            "shortcuts": "Shortcuts"}


def section_order(config):
    return list(dict.fromkeys([*(key for key in config.dashboard_order if key in SECTIONS), *SECTIONS]))


class DashboardEditor(QDialog):
    def __init__(self, owner, sections=None, order=None, hidden=None):
        super().__init__(owner)
        self.owner = owner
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
        self.populate(section_order(owner.cfg.data) if order is None else order,
                      owner.cfg.data.dashboard_hidden if hidden is None else hidden)
        row = QHBoxLayout()
        for caption, delta in (("Move up", -1), ("Move down", 1)):
            button = QPushButton(caption); button.clicked.connect(lambda checked=False, d=delta: self.move(d))
            row.addWidget(button)
        reset = QPushButton("Restore defaults"); reset.clicked.connect(lambda: self.populate(self.sections, []))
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
        items = [self.list.item(i) for i in range(self.list.count())]
        self.owner.cfg.set(dashboard_order=[i.data(Qt.UserRole) for i in items],
                           dashboard_hidden=[i.data(Qt.UserRole) for i in items if i.checkState() != Qt.Checked])
        self.accept()


class NavigationEditor(DashboardEditor):
    def __init__(self, owner):
        sections = dict(enumerate(owner._page_names))
        order = list(dict.fromkeys([*(i for i in owner.cfg.data.sidebar_order if type(i) is int and i in sections), *sections]))
        super().__init__(owner, sections, order, owner.cfg.data.sidebar_hidden_pages)
        self.setWindowTitle("Customize sidebar")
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
