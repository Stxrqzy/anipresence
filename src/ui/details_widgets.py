"""Artwork, compact metadata and library controls for the details page."""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap, QRadialGradient
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from .cinema import clear
from .details import ImageReveal, text
from .poster import draw_filled_pixmap


SYMBOLS = {
    "back": '<path d="M20 12H4m7-7-7 7 7 7"/>',
    "eye": '<path d="M2 12Q12 1 22 12Q12 23 2 12Z"/><circle cx="12" cy="12" r="3.3"/>',
    "play": '<path d="M6 4L20 12 6 20Z" fill="{color}"/>',
    "trailer": '<circle cx="12" cy="12" r="10"/><path d="M10 8L16 12 10 16Z" fill="{color}"/>',
    "bell": '<path d="M5 11q0-7 7-7t7 7v3l2 3H3l2-3ZM10 20q2 3 4 0M12 2v2"/>',
    "share": '<path d="M9 10.5l6-4m-6 7 6 4"/><circle cx="6" cy="12" r="3"/>'
             '<circle cx="18" cy="5" r="3"/><circle cx="18" cy="19" r="3"/>',
    "music": '<path d="M9 17V5l12-2v12M9 9l12-2"/><ellipse cx="6" cy="18" rx="3" ry="2.5"/>'
             '<ellipse cx="18" cy="16" rx="3" ry="2.5"/>',
    "queue": '<path d="M3 5h17M3 11h9M3 17h6M18 12v10M13 17h10"/>',
    "tv": '<rect x="2" y="4" width="20" height="14" rx="3"/><path d="M9 21h6"/>',
    "episodes": '<path d="M6 3h12M4 6h16"/><rect x="2" y="9" width="20" height="12" rx="2"/>'
                '<path d="M10 12l5 3-5 3Z"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v6l4 2"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18"/>',
    "studio": '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M9 8h1m4 0h1m-6 4h1m4 0h1m-4 9v-5h3v5"/>',
    "status": '<path d="M2 12h5l3-8 4 16 3-8h5"/>',
    "tags": '<path d="M3 3h9l10 10-9 9L3 12Z"/><circle cx="8" cy="8" r="1.3"/>',
    "title": '<path d="M4 7V4h16v3m-8-3v16m-4 0h8"/>',
    "star": '<path d="M12 2l3 6.4 7 .9-5 5 1.3 7-6.3-3.4-6.3 3.4 1.3-7-5-5 7-.9Z" fill="#ffcf63"/>',
    "grid": ''.join(f'<rect x="{x}" y="{y}" width="7" height="7" rx="1.4"/>'
                    for x in (3, 14) for y in (3, 14)),
    "list": '<path d="M3 5h1m4 0h13M3 12h1m4 0h13M3 19h1m4 0h13"/>',
    "search": '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>',
}


def icon(name, color="#ffffff"):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g fill="none" '
           f'stroke="{color}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">'
           f'{SYMBOLS[name].format(color=color)}</g></svg>')
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def icon_button(button, symbol, caption, size=40):
    button.setText("")
    button.setToolTip(caption)
    button.setAccessibleName(caption)
    button.setCursor(Qt.PointingHandCursor)
    button.setFixedSize(size, size)
    button.setIconSize(QSize(21, 21))
    button.setProperty("symbol", symbol)
    button.setStyleSheet(f"QPushButton {{padding:0;min-height:{size-2}px;border-radius:{min(19, size//2)}px;}}")
    return button


class Scene(QFrame):
    def __init__(self):
        super().__init__()
        self.url = ""
        self.reveal = ImageReveal(self)
        self.setObjectName("surfaceContent")

    def paintEvent(self, event):
        painter = QPainter(self)
        window = self.window()
        theme = getattr(window, "_applied_theme", "dark")
        base = QColor({"light": "#f6f6f8", "oled": "#000000"}.get(theme, "#0c0d11"))
        painter.fillRect(event.rect(), base)
        height = max(460, min(680, self.width() * .53))
        banner = QRectF(0, 0, self.width(), height)
        if not banner.intersects(QRectF(event.rect())):
            return
        # Keep a soft focal light behind the artwork, including while it loads.
        tint = QColor(window.cfg.data.accent)
        glow = QRadialGradient(self.width() * .78, height * .22, self.width() * .75)
        tint.setAlpha(115)
        glow.setColorAt(0, tint)
        tint.setAlpha(0)
        glow.setColorAt(1, tint)
        painter.fillRect(banner, glow)
        if self.url:
            image = window._images.get(window._cover_cache_path(self.url), 1800, 850)
            if image.isNull():
                window._request_library_poster(self.url)
            else:
                opacity = self.reveal.opacity((self.url, image.cacheKey()))
                painter.setOpacity(opacity)
                # Ease the crop into place without resampling a second pixmap.
                pad = height * .04 * (1 - opacity)
                draw_filled_pixmap(painter, banner.adjusted(-pad, -pad, pad, pad), image, 0)
                painter.setOpacity(1)
        # Protect the title and synopsis while keeping the right side vivid.
        shadow = QLinearGradient(0, 0, self.width(), 0)
        shade = QColor(base)
        for stop, alpha in ((0, 205), (.34, 170), (.63, 95), (.96, 12)):
            shade.setAlpha(alpha)
            shadow.setColorAt(stop, shade)
        painter.fillRect(banner, shadow)
        fade = QLinearGradient(0, 0, 0, height)
        for y, alpha in ((0, 132), (90, 32), (175, 114), (280, 192), (height * .8, 241), (height, 255)):
            shade.setAlpha(alpha)
            fade.setColorAt(y / height, shade)
        painter.fillRect(banner, fade)


class Chips(QWidget):
    """A single line of metadata; show genres that fit and keep the full list in the tooltip."""
    def __init__(self):
        super().__init__()
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(7)
        self.row.setAlignment(Qt.AlignLeft)
        self.setFixedHeight(28)
        self.values = []

    def render(self, entry, width):
        clear(self.row)
        self.values.clear()
        score = entry.get("mean_score")
        values = [f"{score / 10:.1f}" if score else "", entry.get("season_year"),
                  entry.get("format"), *(entry.get("genres") or [])]
        self.setToolTip(" · ".join(str(value) for value in values if value))
        for index, value in enumerate(values):
            if not value:
                continue
            chip = QFrame()
            chip.setObjectName("chip")
            chip.setStyleSheet("QFrame#chip {background:rgba(21,22,29,165);border-radius:13px;"
                               "border:1px solid rgba(255,255,255,45);}")
            row = QHBoxLayout(chip)
            row.setContentsMargins(10, 0, 10, 0)
            row.setSpacing(5)
            if not index:
                star = QLabel()
                star.setPixmap(icon("star", "#ffcf63").pixmap(14, 14))
                row.addWidget(star)
            label = text(str(value))
            label.setWordWrap(False)
            label.setStyleSheet("color:white;font-size:13px;font-weight:600;")
            row.addWidget(label)
            self.row.addWidget(chip)
            self.values.append(chip)
        self.setVisible(bool(self.values))
        self.fit(width)

    def fit(self, width):
        for chip in self.values:
            width -= chip.sizeHint().width()
            chip.setVisible(width >= 0)
            width -= self.row.spacing()
