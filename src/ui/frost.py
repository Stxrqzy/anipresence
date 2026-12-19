"""Shared backdrop for native Qt dropdowns and the Library status menu."""
from PySide6.QtCore import QObject, QEvent, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QComboBox, QMenu, QStyledItemDelegate


def capture(popup):
    parent = popup.parentWidget()
    if not parent:
        return QPixmap()
    owner = parent.window()
    local = owner.mapFromGlobal(popup.mapToGlobal(QPoint()))
    background = owner.grab(popup.rect().translated(local))
    return background.scaled(16, 22, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def draw(popup, frost, light):
    p = QPainter(popup)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(popup.rect()).adjusted(.5, .5, -.5, -.5), 16, 16)
    p.setClipPath(clip)
    p.drawPixmap(popup.rect(), frost)
    p.fillPath(clip, QColor(248, 248, 252, 222) if light else QColor(20, 21, 29, 207))
    p.setPen(QColor(125, 120, 140, 155) if light else QColor(255, 255, 255, 110))
    p.drawPath(clip)
    p.end()


class Backdrop(QObject):
    def eventFilter(self, popup, event):
        if event.type() == QEvent.Show:
            self.frost = capture(popup)
        elif event.type() == QEvent.Paint and hasattr(self, "frost"):
            draw(popup, self.frost, self.light)
            return not isinstance(popup, QMenu)
        return False


def prepare(popup, light, view=None):
    if not hasattr(popup, "_backdrop"):
        popup.setAttribute(Qt.WA_TranslucentBackground)
        popup.setWindowFlag(Qt.FramelessWindowHint)
        popup.setWindowFlag(Qt.NoDropShadowWindowHint)
        popup._backdrop = Backdrop(popup)
        popup.installEventFilter(popup._backdrop)
        if view:
            popup.setStyleSheet("QFrame {background: transparent; border: none;}")
            if view.itemDelegate().metaObject().className() == "QComboBoxDelegate":
                view.setItemDelegate(QStyledItemDelegate(view))
        else:
            popup._original_sheet = popup.styleSheet()
    if getattr(popup._backdrop, "light", None) == light:
        return
    popup._backdrop.light = light
    ink = "#24202b" if light else "#faf9ff"
    if view:
        view.setStyleSheet(f"""
            QAbstractItemView {{ background: transparent; color: {ink}; border: none;
                outline: none; padding: 7px; selection-background-color: rgba(132,125,180,64);
                selection-color: {ink}; }}
            QAbstractItemView::item {{ min-height: 26px; padding: 5px 11px; border-radius: 9px; }}
            QAbstractItemView::item:selected {{ background:rgba(132,125,180,64); color:{ink}; }}
        """)
        view.viewport().setAutoFillBackground(False)
    else:
        popup.setStyleSheet(popup._original_sheet + f"""
            QMenu {{ background:transparent; color:{ink}; border:none; padding:7px; }}
            QMenu::item {{ padding:9px 24px 9px 12px; border-radius:9px; }}
            QMenu::item:selected {{ background:rgba(132,125,180,64); color:{ink}; }}
            QMenu::separator {{ height:1px; background:rgba(130,125,150,80); margin:5px; }}
        """)


class Dropdowns(QObject):
    """Keep Qt's keyboard, scrolling, editable combo and accessibility behavior."""
    def eventFilter(self, widget, event):
        if not isinstance(widget, (QComboBox, QMenu)):
            return False
        if isinstance(widget, QComboBox) and event.type() == QEvent.Show:
            view = widget.view()
            if view.window().windowType() == Qt.Popup:
                prepare(view.window(), self.parent()._applied_theme == "light", view)
        elif (type(widget) is QMenu and event.type() in (QEvent.Polish, QEvent.Show) and widget.parentWidget()
              and widget.windowType() == Qt.Popup):
            prepare(widget, self.parent()._applied_theme == "light")
        return False


def install(owner):
    owner._dropdowns = Dropdowns(owner)
    QApplication.instance().installEventFilter(owner._dropdowns)
