"""Persisted dashboard section ordering with keyboard and drag reordering."""
from PySide6.QtCore import Qt, QSize, QRectF, QPointF, QEvent
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
                               QAbstractItemView, QDialogButtonBox, QPushButton, QLabel, QComboBox, QCheckBox,
                               QStyledItemDelegate, QStyle, QWidget)
from ..core.dashboard import SECTIONS, PRESETS, layout_for, save_layout, preset, validate_layout
from .dialogs import ReferenceDialog
from .sidebar import colors, font
from .modern import navigation_icon


class SectionDelegate(QStyledItemDelegate):
    def __init__(self, dialog):
        super().__init__(dialog.list); self.dialog = dialog

    def sizeHint(self, option, index):
        return QSize(220, 50)

    def paint(self, p, option, index):
        c = colors(self.dialog.owner); p.save(); p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect).adjusted(1,3,-1,-3)
        p.setBrush(c["surface"]); p.setPen(QPen(c["accent"] if option.state & QStyle.State_Selected else c["edge"],1))
        p.drawRoundedRect(rect,12,12)
        p.setPen(Qt.NoPen); p.setBrush(c["muted"])
        for dx in (13,18):
            for dy in (-5,0,5):
                p.drawEllipse(QRectF(rect.left()+dx,rect.center().y()+dy,2,2))
        checked = Qt.CheckState(index.data(Qt.CheckStateRole)) == Qt.Checked
        box = QRectF(rect.left()+33,rect.center().y()-9,18,18)
        p.setPen(QPen(c["accent"] if checked else c["edge"],1))
        p.setBrush(c["accent"] if checked else c["background"]); p.drawRoundedRect(box,4,4)
        if checked:
            p.setPen(QPen(Qt.white,2)); p.drawLine(box.topLeft()+QPointF(4,9),box.topLeft()+QPointF(8,13))
            p.drawLine(box.topLeft()+QPointF(8,13),box.topLeft()+QPointF(15,5))
        p.setFont(font(self.dialog,13)); p.setPen(c["text"])
        width = max(1,int(rect.width()-94))
        p.drawText(QRectF(rect.left()+63,rect.top(),width,rect.height()),Qt.AlignVCenter,
                   p.fontMetrics().elidedText(index.data(),Qt.ElideRight,width))
        key = index.data(Qt.UserRole)
        icon = {"hero":0,"watching":0,"queue":3,"upcoming":2,"statistics":4}.get(key,3)
        navigation_icon(icon,c["muted"].name()).paint(p,int(rect.right()-25),int(rect.center().y()-9),18,18)
        p.restore()

    def editorEvent(self, event, model, option, index):
        if not index.flags() & Qt.ItemIsUserCheckable:
            return False
        hit = (event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton
               and 30 <= event.position().x()-option.rect.left() <= 57)
        if hit or event.type() == QEvent.KeyPress and event.key() == Qt.Key_Space:
            model.setData(index, Qt.Unchecked if Qt.CheckState(index.data(Qt.CheckStateRole))==Qt.Checked else Qt.Checked, Qt.CheckStateRole)
            return True
        return False



def section_order(config):
    return list(dict.fromkeys([*(key for key in config.dashboard_order if key in SECTIONS), *SECTIONS]))


class DashboardEditor(ReferenceDialog):
    def __init__(self, owner, sections=None, order=None, hidden=None):
        super().__init__(owner, "Customize Dashboard", "Choose which sections to show and reorder them to fit your workflow.")
        self.owner = owner
        self.account_generation = owner.controller._account_generation
        self.account = owner.controller.active_anilist_account
        self.workspace = sections is None
        self.profile = layout_for(owner.cfg, self.account) if self.workspace else {}
        self.sections = SECTIONS if sections is None else sections
        self.setWindowTitle("Customize dashboard")
        self.resize(min(780,owner.width()-40), min(600,owner.height()-60))
        body = self.body
        columns = QHBoxLayout(); columns.setSpacing(20); body.addLayout(columns,1)
        left = QVBoxLayout(); left.addWidget(QLabel("Sections"))
        columns.addLayout(left,3)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setAccessibleName("Dashboard section order and visibility")
        self.list.setItemDelegate(SectionDelegate(self))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left.addWidget(self.list,1)
        self.populate(self.profile["order"] if order is None else order,
                      self.profile["hidden"] if hidden is None else hidden)
        if self.workspace:
            from .creative import installed_choices
            options = QVBoxLayout(); options.setSpacing(12); columns.addLayout(options,2)
            options.addWidget(QLabel("Layout preset"))
            self.presets = QComboBox(); self.presets.addItems(list(PRESETS)); self.presets.setAccessibleName("Dashboard preset")
            self.presets.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            for row in installed_choices(owner, "layout"):
                self.presets.addItem("Installed · " + row["name"], row["id"])
            options.addWidget(self.presets)
            apply_preset = QPushButton("Apply preset to draft")
            apply_preset.clicked.connect(self.apply_preset); options.addWidget(apply_preset)
            options.addSpacing(12); options.addWidget(QLabel("Selected section · Display"))
            self.size = QComboBox(); self.size.addItems(["small", "medium", "large"]); self.size.setAccessibleName("Section size")
            self.density = QComboBox(); self.density.addItems(["comfortable", "compact"]); self.density.setAccessibleName("Section density")
            self.pinned = QCheckBox("Pin section")
            options.addWidget(self.size); options.addWidget(self.density); options.addWidget(self.pinned); options.addStretch()
            self.list.currentItemChanged.connect(self.selection_changed)
            self.size.currentTextChanged.connect(self.section_changed)
            self.density.currentTextChanged.connect(self.section_changed)
            self.pinned.toggled.connect(self.section_changed)
            self.selection_changed()
        row = QHBoxLayout()
        for caption, delta in (("Move up", -1), ("Move down", 1)):
            button = QPushButton(caption); button.clicked.connect(lambda checked=False, d=delta: self.move(d))
            row.addWidget(button)
        left.addLayout(row)
        footer = QHBoxLayout()
        reset = QPushButton("Restore defaults"); reset.clicked.connect(self.restore_defaults); footer.addWidget(reset)
        footer.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save); buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Save).setObjectName("primaryAction")
        footer.addWidget(buttons); body.addLayout(footer)
        owner.bridge.recent.connect(self.account_changed)

    def account_changed(self, *_):
        if self.account_generation != self.owner.controller._account_generation:
            self.reject()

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
        if self.account_generation != self.owner.controller._account_generation:
            self.reject()
            return
        identity = self.presets.currentData()
        if identity:
            from .creative import installed_package
            try:
                self.profile = validate_layout(installed_package(self.owner, "layout", identity)["data"])
            except ValueError as exc:
                self.notice.setText(str(exc))
                return
        else:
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
                    if i not in (owner._settings_tab_index, owner._log_tab_index, owner._extensions_tab_index)}
        from .experience import navigation_order
        order = navigation_order(owner.cfg.data, top=owner.cfg.data.navigation_layout == "top")
        super().__init__(owner, sections, order, owner.cfg.data.sidebar_hidden_pages)
        self.setWindowTitle("Customize sidebar")
        self.heading.setText("Customize Sidebar")
        self.notice.setText(
            "Reorder or hide main pages. Settings and Activity log stay fixed at the bottom.")
        self.list.setAccessibleName("Sidebar page order and visibility")
        if owner.cfg.data.navigation_layout == "top":
            self.setWindowTitle("Customize top bar")
            self.heading.setText("Customize top bar")
            self.notice.setText("Reorder the main pages. Hidden pages are available in More actions.")
            self.list.setAccessibleName("Top bar page order and visibility")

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
