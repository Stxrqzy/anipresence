"""Shared backdrop for native Qt dropdowns and the Library status menu."""
from PySide6.QtCore import QObject, QEvent, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QComboBox, QMenu, QStyledItemDelegate


def enabled(owner):
    cfg = getattr(getattr(owner, "cfg", None), "data", None)
    return cfg is None or (cfg.glass_effects and cfg.performance_profile != "low")


def translucent(color, alpha):
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


def surface(color, light):
    """A translucent material over the already blurred artwork layer."""
    base = QColor(color)
    top = base.lighter(129) if not light else base.lighter(105)
    return (f"qlineargradient(x1:0,y1:0,x2:0.38,y2:1,stop:0 {translucent(top, 212)},"
            f"stop:1 {translucent(base, 171)})")


def workspace_style(owner):
    from .sidebar import colors
    from .theme_art import theme_definition
    c = colors(owner)
    light = owner._applied_theme == "light"
    panel = c["surface"].name()
    edge, ink, accent = (c[k].name() for k in ("edge", "text", "accent"))
    glass = enabled(owner)
    rules = ""
    if glass:
        panel = surface(panel, light)
        edge = translucent(c["edge"], 169)
        if "panels" not in theme_definition(owner.cfg.data).get("transparency", {}):
            rules += f"""
            ROOT QFrame#card, ROOT QFrame#controls, ROOT QFrame#preview, ROOT QFrame#updateBanner {{
                background:{panel}; border:1px solid {edge}; border-radius:16px;
                border-top-color:{translucent(c['edge'].lighter(145), 192)}; }}
            """
        rules += f"""
        ROOT QLineEdit, ROOT QComboBox, ROOT QSpinBox, ROOT QPushButton#libraryAction {{
            background:{translucent(c['surface'], 190)}; }}
        ROOT QWidget#titlebar {{background:{translucent(c['background'], 118)};}}
        """
    rules += f"""
    ROOT QFrame#homePanel, ROOT QFrame#widgetTools {{
        background:{panel}; border:1px solid {edge}; border-radius:15px; }}
    ROOT QFrame#homePanel QListWidget {{background:transparent; border:none;}}
    ROOT QPushButton#settingsToggle, ROOT QPushButton#settingsToggle:checked {{
        background:{panel}; color:{ink}; text-align:left; padding:12px 14px;
        border:1px solid {edge}; border-radius:12px; font-weight:600; }}
    ROOT QPushButton#settingsToggle:hover, ROOT QPushButton#settingsToggle:focus {{
        border-color:{accent}; }}
    ROOT QLineEdit#settingsSearch {{border-radius:17px; padding:9px 12px;}}
    """
    return rules.replace("ROOT", "QWidget#cinemaRoot")


def capture(popup):
    parent = popup.parentWidget()
    if not parent:
        return QPixmap()
    owner = parent.window()
    if not enabled(owner):
        return QPixmap()
    local = owner.mapFromGlobal(popup.mapToGlobal(QPoint()))
    background = owner.grab(popup.rect().translated(local))
    return background.scaled(16, 22, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def draw(popup, frost, light):
    p = QPainter(popup)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(popup.rect()).adjusted(.5, .5, -.5, -.5), 16, 16)
    p.setClipPath(clip)
    if not frost.isNull():
        p.drawPixmap(popup.rect(), frost)
    tint = QColor(248, 248, 252, 222) if light else QColor(20, 21, 29, 207)
    if frost.isNull():
        tint.setAlpha(255)
    p.fillPath(clip, tint)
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
