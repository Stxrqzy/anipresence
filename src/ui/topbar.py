"""Compact navigation embedded in the draggable title bar."""
from PySide6.QtCore import Qt, QEvent, QEasingCurve, QVariantAnimation, QPoint, QRectF, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLineEdit,
                               QScrollArea, QVBoxLayout, QWidget)

from ..logo import OrbitWordmark
from .experience import navigation_order
from .modern import navigation_icon
from .motion import duration
from .quick_search import SearchPanel
from .sidebar import AnimatedPopup, colors, avatar, font
from .theme_art import effects


def motion_enabled(owner):
    data = owner.cfg.data
    return data.smooth_animations and data.performance_profile != "low"


class SearchField(QLineEdit):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setObjectName("topbarSearch")
        self.setAccessibleName("Search anime, commands, settings, or collections")
        self.setMinimumWidth(145)
        self.setMaximumWidth(310)
        self.panel = SearchPanel(owner, self)
        self.shortcut = ""
        self.magnifier = None
        self.palette_key = None

    def configure(self):
        from .shortcuts import bindings
        self.shortcut = bindings(self.owner.cfg.data, self.owner._HOTKEY_CONFIG.values())["search"]
        self.setToolTip(" · ".join(filter(None, (self.accessibleName(), self.shortcut))))
        self.update_placeholder()
        c = colors(self.owner)
        key = tuple(color.name() for color in c.values())
        if key != self.palette_key:
            self.palette_key = key
            icon = navigation_icon(1, c["muted"].name())
            if self.magnifier is None:
                self.magnifier = self.addAction(icon, QLineEdit.LeadingPosition)
                self.magnifier.triggered.connect(self.focus_search)
            else:
                self.magnifier.setIcon(icon)
            self.panel.apply_theme(c)

    def update_placeholder(self):
        available = self.width() - 78
        labels = ["Search anime…", "Search…"]
        if self.shortcut:
            labels = [f"{label}    {self.shortcut}" for label in labels] + labels
        self.setPlaceholderText(next((text for text in labels
                                      if self.fontMetrics().horizontalAdvance(text) <= available), "Search…"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_placeholder()

    def focus_search(self):
        self.setFocus(Qt.ShortcutFocusReason)
        self.selectAll()
        self.panel.present()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() not in (Qt.ActiveWindowFocusReason, Qt.PopupFocusReason):
            self.panel.present()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.LeftButton:
            self.panel.present()


class IconButton(QAbstractButton):
    lift = 0.
    angle = 0.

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
            if self.hasFocus() and not self.isCheckable():
                p.setBrush(c["surface"])
                p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 4, -1, -4), 11, 11)
            ink = c["text"] if self.isChecked() or self.underMouse() else c["muted"]
            if self.isCheckable() and self.hasFocus() and not self.isChecked():
                ink = c["accent"]
            key = (self.symbol, ink.name())
            if key != getattr(self, "_icon_key", None):
                self.setIcon(navigation_icon(self.symbol, ink.name()))
                self._icon_key = key
            p.save()
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.translate(self.width()/2, 22 - 2*self.lift)
            if self.angle:
                p.rotate(self.angle)
            p.scale(1 + .14*self.lift, 1 + .14*self.lift)
            if getattr(self, "confirmed", False):
                p.setPen(QPen(c["accent"], 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawLine(-8, 0, -3, 5)
                p.drawLine(-3, 5, 8, -6)
            else:
                self.icon().paint(p, -11, -11, 22, 22)
            p.restore()
            if self.symbol == 14 and "·" in self.owner.notifications_button.text():
                p.setBrush(c["accent"])
                p.setPen(Qt.NoPen)
                p.drawEllipse(24, 6, 10, 10)
            if self.symbol == 15 and self.owner.controller.privacy.active():
                p.setBrush(c["accent"])
                p.setPen(Qt.NoPen)
                p.drawEllipse(23, 6, 8, 8)
        p.end()


class RefreshButton(IconButton):
    def __init__(self, owner):
        super().__init__(owner, "Refresh AniList", 12, self.refresh)
        self.spin = QVariantAnimation(self)
        self.spin.setLoopCount(-1)
        self.spin.setStartValue(0.)
        self.spin.setEndValue(360.)
        self.spin.valueChanged.connect(self.rotate)
        self.waiting = set()
        self.confirmed = False
        self.expiry = QTimer(self, interval=120000, singleShot=True)
        self.expiry.timeout.connect(lambda: self.finish("AniList refresh timed out"))
        self.restore = QTimer(self, interval=1600, singleShot=True)
        self.restore.timeout.connect(self.clear_feedback)
        owner.bridge.recent.connect(self.check_account)

    def clear_feedback(self):
        self.confirmed = False
        self.setToolTip("Refresh AniList")
        self.update()

    def check_account(self, *_):
        generation = self.owner.controller._account_generation
        if getattr(self, "generation", generation) != generation:
            self.generation = generation
            self.waiting.clear()
            self.expiry.stop()
            self.reset_motion()
            self.clear_feedback()
            self.owner._update_refresh_action()

    def begin(self, parts):
        self.restore.stop()
        self.clear_feedback()
        self.generation = self.owner.controller._account_generation
        self.waiting = set(parts)
        self.error = ""
        self.setEnabled(False)
        self.setToolTip("Refreshing AniList…")
        self.expiry.start()
        if self.isVisible() and motion_enabled(self.owner):
            self.spin.setDuration(duration(self.owner.cfg.data, 820))
            self.spin.start()

    def received(self, part, error=""):
        self.check_account()
        if part in self.waiting:
            self.error = self.error or error
            self.waiting.remove(part)
            if not self.waiting:
                self.finish(self.error)

    def finish(self, error):
        self.expiry.stop()
        self.waiting.clear()
        self.reset_motion()
        self.owner._update_refresh_action()
        self.confirmed = not error
        self.setToolTip(error or "AniList refreshed")
        self.restore.start()
        self.update()

    def rotate(self, angle):
        self.angle = angle % 360
        self.update()

    def refresh(self):
        self.owner._refresh_anilist()

    def reset_motion(self):
        self.spin.stop()
        self.rotate(0.)

    def hideEvent(self, event):
        self.reset_motion()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if self.waiting and motion_enabled(self.owner):
            self.spin.start()


class NavigationButton(IconButton):
    def __init__(self, *args):
        super().__init__(*args)
        self.setCheckable(True)
        self.motion = QVariantAnimation(self)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.motion.setDuration(150)
        self.motion.valueChanged.connect(self.set_lift)
        self.pressed.connect(self.animate)
        self.released.connect(self.animate)
        self.toggled.connect(self.animate)

    def set_lift(self, value):
        self.lift = value
        self.update()

    def reset_motion(self):
        self.motion.stop()
        self.set_lift(0.)

    def animate(self):
        if not self.isVisible() or not motion_enabled(self.owner):
            self.reset_motion()
            return
        target = (-.7 if self.isDown() else 1. if self.underMouse() or self.hasFocus()
                  else .45 if self.isChecked() else 0.)
        self.motion.stop()
        if target != self.lift:
            self.motion.setDuration(duration(self.owner.cfg.data, 150))
            self.motion.setStartValue(self.lift)
            self.motion.setEndValue(target)
            self.motion.start()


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
            if i == owner._settings_tab_index:
                continue
            icon = {7: 9, 8: 13}.get(i, i)
            button = NavigationButton(owner, title, icon, lambda checked=False, index=i: owner._navigate(index))
            button.setParent(self)
            button.installEventFilter(self)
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
        if (animate and motion_enabled(self.owner)
                and self.isVisible() and name in self.lines):
            animation.setDuration(duration(self.owner.cfg.data, 210 if name == "active" else 155))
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

    def reset_motion(self):
        for button in self.buttons.values():
            button.reset_motion()
        if hasattr(self, "order"):
            self.move_line("active", self.active, False)
            self.move_line("hover", -1, False)

    def configure(self, width, available):
        cfg = self.owner.cfg.data
        order = [i for i in navigation_order(cfg, top=True) if i not in cfg.sidebar_hidden_pages]
        order.append(self.owner._extensions_tab_index)
        order = order[:max(1, available//34)]
        cell = 56 if width >= 1640 else 46 if width >= 1120 else 38 if width >= 780 else 34
        # Give the query another 80 px before widening the icon cells.
        cell = min(cell, max(34, (available - 80)//len(order)))
        if not motion_enabled(self.owner):
            self.reset_motion()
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
        if event.type() in (QEvent.Enter, QEvent.Leave, QEvent.FocusIn, QEvent.FocusOut):
            obj.animate()
        elif event.type() == QEvent.Hide:
            obj.reset_motion()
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


class MenuRow(QAbstractButton):
    def __init__(self, popup, label, icon, callback, shortcut):
        super().__init__()
        self.popup = popup
        self.setText(label)
        self.setAccessibleName(label)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setFixedHeight(max(40, popup.text_size + 25))
        self.setIcon(navigation_icon(icon, popup.palette_colors["muted"].name()))
        self.shortcut = shortcut
        self.clicked.connect(lambda: popup.run_action(callback))

    def paintEvent(self, event):
        c = self.popup.palette_colors
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse() or self.hasFocus():
            fill = QColor(c["accent"])
            fill.setAlpha(42 if self.underMouse() else 27)
            p.setBrush(fill)
            p.setPen(Qt.NoPen)
            radius = min(10, self.popup.radius)
            p.drawRoundedRect(self.rect(), radius, radius)
        self.icon().paint(p, 12, (self.height()-20)//2, 20, 20)
        rect = self.rect().adjusted(44, 0, -12, 0)
        if self.shortcut:
            p.setFont(font(self, self.popup.text_size-2))
            p.setPen(c["muted"])
            size = p.fontMetrics().horizontalAdvance(self.shortcut)
            if size < rect.width()//2:
                p.drawText(rect, Qt.AlignRight | Qt.AlignVCenter, self.shortcut)
                rect.adjust(0, 0, -size-12, 0)
        p.setFont(font(self, self.popup.text_size, self.hasFocus()))
        p.setPen(c["text"])
        p.drawText(rect, Qt.AlignVCenter, p.fontMetrics().elidedText(self.text(), Qt.ElideRight, rect.width()))

    def enterEvent(self, event):
        self.setFocus(Qt.MouseFocusReason)
        super().enterEvent(event)


class MorePopup(AnimatedPopup):
    offset = -8

    def __init__(self, bar):
        w = bar.owner
        super().__init__(w)
        self.setAccessibleName("More actions and pages")
        self.palette_colors = colors(w)
        self.radius = effects(w.cfg.data)["radius"]
        self.text_size = round(14*w.cfg.data.text_scale/100)
        self.rows = []
        body = QVBoxLayout(self)
        body.setContentsMargins(9, 9, 9, 9)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget {background:transparent;border:0;}")
        host = QWidget()
        self.items = QVBoxLayout(host)
        self.items.setContentsMargins(0, 0, 0, 0)
        self.items.setSpacing(2)
        self.scroll.setWidget(host)
        body.addWidget(self.scroll)

        def add(label, icon, callback, shortcut=""):
            row = MenuRow(self, label, icon, callback, w._shortcut_specs.get(shortcut, ""))
            self.items.addWidget(row)
            self.rows.append(row)

        add("Settings", 5, lambda: w._navigate(w._settings_tab_index), "settings")
        add("Customize dashboard", 16, w._cinema_overview.customize)
        add("Switch to sidebar" if bar.mode else "Switch to top bar", 21 if bar.mode else 22,
            lambda: w.experience.navigation.setCurrentIndex(0 if bar.mode else 1))
        self.divider()
        if bar.inbox.isHidden() and w.notifications_button.isHidden():
            add(bar.inbox.accessibleName(), 14, w._open_notifications, "inbox")
        add(w.incognito_button.text(), 19, w._open_incognito)
        add("Mini-player", 20, w._open_mini_companion, "mini")
        hidden = [i for i in range(len(w._page_names)) if i != w._settings_tab_index
                  and (i not in bar.nav.order if bar.mode else not w._nav_buttons[i].isVisible())]
        if hidden:
            self.divider()
        for i in hidden:
            add(w._page_names[i], {7: 9, 8: 13}.get(i, i), lambda index=i: w._navigate(index))

    def divider(self):
        line = QFrame()
        line.setFixedHeight(11)
        line.setStyleSheet(f"background:{self.palette_colors['edge'].name()};margin:5px 12px;")
        self.items.addWidget(line)

    def present(self, anchor):
        available = anchor.screen().availableGeometry().adjusted(8, 8, -8, -8)
        origin = anchor.mapToGlobal(QPoint(anchor.width(), anchor.height()+5))
        self.resize(min(available.width(), max(272, self.text_size*19)),
                    min(available.height(), self.items.sizeHint().height()+18))
        x = max(available.left(), min(origin.x()-self.width(), available.right()-self.width()+1))
        y = max(available.top(), min(origin.y(), available.bottom()-self.height()+1))
        self.move(x, y)
        if self.animated():
            self.setWindowOpacity(0)
        self.show()
        self.rows[0].setFocus()
        if self.animated():
            self.animate(True)

    def mousePressEvent(self, event):
        if not self.rect().contains(event.position().toPoint()):
            self.setAttribute(Qt.WA_NoMouseReplay)
            self.close()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key_Escape:
            self.close()
            return
        row = next((i for i, button in enumerate(self.rows) if button.hasFocus()), 0)
        if key in (Qt.Key_Return, Qt.Key_Enter):
            self.rows[row].click()
            return
        if key in (Qt.Key_Down, Qt.Key_Up):
            target = self.rows[(row + (1 if key == Qt.Key_Down else -1)) % len(self.rows)]
            target.setFocus()
            self.scroll.ensureWidgetVisible(target)
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(self.palette_colors["background"])
        p.setPen(QPen(self.palette_colors["edge"], 1.2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), self.radius, self.radius)


class TopBar:
    """Reuse the existing title bar, connection buttons and window controls."""
    def __init__(self, owner):
        self.owner = owner
        self.logo = OrbitWordmark(compact_icon=True)
        self.logo.setCursor(Qt.PointingHandCursor)
        self.logo.setToolTip("About AniPresence")
        self.logo.mousePressEvent = lambda _: owner._on_about()
        self.nav = Navigation(owner)
        self.search = SearchField(owner)
        self.inbox = IconButton(owner, "Notifications", 14, owner._open_notifications)
        self.refresh = RefreshButton(owner)
        self.more = IconButton(owner, "More actions and pages", 15, self.menu)
        self.profile = IconButton(owner, "Switch accounts", "profile", owner._show_account_menu)
        self.profile.setFixedWidth(52)
        self.leading = [self.logo, self.nav, self.search]
        self.trailing = [self.inbox, self.refresh, self.more, self.profile]
        header = owner._header_layout
        for i, widget in enumerate(self.leading):
            header.insertWidget(i, widget, 7 if widget is self.search else 0)
        for i, widget in enumerate(self.trailing):
            header.insertWidget(header.indexOf(owner.discord_chip)+1+i, widget)
        self.mode = None
        self.popup = None

    def focus_search(self):
        if not self.search.isVisible():
            return False
        self.search.focus_search()
        return True

    def reflow(self):
        w = self.owner
        width = w.width()
        top = w.cfg.data.navigation_layout == "top"
        if not motion_enabled(w):
            self.refresh.reset_motion()
        if self.mode != top:
            self.mode = top
            for widget in (w.sidebar_toggle, w.quick_search_button, w.notifications_button, w.incognito_button):
                widget.setVisible(not top)
            for widget in self.leading + self.trailing:
                widget.setVisible(top or widget in (self.refresh, self.more))
        if not top:
            # Keep the window buttons clear at high text scales. Incognito
            # remains available in More and its active dot stays visible.
            w.incognito_button.setVisible(width >= 1100)
            self.update_actions()
            return
        self.logo.configure(w.cfg.data.accent, w._applied_theme)
        self.logo.setFixedSize(157 if width >= 1300 else 114 if width >= 1000 else 40, 46)
        self.logo.setVisible(width >= 720)
        self.search.configure()
        self.inbox.setVisible(width >= 920)
        # Preserve room for the editor and a draggable gap, including when a
        # connection chip gains its full caption or the window controls change.
        header = w._header_layout
        margins = header.contentsMargins()
        available = width - margins.left() - margins.right() - 20
        for i in range(header.count()):
            item = header.itemAt(i)
            if item.widget() is not self.nav:
                available -= item.minimumSize().width()
                if not item.isEmpty():
                    available -= header.spacing()
        self.nav.configure(width, available)
        self.update_actions()

    def update_actions(self):
        w = self.owner
        self.profile.setToolTip(w.controller.active_anilist_account or "Switch accounts")
        self.more.setToolTip(("Incognito is on · " if w.controller.privacy.active() else "") + "Settings and more")
        self.more.update()
        self.inbox.update()
        self.profile.update()

    def menu(self):
        if self.popup and self.popup.isVisible():
            self.popup.close()
            return
        menu = self.popup = MorePopup(self)
        menu.destroyed.connect(lambda: setattr(self, "popup", None) if self.popup is menu else None)
        menu.present(self.more)
