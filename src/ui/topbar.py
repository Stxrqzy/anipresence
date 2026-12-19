"""Compact navigation embedded in the draggable title bar."""
from PySide6.QtCore import Qt, QEvent, QEasingCurve, QVariantAnimation, QPoint, QRectF
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QWidget

from ..logo import OrbitWordmark
from .experience import navigation_order
from .library import StatusMenu
from .modern import navigation_icon
from .sidebar import colors, font, avatar


class IconButton(QAbstractButton):
    def __init__(self, owner, caption, icon, action):
        super().__init__()
        self.owner = owner
        self.symbol = icon
        self.setFixedSize(38, 44)
        self.setToolTip(caption)
        self.setAccessibleName(caption)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.clicked.connect(action)

    def paintEvent(self, event):
        c = colors(self.owner)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(c["accent"] if self.hasFocus() else c["edge"], 1.5))
        if self.symbol == "profile":
            avatar(p, QRectF(3, 6, 32, 32), self.owner._sidebar_account.icon(), c)
            p.setPen(QPen(c["text"], 1.5))
            p.drawLine(40, 20, 44, 24)
            p.drawLine(44, 24, 48, 20)
        else:
            lookup = self.symbol == "search"
            if lookup or (self.hasFocus() and not self.isCheckable()):
                p.setBrush(c["surface"])
                p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 4, -1, -4), 11, 11)
            ink = c["text"] if self.isChecked() or self.underMouse() else c["muted"]
            if self.isCheckable() and self.hasFocus() and not self.isChecked():
                ink = c["accent"]
            key = (self.symbol, ink.name())
            if key != getattr(self, "_icon_key", None):
                self.setIcon(navigation_icon(1 if lookup else self.symbol, ink.name()))
                self._icon_key = key
            x = 10 if lookup else (self.width() - 21)//2
            self.icon().paint(p, x, 11, 21, 21)
            if lookup and self.width() >= 180:
                p.setPen(c["muted"])
                p.setFont(font(self, 13))
                p.drawText(38, 27, "Search anime…")
                p.setFont(font(self, 11, True))
                p.drawText(self.width()-47, 26, "Ctrl K")
            if self.symbol == 14 and "·" in self.owner.notifications_button.text():
                p.setBrush(c["accent"])
                p.setPen(Qt.NoPen)
                p.drawEllipse(24, 6, 10, 10)
            if self.symbol == 15 and self.owner.controller.privacy.active():
                p.setBrush(c["accent"])
                p.setPen(Qt.NoPen)
                p.drawEllipse(23, 6, 8, 8)
        p.end()


