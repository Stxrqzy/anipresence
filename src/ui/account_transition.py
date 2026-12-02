"""Account-bound loading surface: local preparation, followed by a short reveal."""
import time
from PySide6.QtCore import Qt, QRectF, QTimer, QEvent, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QLinearGradient
from PySide6.QtWidgets import QWidget, QGraphicsOpacityEffect
from .sidebar import colors, font
from ..logo import logo_pixmap


class AccountTransition(QWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.logo = logo_pixmap(192)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Switching accounts")
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.effect = QGraphicsOpacityEffect(self); self.setGraphicsEffect(self.effect)
        self.fade = QPropertyAnimation(self.effect,b"opacity",self)
        self.fade.setDuration(180); self.fade.setEasingCurve(QEasingCurve.OutCubic)
        self.fade.finished.connect(self.hide)
        self.clock = QTimer(self); self.clock.setInterval(30); self.clock.timeout.connect(self.update)
        self.reveal = QTimer(self); self.reveal.setSingleShot(True); self.reveal.timeout.connect(self.dismiss)
        self.started = time.monotonic()
        owner.installEventFilter(self); self.hide()

    def begin(self, account):
        self.fade.stop(); self.reveal.stop(); self.clock.stop()
        self.effect.setOpacity(1); self.started = time.monotonic()
        self.account = account or "Default profile"
        self.setGeometry(self.owner.rect()); self.show(); self.raise_(); self.setFocus()
        if self.animated():
            self.clock.start()
        self.repaint()  # Present before synchronous local-store/config preparation.

    def ready(self):
        # This is an indeterminate activity bar, never a fabricated completion percentage.
        self.reveal.start(max(0,round(350-(time.monotonic()-self.started)*1000))
                          if self.animated() else 0)

    def animated(self):
        return self.owner.cfg.data.smooth_animations and self.owner.cfg.data.performance_profile != "low"

    def dismiss(self):
        if self.animated():
            self.fade.setStartValue(1); self.fade.setEndValue(0); self.fade.start()
        else:
            self.hide()

    def hideEvent(self, event):
        self.clock.stop(); self.reveal.stop()
        super().hideEvent(event)

    def eventFilter(self, watched, event):
        if watched is self.owner and event.type() == QEvent.Resize:
            self.setGeometry(self.owner.rect())
        return False

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform)
        c = colors(self.owner); p.fillRect(self.rect(),c["background"])
        y = self.height()/2-150; size = min(156,self.height()/4)
        if self.logo:
            p.drawPixmap(QRectF((self.width()-size)/2,y,size,size),self.logo,QRectF(self.logo.rect()))
        p.setPen(c["text"]);p.setFont(font(self,26,True))
        p.drawText(QRectF(20,y+size+18,self.width()-40,44),Qt.AlignCenter,"Switching Accounts…")
        width = min(460,self.width()-80); bar = QRectF((self.width()-width)/2,y+size+88,width,12)
        p.setPen(Qt.NoPen);p.setBrush(c["surface"]);p.drawRoundedRect(bar,6,6)
        progress = (time.monotonic()-self.started) % 1.4 / 1.4 if self.clock.isActive() else .4
        band = QRectF(bar.left()+progress*(width-100),bar.top(),100,12)
        glow = QLinearGradient(band.topLeft(),band.topRight())
        glow.setColorAt(0,c["accent"]);glow.setColorAt(1,c["accent"].lighter(170))
        p.setBrush(glow);p.drawRoundedRect(band,6,6)
        p.setFont(font(self,14));p.setPen(c["muted"])
        p.drawText(QRectF(20,bar.bottom()+20,self.width()-40,30),Qt.AlignCenter,"Preparing your workspace…")
