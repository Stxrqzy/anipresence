"""Persisted dashboard section ordering with keyboard and drag reordering."""
from PySide6.QtCore import Qt, QSize, QRectF, QPointF, QEvent, QPoint, QTimer
from PySide6.QtGui import QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
                               QAbstractItemView, QDialogButtonBox, QPushButton, QLabel, QComboBox, QCheckBox,
                               QStyledItemDelegate, QStyle, QWidget, QFrame, QSizePolicy, QApplication)
from ..core.dashboard import SECTIONS, PRESETS, layout_for, save_layout, preset, validate_layout
from .dialogs import ReferenceDialog
from .sidebar import colors, font
from .modern import navigation_icon


class SectionHandle(QLabel):
    """Keep the mouse grab inside Overview; never export widget data to the OS."""
    def __init__(self, tools, key):
        super().__init__(SECTIONS[key])
        self.tools, self.key = tools, key
        self.origin = None
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Drag to reorder within this group, or use Move up and Move down.")
        self.setAccessibleDescription(self.toolTip())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.origin = event.globalPosition().toPoint()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.origin is None or not event.buttons() & Qt.LeftButton:
            return
        point = event.globalPosition().toPoint()
        if self.tools.drag is self or (point - self.origin).manhattanLength() >= QApplication.startDragDistance():
            self.tools.preview(self, point)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self.tools.drag is self:
                self.tools.drop(self, event.globalPosition().toPoint())
            self.reset()

    def reset(self):
        self.origin = None
        self.setCursor(Qt.OpenHandCursor)

    def hideEvent(self, event):
        self.reset()
        if self.tools.drag is self:
            self.tools.cancel_drag()
        super().hideEvent(event)