class Navigation(QWidget):
    """Active and hover indicators have independent positions and easing."""
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(0)
        self.buttons = {}
        for i, title in enumerate(owner._page_names):
            icon = {7: 9, 8: 13}.get(i, i)
            button = IconButton(owner, title, icon, lambda checked=False, index=i: owner._navigate(index))
            button.setParent(self)
            button.installEventFilter(self)
            button.setCheckable(True)
            self.buttons[i] = button
        self.active = self.hover = -1
        self.lines = {}
        self.animations = {}
        for name in ("active", "hover"):
            animation = QVariantAnimation(self)
            animation.setEasingCurve(QEasingCurve.OutCubic)
            animation.setDuration(210 if name == "active" else 155)
            animation.valueChanged.connect(lambda x, k=name: self.position(k, x))
            self.animations[name] = animation

    def position(self, name, x):
        self.lines[name] = x
        self.update()

    def move_line(self, name, index, animate=True):
        animation = self.animations[name]
        animation.stop()
        if index not in self.order:
            self.lines.pop(name, None)
            self.update()
            return
        target = (self.order.index(index) + .5) * self.cell
        if (animate and self.owner.cfg.data.smooth_animations
                and self.owner.cfg.data.performance_profile != "low"
                and self.isVisible() and name in self.lines):
            animation.setStartValue(self.lines[name])
            animation.setEndValue(target)
            animation.start()
        else:
            self.position(name, target)

    def select(self, index):
        for i, button in self.buttons.items():
            button.setChecked(i == index)
            button.update()
        if index != self.active:
            self.active = index
            if hasattr(self, "order"):
                self.move_line("active", index)

    def configure(self, width):
        cfg = self.owner.cfg.data
        order = [i for i in navigation_order(cfg, top=True) if i not in cfg.sidebar_hidden_pages]
        order += [7, 5]
        if width < 780:
            order = order[:max(1, (width-365)//34)]
        cell = 56 if width >= 1640 else 46 if width >= 1120 else 38 if width >= 780 else 34
        if getattr(self, "order", None) == order and self.cell == cell:
            return
        self.order, self.cell = order, cell
        for i, button in self.buttons.items():
            self.row.removeWidget(button)
            button.setVisible(i in order)
        for i in order:
            self.buttons[i].setFixedWidth(cell)
            self.row.addWidget(self.buttons[i])
        self.setFixedSize(cell*len(order), 48)
        self.move_line("active", self.active, False)
        self.move_line("hover", -1)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Enter and hasattr(self, "order"):
            self.hover = next(i for i, b in self.buttons.items() if b is obj)
            self.move_line("hover", self.hover)
        return False

    def leaveEvent(self, event):
        self.move_line("hover", -1)
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = colors(self.owner)
        p.setPen(c["edge"])
        for x in (0, self.width()-1):
            p.drawLine(x, 9, x, 38)
        for key in ("hover", "active"):
            if key not in self.lines or (key == "hover" and self.hover == self.active):
                continue
            x = self.lines[key]
            ink = c["accent"] if key == "active" else c["text"]
            ink.setAlpha(255 if key == "active" else 104)
            p.setPen(Qt.NoPen)
            p.setBrush(ink)
            p.drawRoundedRect(QRectF(x-self.cell*.39, 44, self.cell*.78, 3), 1.5, 1.5)
        p.end()


class TopBar:
    """Reuse the existing title bar, connection buttons and window controls."""
    def __init__(self, owner):
        self.owner = owner
        self.logo = OrbitWordmark(compact_icon=True)
        self.logo.setCursor(Qt.PointingHandCursor)
        self.logo.setToolTip("About AniPresence")
        self.logo.mousePressEvent = lambda _: owner._on_about()
        self.nav = Navigation(owner)
        self.search = IconButton(owner, "Search anime · Ctrl+K", "search", owner._open_quick_search)
        self.inbox = IconButton(owner, "Notifications", 14, owner._open_notifications)
        self.refresh = IconButton(owner, "Refresh AniList library", 12, owner.library_refresh_btn.click)
        self.more = IconButton(owner, "More actions and pages", 15, self.menu)
        self.profile = IconButton(owner, "Switch accounts", "profile", owner._show_account_menu)
        self.profile.setFixedWidth(52)
        self.leading = [self.logo, self.nav, self.search]
        self.trailing = [self.inbox, self.refresh, self.more, self.profile]
        header = owner._header_layout
        for i, widget in enumerate(self.leading):
            header.insertWidget(i, widget)
        for i, widget in enumerate(self.trailing):
            header.insertWidget(header.indexOf(owner.discord_chip)+1+i, widget)
        self.mode = None

    def reflow(self):
        w = self.owner
        width = w.width()
        top = w.cfg.data.navigation_layout == "top"
        if self.mode != top:
            self.mode = top
            for widget in (w.sidebar_toggle, w.quick_search_button, w.notifications_button, w.incognito_button):
                widget.setVisible(not top)
            for widget in self.leading + self.trailing:
                widget.setVisible(top)
        if not top:
            return
        self.logo.configure(w.cfg.data.accent, w._applied_theme)
        self.logo.setFixedSize(157 if width >= 1300 else 114 if width >= 1000 else 40, 46)
        self.logo.setVisible(width >= 720)
        self.nav.configure(width)
        self.search.setFixedWidth(240 if width >= 1600 else 187 if width >= 1300 else 40)
        self.search.setVisible(width >= 700)
        self.inbox.setVisible(width >= 920)
        self.refresh.setVisible(width >= 1110)
        self.update_actions()

    def update_actions(self):
        w = self.owner
        self.profile.setToolTip(w.controller.active_anilist_account or "Switch accounts")
        self.more.setToolTip("Incognito is on · More actions" if w.controller.privacy.active() else "More actions")
        self.more.update()
        self.inbox.update()
        self.profile.update()

    def menu(self):
        w = self.owner
        menu = StatusMenu(self.more, w._applied_theme == "light")
        menu.setAttribute(Qt.WA_DeleteOnClose)
        for i, title in enumerate(w._page_names):
            if i not in self.nav.order:
                menu.addAction(title, lambda checked=False, index=i: w._navigate(index))
        menu.addSeparator()
        for widget in (self.search, self.inbox, self.refresh):
            if widget.isHidden():
                menu.addAction(widget.accessibleName(), widget.click)
        menu.addAction(w.incognito_button.text(), w._open_incognito)
        menu.addAction("Customize dashboard", w._cinema_overview.customize)
        menu.addSeparator()
        menu.addAction("Switch to sidebar", lambda: w.experience.navigation.setCurrentIndex(0))
        menu.popup(self.more.mapToGlobal(QPoint(0, self.more.height())))
