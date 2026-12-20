"""Native Qt touch scrolling, modality and long-press context menus.

QScroller owns the touch gesture; Qt owns tap-to-mouse synthesis. Never synthesize
an extra click. Only consume synthesized clicks after a drag or a held gesture.
"""
import weakref
from PySide6.QtCore import QObject, QEvent, Qt, QTimer, QPoint
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import (QApplication, QWidget, QAbstractScrollArea, QAbstractItemView,
                               QAbstractButton, QComboBox, QLineEdit, QAbstractSpinBox,
                               QSlider, QScroller, QScrollerProperties, QMenu, QTableView)

CONTROLS = (QAbstractButton, QComboBox, QLineEdit, QAbstractSpinBox, QSlider)
TOUCH_EVENTS = frozenset((QEvent.Show, QEvent.TouchBegin, QEvent.Gesture, QEvent.MouseButtonPress,
                          QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick, QEvent.MouseMove))


class TouchController(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.active = owner.cfg.data.touch_mode == "always"
        self.originals = weakref.WeakKeyDictionary()
        self.areas = weakref.WeakSet()
        self.row_styles = weakref.WeakKeyDictionary()
        self.table_sizes = weakref.WeakKeyDictionary()
        self.suppress_mouse = False
        self.reset_timer = QTimer(self); self.reset_timer.setSingleShot(True)
        self.reset_timer.timeout.connect(self.clear_suppression)
        QApplication.instance().installEventFilter(self)
        self.install(owner)

    def belongs(self, widget):
        while isinstance(widget, QWidget):
            if widget is self.owner: return True
            widget = widget.parentWidget()
        return False

    def configure(self, mode):
        if mode not in {"automatic", "always", "never"}: raise ValueError("Unknown touch mode")
        self.owner.cfg.set(touch_mode=mode)
        self.set_active(mode == "always")
        self.install(self.owner)

    def clear_suppression(self):
        self.suppress_mouse = False

    def set_active(self, active):
        if active == self.active: return
        self.active = active
        self.install(self.owner)

    def install(self, root):
        for widget in [root, *root.findChildren(QWidget)]:
            try:
                self.prepare(widget)
            except RuntimeError:
                pass

    def prepare(self, widget):
        if isinstance(widget, (QAbstractItemView, QMenu)):
            if self.active and widget not in self.row_styles:
                self.row_styles[widget] = widget.styleSheet()
                widget.setStyleSheet(widget.styleSheet()+"\nQListView::item, QTreeView::item, QMenu::item {min-height:44px;}")
                if isinstance(widget, QTableView):
                    header = widget.verticalHeader()
                    self.table_sizes[widget] = header.minimumSectionSize(), header.defaultSectionSize()
                    header.setMinimumSectionSize(44); header.setDefaultSectionSize(max(44, header.defaultSectionSize()))
            elif not self.active and widget in self.row_styles:
                widget.setStyleSheet(self.row_styles.pop(widget))
                if widget in self.table_sizes:
                    minimum, default = self.table_sizes.pop(widget)
                    widget.verticalHeader().setMinimumSectionSize(minimum)
                    widget.verticalHeader().setDefaultSectionSize(default)
        if isinstance(widget, CONTROLS):
            if self.active and widget not in self.originals:
                self.originals[widget] = (widget.minimumSize(), widget.maximumSize())
                # Raise explicitly fixed-height icon buttons as well as layout controls.
                widget.setMaximumHeight(max(44, widget.maximumHeight()))
                widget.setMinimumHeight(max(44, widget.minimumHeight()))
                if isinstance(widget, QAbstractButton) and widget.maximumWidth() < 44:
                    widget.setMaximumWidth(44); widget.setMinimumWidth(44)
            elif not self.active and widget in self.originals:
                minimum, maximum = self.originals.pop(widget)
                widget.setMinimumSize(minimum); widget.setMaximumSize(maximum)
        if isinstance(widget, QAbstractScrollArea):
            viewport = widget.viewport()
            enabled = self.owner.cfg.data.touch_mode != "never"
            if enabled and widget not in self.areas:
                self.areas.add(widget)
                QScroller.grabGesture(viewport, QScroller.TouchGesture)
                scroller = QScroller.scroller(viewport)
                props = scroller.scrollerProperties()
                props.setScrollMetric(QScrollerProperties.MousePressEventDelay, 0.15)
                props.setScrollMetric(QScrollerProperties.HorizontalOvershootPolicy, QScrollerProperties.OvershootAlwaysOff)
                props.setScrollMetric(QScrollerProperties.VerticalOvershootPolicy, QScrollerProperties.OvershootAlwaysOff)
                scroller.setScrollerProperties(props)
                scroller.stateChanged.connect(self.scroll_state)
                if isinstance(widget, QAbstractItemView):
                    viewport.grabGesture(Qt.TapAndHoldGesture)
            elif not enabled and widget in self.areas:
                QScroller.scroller(viewport).stop()
                QScroller.ungrabGesture(viewport)
                viewport.ungrabGesture(Qt.TapAndHoldGesture)
                self.areas.discard(widget)

    def scroll_state(self, state):
        if state in (QScroller.Dragging, QScroller.Scrolling):
            self.suppress_mouse = True; self.reset_timer.stop()
        elif state == QScroller.Inactive and self.suppress_mouse:
            self.reset_timer.start(350)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind not in TOUCH_EVENTS or not isinstance(obj, QWidget) or not self.belongs(obj):
            return False
        if kind == QEvent.Show:
            self.prepare(obj)
        mode = self.owner.cfg.data.touch_mode
        if mode == "never": return False
        if kind == QEvent.TouchBegin:
            if mode == "automatic": self.set_active(True)
            scrolling = getattr(self.owner, "_scrolling", None)
            if scrolling:
                for animation in list(scrolling.animations.values()): animation.stop()
        elif kind == QEvent.Gesture:
            gesture = event.gesture(Qt.TapAndHoldGesture)
            if gesture and gesture.state() == Qt.GestureFinished:
                self.suppress_mouse = True; self.reset_timer.start(700)
                global_pos = gesture.position().toPoint()
                pos = obj.mapFromGlobal(global_pos)
                context = QContextMenuEvent(QContextMenuEvent.Mouse, pos, global_pos)
                QApplication.sendEvent(obj, context)
                event.accept(gesture)
                return True
        elif kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick, QEvent.MouseMove):
            physical = event.source() == Qt.MouseEventNotSynthesized
            if physical:
                if mode == "automatic" and kind != QEvent.MouseMove:
                    self.set_active(False)
                self.clear_suppression()
            elif self.suppress_mouse:
                event.accept()
                return True
        return False