class DashboardTools(QWidget):
    """Edit a draft on Overview using the same account layout as the preset dialog."""
    def __init__(self, home):
        super().__init__(home)
        self.home = home
        self.draft = None
        self.tools = {}
        self.drag = None
        self.indicator = QFrame(home.viewport())
        self.indicator.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.indicator.hide()
        self.edge_scroll = QTimer(self, interval=30)
        self.edge_scroll.timeout.connect(self.scroll_drag)
        self.escape = QShortcut(Qt.Key_Escape, home)
        self.escape.activated.connect(self.cancel_drag)
        self.escape.setEnabled(False)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 10)
        self.title = QLabel("Dashboard")
        self.title.setObjectName("pageTitle")
        row.addWidget(self.title)
        row.addStretch()
        self.add = QComboBox()
        self.add.setAccessibleName("Add dashboard widget")
        self.add.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.add.setMinimumContentsLength(12)
        self.add.view().setMinimumWidth(260)
        self.add.activated.connect(self.add_section)
        row.addWidget(self.add)
        self.presets = QPushButton("Customize dashboard")
        self.presets.setObjectName("ghost")
        self.presets.clicked.connect(home.customize)
        self.edit = QPushButton("Edit widgets")
        self.edit.clicked.connect(self.begin)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(lambda: self.finish(False))
        self.save = QPushButton("Save")
        self.save.setObjectName("primaryAction")
        self.save.clicked.connect(lambda: self.finish(True))
        for button in (self.presets, self.edit, self.cancel, self.save):
            row.addWidget(button)
        self.set_editing(False)

    def arrange(self):
        width = self.home.width()
        self.title.setVisible(width >= 540 or self.draft is None)
        self.presets.setText("Layouts" if width < 580 else "Customize dashboard")

    def set_editing(self, editing):
        self.cancel_drag()
        self.title.setText("Edit widgets" if editing else "Dashboard")
        for widget in (self.cancel, self.save, self.add):
            widget.setVisible(editing)
        self.edit.setVisible(not editing)
        self.presets.setVisible(not editing)
        for strip in self.tools.values():
            strip.hide()
        self.arrange()

    def current(self):
        owner = self.home.window()
        return (owner.controller._account_generation, owner.controller.active_anilist_account)

    def begin(self):
        self.binding = self.current()
        self.draft = layout_for(self.home.window().cfg, self.binding[1])
        self.set_editing(True)
        self.home.refresh()

    def finish(self, save):
        if save and self.draft is not None and self.binding == self.current():
            save_layout(self.home.window().cfg, self.binding[1], self.draft)
        self.draft = None
        self.set_editing(False)
        self.home.refresh()

    def profile(self):
        if self.draft is not None:
            if self.binding == self.current():
                return self.draft
            self.draft = None
            self.set_editing(False)
        return layout_for(self.home.window().cfg, self.current()[1])

    def strip(self, key):
        strip = QFrame()
        strip.setObjectName("widgetTools")
        row = QHBoxLayout(strip)
        row.setContentsMargins(12, 5, 6, 5)
        row.setSpacing(6)
        title = SectionHandle(self, key)
        title.setWordWrap(True)
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(title, 1)
        strip.title = title
        for label, command in (("↑", "Move up"), ("↓", "Move down"), ("Options", "Options"), ("Hide", "Hide")):
            button = QPushButton(label)
            button.setAccessibleName(f"{command} · {SECTIONS[key]}")
            button.setToolTip(button.accessibleName())
            button.clicked.connect(lambda _, cmd=command, b=button: self.change(key, cmd, b))
            row.addWidget(button)
            if command == "Move up":
                strip.up = button
            elif command == "Move down":
                strip.down = button
        self.tools[key] = strip
        return strip

    def group(self, key):
        pinned = self.draft["pinned"]
        return [k for k in self.draft["order"] if k not in self.draft["hidden"]
                and (k in pinned) == (key in pinned)]

    def cancel_drag(self):
        self.edge_scroll.stop()
        self.escape.setEnabled(False)
        self.indicator.hide()
        if self.drag:
            self.drag.reset()
            self.drag = None

    def preview(self, handle, point):
        if self.draft is None or self.binding != self.current() or handle.key in self.draft["hidden"]:
            self.cancel_drag()
            return None
        viewport = self.home.viewport()
        if self.drag is None:
            self.drag = handle
            self.escape.setEnabled(True)
            self.indicator.setStyleSheet(f"background: {self.home.window().cfg.data.accent}; border-radius: 2px;")
        self.pointer = point
        pos = viewport.mapFromGlobal(point)
        self.edge_scroll.stop()
        if not viewport.rect().contains(pos):
            self.indicator.hide()
            return None
        self.direction = -1 if pos.y() < 42 else 1 if pos.y() > viewport.height()-42 else 0
        if self.direction:
            self.edge_scroll.start()
        group = self.group(handle.key)
        y = self.home.widget().mapFromGlobal(point).y()
        # Include each widget's content as a target, not just its toolbar.
        for index, key in enumerate(group):
            top = self.tools[key].geometry().top()
            bottom = self.home.sections[key].geometry().bottom()
            if y <= (top + bottom) // 2:
                line = top - 6
                break
        else:
            index = len(group)
            line = bottom + 2
        line -= self.home.verticalScrollBar().value()
        self.indicator.setGeometry(4, max(0, min(viewport.height()-4, line)), viewport.width()-8, 4)
        self.indicator.show()
        self.indicator.raise_()
        return index - int(index > group.index(handle.key))

    def scroll_drag(self):
        bar = self.home.verticalScrollBar()
        bar.setValue(bar.value() + self.direction * 16)
        self.preview(self.drag, self.pointer)

    def drop(self, handle, point):
        target = self.preview(handle, point)
        self.cancel_drag()
        if target is not None:
            self.change(handle.key, "Move", target)

    def prepare(self, order):
        self.add.clear()
        self.add.addItem("Add widget…")
        for key in order:
            if key in self.draft["hidden"]:
                self.add.addItem(SECTIONS[key], key)
                if key in self.tools:
                    self.tools[key].hide()
                continue
            strip = self.tools.get(key) or self.strip(key)
            strip.title.setText("⠿  " + SECTIONS[key] + (" · Pinned" if key in self.draft["pinned"] else ""))
            strip.title.setAccessibleName(strip.title.text()[3:])
            group = self.group(key)
            strip.up.setEnabled(key != group[0])
            strip.down.setEnabled(key != group[-1])
        self.add.setEnabled(self.add.count() > 1)

    def add_section(self, index):
        key = self.add.itemData(index)
        if key:
            self.change(key, "Show")

    def change(self, key, command, source=None):
        draft = self.draft
        if draft is None or self.binding != self.current():
            return
        if command == "Options":
            from .library import StatusMenu
            menu = StatusMenu(source, self.home.window()._applied_theme == "light")
            menu.setAttribute(Qt.WA_DeleteOnClose)
            menu.addAction("Unpin" if key in draft["pinned"] else "Pin to top",
                           lambda: self.change(key, "Pin"))
            for field, choices in (("sizes", ("small", "medium", "large")),
                                   ("densities", ("comfortable", "compact"))):
                if key == "shortcuts" or (key == "hero" and field == "densities"):
                    continue
                menu.addSeparator()
                for choice in choices:
                    item = menu.addAction(choice.capitalize())
                    item.setCheckable(True)
                    item.setChecked(draft[field].get(key, "medium" if field == "sizes" else "comfortable") == choice)
                    item.triggered.connect(lambda _, f=field, c=choice: self.change(key, f, c))
            menu.popup(source.mapToGlobal(QPoint(0, source.height())))
            return
        if command in ("Move", "Move up", "Move down"):
            group = self.group(key)
            target = source if command == "Move" else group.index(key) + (-1 if command == "Move up" else 1)
            if not 0 <= target < len(group):
                return
            order = draft["order"]
            slots = [i for i, item in enumerate(order) if item in group]
            group.remove(key)
            group.insert(target, key)
            for slot, item in zip(slots, group):
                order[slot] = item
        elif command == "Pin":
            pins = draft["pinned"]
            if key in pins:
                pins.remove(key)
            else:
                pins.append(key)
        elif command == "Hide":
            draft["hidden"].append(key)
        elif command == "Show":
            draft["hidden"].remove(key)
        else:
            draft[command][key] = source
        self.home.refresh()
        if command != "Hide":
            QTimer.singleShot(0, self, lambda: self.home.scroll.ensureWidgetVisible(self.tools[key])
                              if self.draft is draft else None)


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
