"""AniList character and production credits for the Cinema details page."""
import webbrowser
from functools import partial

from PySide6.QtCore import QRectF, Qt, Slot
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..anime.people import credits
from ..core.media_identity import media_id
from .poster import draw_filled_pixmap
from .tasks import LatestTask

_WIDTH, _HEIGHT, _GAP = 192, 288, 14


def _name(person):
    name = person.get("name") or {}
    return name.get("full") or name.get("native") or ""


def _open_profile(kind, identity):
    if isinstance(identity, int) and identity > 0:
        webbrowser.open(f"https://anilist.co/{kind}/{identity}")


class _Portrait(QAbstractButton):
    def __init__(self, owner, edge, kind, language):
        super().__init__()
        self.owner, self.edge, self.kind = owner, edge, kind
        node = edge["node"]
        self.name = _name(node)
        image = node.get("image") or {}
        self.url = image.get("large") or image.get("medium") or ""
        if not self.url.startswith("https://") or self.url.endswith("/default.jpg"):
            self.url = ""
        self.setFixedSize(_WIDTH, _HEIGHT)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(partial(_open_profile, kind, node.get("id")))
        self.voice = QPushButton(self)
        self.voice.setGeometry(6, _HEIGHT - 39, _WIDTH - 12, 30)
        self.voice.setStyleSheet("""
            QPushButton { background:transparent; border:0; padding:0; color:#e5e5e5; font-size:13px; }
            QPushButton:hover, QPushButton:focus { color:white; text-decoration:underline; }
        """)
        self.voice.clicked.connect(self.open_voice)
        self.set_language(language)

    def set_language(self, language):
        self.actors = [a for a in self.edge.get(language) or [] if a and _name(a)]
        if self.kind == "staff":
            self.detail = self.edge.get("role") or "Staff"
        elif self.actors:
            self.detail = "Voiced by " + ", ".join(map(_name, self.actors))
        else:
            self.detail = f"No {language} voice listed"
        self.voice.setVisible(bool(self.actors))
        if self.actors:
            self.voice.ensurePolished()
            label = self.voice.fontMetrics().elidedText(self.detail, Qt.ElideRight, self.voice.width() - 4)
            self.voice.setText(label.replace("&", "&&"))
            self.voice.setAccessibleName(self.detail)
            self.voice.setToolTip(self.detail + "\nOpen voice actor on AniList")
        self.setAccessibleName(f"{self.name} · {self.detail}")
        self.setToolTip(f"{self.name}\n{self.detail}\nOpen {self.kind} on AniList")
        self.update()

    def open_voice(self):
        if len(self.actors) == 1:
            _open_profile("staff", self.actors[0].get("id"))
        elif self.actors:
            menu = QMenu(self)
            menu.setAttribute(Qt.WA_DeleteOnClose)
            for actor in self.actors:
                menu.addAction(_name(actor).replace("&", "&&"), partial(_open_profile, "staff", actor.get("id")))
            menu.popup(self.voice.mapToGlobal(self.voice.rect().bottomLeft()))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 18, 18)
        p.setClipPath(clip)
        pm = None
        if self.url:
            pm = self.owner._images.get(self.owner._cover_cache_path(self.url), _WIDTH * 2, _HEIGHT * 2)
            if pm.isNull():
                self.owner._request_library_poster(self.url)
        font = QFont(self.font())
        font.setBold(True)
        if pm is None or pm.isNull():
            base = QLinearGradient(rect.topLeft(), rect.bottomRight())
            base.setColorAt(0, QColor("#394151"))
            base.setColorAt(1, QColor("#181923"))
            p.fillRect(rect, base)
            font.setPixelSize(48)
            p.setFont(font)
            p.setPen(QColor("#aab3c6"))
            initials = "".join(word[0] for word in self.name.split()[:2])
            p.drawText(rect.adjusted(0, 0, 0, -46), Qt.AlignCenter, initials.upper())
        else:
            draw_filled_pixmap(p, rect, pm, 0)
        shade = QLinearGradient(0, _HEIGHT * .5, 0, _HEIGHT)
        shade.setColorAt(0, QColor(0, 0, 0, 0))
        shade.setColorAt(.67, QColor(0, 0, 0, 186))
        shade.setColorAt(1, QColor(0, 0, 0, 235))
        p.fillRect(rect, shade)
        font.setPixelSize(17)
        p.setFont(font)
        p.setPen(Qt.white)
        label = QRectF(8, _HEIGHT - 61, _WIDTH - 16, 26)
        p.drawText(label, Qt.AlignCenter, p.fontMetrics().elidedText(self.name, Qt.ElideRight, _WIDTH - 16))
        if not self.actors:
            font.setBold(False)
            font.setPixelSize(13)
            p.setFont(font)
            p.setPen(QColor("#e5e5e5"))
            p.drawText(self.voice.geometry(), Qt.AlignCenter,
                       p.fontMetrics().elidedText(self.detail, Qt.ElideRight, _WIDTH - 16))
        if self.hasFocus() or self.underMouse():
            p.setClipping(False)
            p.setPen(QPen(Qt.white, 2))
            p.drawPath(clip)


