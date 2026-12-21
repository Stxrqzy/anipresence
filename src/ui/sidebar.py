"""Reference-style navigation and an account flyout with explicit text geometry."""
from PySide6.QtCore import (Qt, QRectF, QSize, QPoint, QTimer, QPropertyAnimation,
                           QParallelAnimationGroup, QEasingCurve)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QIcon
from PySide6.QtWidgets import (QPushButton, QWidget, QFrame, QVBoxLayout, QScrollArea,
                              QApplication, QSizePolicy)
from .theme_art import surface_color, theme_definition


def colors(owner):
    theme = getattr(owner, "_applied_theme", "dark")
    light = theme == "light"
    accent = owner.cfg.data.accent
    if theme == "dark":
        background, surface, edge = (surface_color(theme, accent, i) for i in (0, 1, 3))
    else:
        background, surface, edge = map(QColor, ("#f6f5fb", "#eeedf5", "#d3cfdf") if light
                                        else ("#0e0e19", "#191925", "#30303e"))
    palette = {
        "background": background,
        "surface": surface,
        "edge": edge,
        "text": QColor("#252035" if light else "#f5f3fc"),
        "muted": QColor("#706581" if light else "#b9b0cf"),
        "accent": QColor(accent),
    }
    if hasattr(owner.cfg.data, "artwork_theme"):
        for role, value in theme_definition(owner.cfg.data).get("colors", {}).items():
            palette["edge" if role == "border" else role] = QColor(value)
    return palette


def font(widget, size, bold=False):
    result = QFont(widget.font())
    result.setPixelSize(size)
    result.setBold(bold)
    return result


def avatar(painter, rect, icon, palette):
    painter.save()
    path = QPainterPath(); path.addEllipse(rect)
    painter.setClipPath(path)
    painter.fillRect(rect, palette["accent"].darker(260))
    if not icon.isNull():
        icon.paint(painter, rect.toRect(), Qt.AlignCenter)
    else:
        painter.setPen(Qt.NoPen); painter.setBrush(palette["accent"].lighter(150))
        painter.drawEllipse(QRectF(rect.x()+rect.width()*.36, rect.y()+rect.height()*.22,
                                  rect.width()*.28, rect.height()*.28))
        painter.drawRoundedRect(QRectF(rect.x()+rect.width()*.25, rect.y()+rect.height()*.56,
                                      rect.width()*.5, rect.height()*.25), 6, 6)
    painter.restore()


class SidebarButton(QPushButton):
    """Keep native button semantics, while avoiding QSS padding/icon/text clipping."""
    def __init__(self, title, owner, profile=False):
        super().__init__(title)
        self.owner = owner
        self.profile = profile
        self.compact = False
        self.setObjectName("sidebarProfile" if profile else "sidebarItem")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)

    def sizeHint(self):
        return QSize(48, 56 if self.profile else 46)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click(); return
        super().keyPressEvent(event)

    def icon_rect(self):
        size = 36 if self.profile else 24
        x = (self.width()-size)/2 if self.compact else 14
        return QRectF(x, (self.height()-size)/2, size, size)

    def paintEvent(self, event):
        c = colors(self.owner)
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        selected = self.isChecked()
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        fill = QColor(c["surface"])
        if selected:
            fill = QColor(c["accent"]); fill.setAlpha(65)
        elif self.underMouse() or self.isDown():
            fill = fill.lighter(125)
        p.setBrush(fill)
        p.setPen(QPen(c["accent"].lighter(125) if selected or self.profile or self.hasFocus() else c["edge"], 1.2))
        p.drawRoundedRect(rect, 13, 13)
        if selected and not self.profile:
            p.setPen(Qt.NoPen); p.setBrush(c["accent"].lighter(130))
            p.drawRoundedRect(QRectF(0, 8, 3, self.height()-16), 1.5, 1.5)
        icon_rect = self.icon_rect()
        if self.profile:
            avatar(p, icon_rect, self.icon(), c)
        else:
            self.icon().paint(p, icon_rect.toRect())
        if self.compact:
            return
        left = icon_rect.right()+12
        width = max(0, self.width()-left-(26 if self.profile else 12))
        p.setPen(c["text"]); p.setFont(font(self, 14, True))
        lines = self.text().split("\n")
        text = p.fontMetrics().elidedText(lines[0], Qt.ElideRight, int(width))
        if self.profile:
            p.drawText(QRectF(left, self.height()/2-21, width, 22), Qt.AlignVCenter, text)
            p.setFont(font(self, 11)); p.setPen(c["muted"])
            detail = p.fontMetrics().elidedText(lines[1] if len(lines)>1 else "", Qt.ElideRight, int(width))
            p.drawText(QRectF(left, self.height()/2+1, width, 20), Qt.AlignVCenter, detail)
            p.setPen(QPen(c["muted"], 1.8))
            x, y = self.width()-17, self.height()/2
            p.drawLine(QPoint(int(x-3), int(y-5)), QPoint(int(x+2), int(y)))
            p.drawLine(QPoint(int(x+2), int(y)), QPoint(int(x-3), int(y+5)))
        else:
            p.drawText(QRectF(left, 0, width, self.height()), Qt.AlignVCenter, text)


