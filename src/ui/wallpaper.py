"""Owned, bounded local animations; portable themes retain a still preview."""
import hashlib
from pathlib import Path

from PySide6.QtCore import QObject, QSaveFile, QIODevice, QSize, QTimer, Qt
from PySide6.QtGui import QImageReader, QPixmap

from .theme_art import import_art
from .theme_portable import MAX_IMAGE


def import_wallpaper(path, directory):
    reader = QImageReader(str(path))
    fmt = bytes(reader.format()).lower()
    if fmt not in (b"gif", b"webp") or not reader.supportsAnimation():
        return import_art(path, directory)
    size = reader.size()
    if (Path(path).stat().st_size > MAX_IMAGE or not size.isValid()
            or size.width()*size.height() > 2_100_000):
        raise ValueError("Animated wallpaper must be at most 8 MB and 2.1 megapixels.")
    if reader.imageCount() < 2:
        return import_art(path, directory)
    if reader.read().isNull():
        raise ValueError("Cannot open this animation.")
    with open(path, "rb") as stream:
        data = stream.read(MAX_IMAGE+1)
    if len(data) > MAX_IMAGE:
        raise ValueError("Animated wallpaper must be at most 8 MB.")
    folder = Path(directory) / "themes"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (hashlib.sha256(data).hexdigest()[:24] + "." + fmt.decode())
    if not target.exists():
        file = QSaveFile(str(target))
        if not file.open(QIODevice.WriteOnly) or file.write(data) != len(data) or not file.commit():
            raise ValueError("Could not save animated wallpaper.")
    return str(target)


class WallpaperPlayer(QObject):
    """Read one frame per tick, with no queue or decoded-frame history."""
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.advance)
        self.stop()

    def stop(self):
        self.timer.stop()
        self.path = ""
        self.reader = None
        self.frame = QPixmap()

    def source(self, path, still):
        cfg = self.owner.cfg.data
        if (not self.owner.isVisible() or self.owner.isMinimized() or not cfg.smooth_animations
                or not path.lower().endswith((".gif", ".webp"))):
            self.stop()
            return still
        if self.path != path:
            self.stop()
            self.path = path
            self.advance(refresh=False)
        return still if self.frame.isNull() else self.frame

    def advance(self, refresh=True):
        if self.reader is None:
            self.reader = QImageReader(self.path)
            size = self.reader.size()
            if (not size.isValid() or size.width()*size.height() > 2_100_000
                    or not self.reader.supportsAnimation() or self.reader.imageCount() < 2):
                self.reader = None
                return
            self.reader.setScaledSize(size.scaled(QSize(768, 768), Qt.KeepAspectRatio).boundedTo(size))
        image = self.reader.read()
        if image.isNull():
            self.reader = None
            return
        delay = max(80, self.reader.nextImageDelay())
        if not self.reader.canRead():
            self.reader = None
        self.frame = QPixmap.fromImage(image)
        self.timer.start(delay)
        if refresh:
            self.owner._update_ambient(frame_only=True)