class _Carousel(QScrollArea):
    def __init__(self, owner, identity, section):
        super().__init__()
        self.owner, self.identity, self.section = owner, identity, section
        self.language = "Japanese"
        self.kind, self.title = ("character", "Cast") if section == "characters" else ("staff", "Crew")
        self.setAccessibleName(self.title)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(_HEIGHT)
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        strip = QWidget()
        self.row = QHBoxLayout(strip)
        self.row.setSizeConstraint(QLayout.SetFixedSize)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(_GAP)
        self.setWidget(strip)
        strip.setAutoFillBackground(False)
        self.cards = []
        self.page = 0
        self.task = LatestTask(self)
        self.task.completed.connect(self.receive)
        self.more = QPushButton()
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.clicked.connect(self.load)
        self.row.addWidget(self.more)
        self.previous = self.arrow("‹", "Previous", -1)
        self.next = self.arrow("›", "Next", 1)
        bar = self.horizontalScrollBar()
        bar.rangeChanged.connect(self.position_arrows)
        bar.valueChanged.connect(self.position_arrows)

    def arrow(self, glyph, label, direction):
        button = QPushButton(glyph, self)
        button.setFixedSize(44, 44)
        button.setAccessibleName(f"{label} {self.title.lower()} credits")
        button.setCursor(Qt.PointingHandCursor)
        button.setStyleSheet("""
            QPushButton { border-radius:22px; background:rgba(12,12,15,175); color:white;
                          padding:0; border:1px solid rgba(255,255,255,65); font-size:30px; }
            QPushButton:hover, QPushButton:focus { background:rgba(12,12,15,225); border-color:white; }
        """)
        button.clicked.connect(partial(self.advance, direction))
        return button

    def advance(self, direction):
        bar = self.horizontalScrollBar()
        step = _WIDTH + _GAP
        bar.setValue(bar.value() + direction * step * max(1, self.viewport().width() // step))

    def position_arrows(self):
        bar = self.horizontalScrollBar()
        self.previous.setVisible(bar.value() > 0)
        self.next.setVisible(bar.value() < bar.maximum())
        self.previous.move(6, (_HEIGHT - 44) // 2)
        self.next.move(self.width() - 50, (_HEIGHT - 44) // 2)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.position_arrows()

    def showEvent(self, event):
        super().showEvent(event)
        if not self.page and not self.task.running:
            self.load()

    def status(self, caption, enabled=False):
        self.more.setText(caption)
        self.more.setEnabled(enabled)
        self.more.setVisible(bool(caption))

    def load(self):
        if not self.identity:
            self.status("Match this title with AniList to see credits.")
            return
        if self.task.running:
            return
        self.status(f"Loading {self.title.lower()}…")
        # The worker holds only plain values. Its delivery timer belongs to this row.
        page = self.page + 1
        self.task.submit(page, partial(credits, self.identity, self.section, page, bilingual=True))

    def receive(self, page, result):
        if "error" in result:
            self.status(f"Couldn’t load {self.title.lower()} · Retry", True)
            return
        self.page = page
        for edge in result["entries"]:
            if not edge or not _name(edge.get("node") or {}):
                continue
            card = _Portrait(self.owner, edge, self.kind, self.language)
            self.row.insertWidget(len(self.cards), card)
            self.cards.append(card)
        if result["more"]:
            self.status(f"Load more {self.title.lower()}", True)
        else:
            self.status("" if self.cards else f"No {self.title.lower()} listed on AniList.")

    def set_language(self, language):
        self.language = language
        for card in self.cards:
            card.set_language(language)


class CastCrewPanel(QWidget):
    """One immutable media identity per panel; credits load on first display."""
    def __init__(self, owner, entry):
        super().__init__()
        self.setObjectName("surfaceContent")
        identity = media_id(entry)
        self.cast = _Carousel(owner, identity, "characters")
        self.crew = _Carousel(owner, identity, "staff")
        # MainWindow coalesces download and decode completions on this timer.
        repaint = getattr(owner, "_image_repaint_timer", None)
        if repaint is not None:
            repaint.timeout.connect(self.refresh_artwork)
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)
        for carousel in (self.cast, self.crew):
            heading = QHBoxLayout()
            heading.setSpacing(16)
            title = QLabel(carousel.title)
            title.setObjectName("cinemaSection")
            heading.addWidget(title)
            if carousel is self.cast:
                heading.addWidget(self.language_toggle())
            heading.addStretch()
            body.addLayout(heading)
            body.addWidget(carousel)
            if carousel is self.cast:
                body.addSpacing(8)
        body.addStretch()

    def language_toggle(self):
        pill = QFrame()
        pill.setObjectName("castLanguage")
        pill.setAccessibleName("Voice language")
        pill.setStyleSheet("""
            QFrame#castLanguage { background:rgba(125,125,135,50); border-radius:18px; }
            QPushButton { border:1px solid transparent; background:transparent; padding:0 13px;
                          min-height:28px; font-size:13px; font-weight:600; border-radius:15px; }
            QPushButton:hover { background:rgba(125,125,135,55); }
            QPushButton:checked { background:#f4f4f5; color:#161619; }
            QPushButton:focus { border-color:#838ba0; }
        """)
        row = QHBoxLayout(pill)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(0)
        self.languages = QButtonGroup(pill)
        for index, caption in enumerate(("Japanese", "English")):
            button = QPushButton(caption)
            button.setFixedHeight(30)
            button.setCursor(Qt.PointingHandCursor)
            button.setCheckable(True)
            button.setChecked(index == 0)
            self.languages.addButton(button, index)
            row.addWidget(button)
        self.languages.buttonClicked.connect(self.change_language)
        return pill

    def change_language(self, button):
        self.cast.set_language(button.text())

    @Slot()
    def refresh_artwork(self):
        for carousel in (self.cast, self.crew):
            if carousel.isVisible():
                carousel.viewport().update()