class SidebarGroup(QWidget):
    def __init__(self, title, owner):
        super().__init__()
        self.title, self.owner = title.upper(), owner
        self.setFixedHeight(24)
        self.setAccessibleName(title)

    def paintEvent(self, event):
        p = QPainter(self); p.setFont(font(self, 10, True))
        c = colors(self.owner); p.setPen(c["muted"])
        p.drawText(self.rect().adjusted(10, 0, 0, 0), Qt.AlignVCenter, self.title)
        start = 22+p.fontMetrics().horizontalAdvance(self.title)
        p.setPen(c["edge"])
        p.drawLine(start, self.height()//2, self.width()-10, self.height()//2)


class SidebarBrand(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        from ..logo import logo_icon
        self.logo = logo_icon()
        self.setAccessibleName("AniPresence")

    def configure(self, *_):
        self.update()

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        if self.width() < 100:
            self.logo.paint(p, int((self.width()-44)/2), int((self.height()-44)/2), 44, 44)
            return
        c = colors(self.owner); p.setFont(font(self, min(27, int(self.width()/8.4)), True))
        width = p.fontMetrics().horizontalAdvance("AniPresence")
        x = (self.width()-width)/2
        p.setPen(c["text"])
        p.drawText(QRectF(x, 0, width, self.height()), Qt.AlignVCenter, "Ani")
        x += p.fontMetrics().horizontalAdvance("Ani")
        p.setPen(c["accent"].lighter(125))
        p.drawText(QRectF(x, 0, width, self.height()), Qt.AlignVCenter, "Presence")


class AccountRow(QPushButton):
    def __init__(self, owner, name, connected, selected):
        super().__init__(name or "Default profile")
        self.owner, self.account = owner, name
        self.connected, self.selected = connected, selected
        self.setObjectName("accountChoice")
        self.setFixedHeight(62)
        self.setCursor(Qt.PointingHandCursor)
        self.status = "Connected" if connected else "Public profile" if name else "Local profile"
        self.setAccessibleName(f"{self.text()} · {self.status}" + (" · Active" if selected else ""))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click(); return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        c = colors(self.owner)
        if self.selected or self.underMouse() or self.hasFocus():
            fill = QColor(c["accent"]); fill.setAlpha(65 if self.selected else 28)
            p.setPen(QPen(c["accent"], 1) if self.hasFocus() else Qt.NoPen)
            p.setBrush(fill); p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1), 12, 12)
        if self.selected:
            p.setPen(QPen(c["text"], 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            path = QPainterPath(); path.moveTo(14,31); path.lineTo(19,36); path.lineTo(28,26); p.drawPath(path)
        icon = self.icon()
        url = self.owner.controller.cache.get(f"user:{self.account}:avatar") if self.account else ""
        if url:
            path = self.owner._cover_cache_path(url)
            if path.exists():
                pm = self.owner._images.get(path, 88, 88)
                if not pm.isNull():
                    icon = QIcon(pm)
            elif self.isVisible():
                self.owner._request_library_poster(url)
        avatar(p, QRectF(40, 9, 44, 44), icon, c)
        p.setFont(font(self, 16, True)); p.setPen(c["text"])
        title = p.fontMetrics().elidedText(self.text(), Qt.ElideRight, max(0,self.width()-110))
        p.drawText(QRectF(98, 7, self.width()-110, 25), Qt.AlignVCenter, title)
        p.setPen(Qt.NoPen); p.setBrush(QColor("#36d46f") if self.connected else c["muted"])
        p.drawEllipse(QRectF(98, 39, 8, 8))
        p.setFont(font(self, 12)); p.setPen(c["muted"])
        p.drawText(QRectF(112, 32, self.width()-124, 24), Qt.AlignVCenter, self.status)


class AnimatedPopup(QFrame):
    """Keep popup actions deferred until the closing transition completes."""
    offset = 10

    def __init__(self, owner):
        super().__init__(owner, Qt.Popup | Qt.FramelessWindowHint)
        self.owner = owner
        self._closing = False
        self._close_complete = False
        self._after_close = None
        self.motion = None
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_TranslucentBackground)

    def closeEvent(self, event):
        if not self._close_complete and self.isVisible() and self.animated():
            event.ignore()
            if not self._closing:
                self._closing = True
                self.animate(False)
            return
        super().closeEvent(event)
        callback, self._after_close = self._after_close, None
        if callback:
            # Release Qt's popup grab before opening a page or modal dialog.
            self.hide()
            callback()

    def animated(self):
        return self.owner.cfg.data.smooth_animations and self.owner.cfg.data.performance_profile != "low"

    def animate(self, opening):
        from .motion import duration
        if self.motion:
            self.motion.stop()
            self.motion.deleteLater()
        self.motion = QParallelAnimationGroup(self)
        opacity = QPropertyAnimation(self, b"windowOpacity")
        opacity.setStartValue(0.0 if opening else self.windowOpacity())
        opacity.setEndValue(1.0 if opening else 0.0)
        position = QPropertyAnimation(self, b"pos")
        end = self.pos()
        position.setStartValue(end+QPoint(0, self.offset) if opening else end)
        position.setEndValue(end if opening else end+QPoint(0, self.offset))
        for animation in (opacity, position):
            animation.setDuration(duration(self.owner.cfg.data, 170 if opening else 130))
            animation.setEasingCurve(QEasingCurve.OutCubic if opening else QEasingCurve.InCubic)
            self.motion.addAnimation(animation)
        if not opening:
            self.motion.finished.connect(self.finish_close)
        self.motion.start()

    def finish_close(self):
        self._close_complete = True
        self.close()

    def run_action(self, callback):
        if self._closing:
            return
        self._after_close = callback
        self.close()


class AccountPopup(AnimatedPopup):
    def __init__(self, owner):
        super().__init__(owner)
        self.setObjectName("accountSwitcher")
        self.setAccessibleName("Switch Accounts")
        body = QVBoxLayout(self); body.setContentsMargins(14, 18, 14, 18); body.setSpacing(10)
        from PySide6.QtWidgets import QLabel
        heading = QLabel("Switch Accounts")
        c = colors(owner)
        heading.setStyleSheet(f"background:transparent;color:{c['text'].name()};font-size:18px;font-weight:700;padding:0 10px 8px;")
        body.addWidget(heading)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget {background:transparent;border:0;}")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        host = QWidget(); rows = QVBoxLayout(host); rows.setContentsMargins(0,0,0,0); rows.setSpacing(2)
        self.rows = []
        active = owner.controller.active_anilist_account
        for name in dict.fromkeys([active, *owner.controller.anilist_accounts, ""]):
            connected = bool(name and (owner.cfg.data.anilist_sessions.get(name.casefold()) or
                (owner.cfg.data.anilist_access_token and owner.cfg.data.anilist_sync_account.casefold() == name.casefold())))
            row = AccountRow(owner, name, connected, name == active)
            if name == active:
                row.setIcon(owner._sidebar_account.icon())
            row.clicked.connect(lambda checked=False, account=name: self.choose(account))
            rows.addWidget(row); self.rows.append(row)
        scroll.setWidget(host); body.addWidget(scroll, 1)
        self.actions = []
        from .modern import navigation_icon
        for title, callback, icon in (("Add / connect account…", owner._connect_account_menu, 8),
                                       ("Account settings", owner._show_account_settings, 5)):
            button = SidebarButton(title, owner)
            button.setIcon(navigation_icon(icon, c["muted"].name()))
            button.setFixedHeight(46)
            button.clicked.connect(lambda checked=False, fn=callback: self.run_action(fn))
            body.addWidget(button); self.actions.append(button)
        self.resize(344, min(520, 174+len(self.rows)*64))
        owner._images.ready.connect(self.update_rows)
        import threading
        from .tasks import LatestTask
        self.stop = threading.Event()
        if not hasattr(owner, "_account_profile_task"):
            owner._account_profile_task = LatestTask(owner)
        owner._account_profile_task.completed.connect(self.profiles_loaded)
        QTimer.singleShot(0, self.load_profiles)

    def load_profiles(self):
        if not self.isVisible():
            return
        # One shared bounded worker; closing the flyout stops further lookups.
        controller, stop = self.owner.controller, self.stop
        names = [row.account for row in self.rows[:12] if row.account]
        def work():
            for name in names:
                if stop.is_set():
                    break
                if not controller.cache.get(f"user:{name}:avatar"):
                    try:
                        url = controller.anilist.fetch_user_profile(name)
                        if url:
                            controller.cache.set(f"user:{name}:avatar", url)
                    except Exception:
                        pass  # Keep a neutral avatar for unavailable profiles.
            return {}
        self.owner._account_profile_task.submit(stop, work)

    def profiles_loaded(self, token, result):
        if token is self.stop and self.isVisible():
            self.update_rows()

    def closeEvent(self, event):
        self.stop.set()
        super().closeEvent(event)

    def update_rows(self):
        for row in self.rows:
            row.update()

    def choose(self, account):
        self.run_action(lambda: self.owner._switch_account_menu(account))

    def present(self, anchor):
        origin = anchor.mapToGlobal(QPoint(anchor.width()+8, anchor.height()))
        screen = QApplication.screenAt(origin) or self.owner.screen()
        available = screen.availableGeometry().adjusted(8,8,-8,-8)
        self.resize(min(self.width(), available.width()), min(self.height(), available.height()))
        x = origin.x()
        if x+self.width() > available.right():
            x = anchor.mapToGlobal(QPoint(0,0)).x()-self.width()-8
        x = max(available.left(), min(x, available.right()-self.width()+1))
        y = max(available.top(), min(origin.y()-self.height(), available.bottom()-self.height()+1))
        if self.owner.cfg.data.navigation_layout == "top":
            x = max(available.left(), min(origin.x()-self.width()-8, available.right()-self.width()+1))
            y = min(origin.y()+6, available.bottom()-self.height()+1)
        self.move(x,y); self.show()
        if self.animated():
            self.animate(True)
        next((row for row in self.rows if row.selected), self.rows[0]).setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close(); return
        if event.key() in (Qt.Key_Down, Qt.Key_Up):
            buttons = [*self.rows, *self.actions]
            index = next((i for i,b in enumerate(buttons) if b.hasFocus()), 0)
            target = buttons[(index+(1 if event.key()==Qt.Key_Down else -1)) % len(buttons)]
            target.setFocus()
            self.findChild(QScrollArea).ensureWidgetVisible(target) if target in self.rows else None
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        c = colors(self.owner); p.setBrush(c["background"]); p.setPen(QPen(c["accent"].lighter(130),1.3))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),20,20)
