"""Bounded decoded-image cache; disk reads and resizing stay off the UI thread."""
from collections import OrderedDict
import os
from pathlib import Path
import re
import time
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QSize, Signal, Qt
from PySide6.QtGui import QImageReader, QPixmap


_COVER = re.compile(r"[a-f0-9]{20}\.(?:jpg|jpeg|png|webp|gif)")
_DAY = 86400


def prune_covers(folder, *, budget=512*1024*1024, now=None):
    """Only prune reproducible downloads. Never descend into user directories."""
    now = time.time() if now is None else now
    files = []
    total = 0
    try:
        if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)():
            return
        with os.scandir(folder) as entries:
            for entry in entries:
                if not _COVER.fullmatch(entry.name):
                    continue
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    stat = entry.stat(follow_symlinks=False)
                    total += stat.st_size
                    if stat.st_mtime < now-_DAY:
                        files.append((stat.st_mtime, Path(entry.path), stat.st_size))
                except OSError:
                    continue
    except OSError:
        return
    for modified, path, size in sorted(files):
        if total <= budget and modified >= now-90*_DAY:
            break
        try:
            if path.stat(follow_symlinks=False).st_mtime == modified:
                path.unlink()
                total -= size
        except OSError:
            continue


class _Result(QObject):
    ready = Signal(object, object)


class _Decode(QRunnable):
    def __init__(self, key, result, cover_dir):
        super().__init__()
        self.key, self.result = key, result
        self.cover_dir = cover_dir

    def run(self):
        path, width, height = self.key
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid():
            reader.setScaledSize(size.scaled(QSize(width, height), Qt.KeepAspectRatioByExpanding).boundedTo(size))
        image = reader.read()
        if (not image.isNull() and self.cover_dir and os.path.dirname(path) == self.cover_dir
                and _COVER.fullmatch(os.path.basename(path))):
            try:
                if os.path.getmtime(path) < time.time()-_DAY:
                    os.utime(path, follow_symlinks=False)
            except (OSError, NotImplementedError):
                pass
        self.result.ready.emit(self.key, image)


class ImageCache(QObject):
    ready = Signal()

    def __init__(self, parent=None, budget=96*1024*1024, *, cover_dir=None):
        super().__init__(parent)
        self.cover_dir = str(cover_dir) if cover_dir else None
        self.cache = OrderedDict()
        self.pending = set()
        self.failed = set()
        self.budget, self.bytes = budget, 0
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.result = _Result(self)
        self.result.ready.connect(self._loaded)

    def get(self, path, width=768, height=768):
        key = (str(path), int(width), int(height))
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key][0]
        if key not in self.pending and key not in self.failed and len(self.pending) < 24:
            self.pending.add(key)
            self.pool.start(_Decode(key, self.result, self.cover_dir))
        return QPixmap()

    def invalidate_missing(self,path=None):
        if path is None:self.failed.clear()
        else:self.failed={key for key in self.failed if key[0]!=str(path)}

    def set_budget(self, budget):
        self.budget = max(4*1024*1024, int(budget))
        self.trim(self.budget)

    def trim(self, limit):
        while self.cache and self.bytes > limit:
            _, (_, removed) = self.cache.popitem(last=False)
            self.bytes -= removed

    def _loaded(self, key, image):
        self.pending.discard(key)
        if image.isNull():
            if len(self.failed) >= 4096:
                self.failed.clear()
            self.failed.add(key)
        else:
            pixmap = QPixmap.fromImage(image)
            cost = image.sizeInBytes()
            if cost <= self.budget:
                self.trim(self.budget-cost)
                self.cache[key] = (pixmap, cost)
                self.bytes += cost
        self.ready.emit()
