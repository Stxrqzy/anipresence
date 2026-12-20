"""Shared app branding for the window, tray, splash and onboarding."""
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget


_LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "logo_256.png"
_WORDMARK_PATH = _LOGO_PATH.with_name("wordmark.png")


class OrbitWordmark(QWidget):
    """Scale the transparent wordmark cleanly at any window size or DPI."""

    def __init__(self, parent=None, compact_icon=False):
        super().__init__(parent)
        self._pixmap = QPixmap(str(_WORDMARK_PATH))
        self._compact_icon = QPixmap(str(_LOGO_PATH)) if compact_icon else QPixmap()
        self._original = self._pixmap.toImage()
        self._colors = {}
        self.setAccessibleName("AniPresence")
        self.setObjectName("surfaceContent")

    def sizeHint(self):
        return QSize(200, 64)

    def configure(self, accent, theme):
        """Recolor the purple artwork while retaining its shading and alpha."""
        key = (accent, theme)
        if key not in self._colors:
            tint = QColor(accent)
            # The title bar displays at most 157 logical pixels. Keep 3x
            # resolution without recoloring the full asset on the UI thread.
            width = 480 if not self._compact_icon.isNull() else 1000
            image = self._original.scaledToWidth(width, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGBA8888)
            pixels = image.bits()
            # A fixed target hue makes the HSV tint linear in each pixel's
            # brightness and chroma. Compute channel weights only once.
            hue, saturation, _ = tint.getHsvF()[:3]
            rgb = QColor.fromHsvF(max(0, hue), saturation, 1).getRgbF()[:3]
            red, green, blue = (1 - component for component in rgb)
            scale = .66 if theme == "light" else 1.
            for offset in range(0, image.sizeInBytes(), 4):
                if not pixels[offset+3]:
                    continue
                r, g, b = pixels[offset], pixels[offset+1], pixels[offset+2]
                value = max(r, g, b)
                chroma = value - min(r, g, b)
                pixels[offset] = round(scale * (value - chroma * red))
                pixels[offset+1] = round(scale * (value - chroma * green))
                pixels[offset+2] = round(scale * (value - chroma * blue))
            if len(self._colors) >= 8:
                self._colors.clear()
            self._colors[key] = QPixmap.fromImage(image)
        if self._pixmap is not self._colors[key]:
            self._pixmap = self._colors[key]
            self.update()

    def paintEvent(self, event):
        pixmap = self._compact_icon if self.width() < 100 and not self._compact_icon.isNull() else self._pixmap
        if pixmap.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        size = pixmap.size().scaled(self.size(), Qt.KeepAspectRatio)
        target = QRectF((self.width()-size.width())/2, (self.height()-size.height())/2,
                        size.width(), size.height())
        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))


def logo_pixmap(size):
    """Load the bundled icon in source runs and PyInstaller installations."""
    pixmap = QPixmap(str(_LOGO_PATH))
    if pixmap.isNull():
        return None
    return pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def logo_icon(size=64):
    icon = QIcon()
    for resolution in sorted({16, 24, 32, 48, size, 128, 256}):
        pixmap = logo_pixmap(resolution)
        if pixmap is not None:
            icon.addPixmap(pixmap)
    return icon
