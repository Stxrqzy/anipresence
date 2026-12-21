"""Poster-grid library with real list counts, filters and stable sorting."""
import math
import time
from collections import OrderedDict
from PySide6.QtCore import (Qt, QRect, QRectF, QPoint, QPointF, QSize, Signal, QTimer, QEvent,
                            QPersistentModelIndex, QVariantAnimation, QEasingCurve)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPixmapCache, QIcon
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QGridLayout, QHBoxLayout,
                              QLabel, QLineEdit, QListWidget, QListWidgetItem, QListView,
                              QMenu, QPushButton, QStyledItemDelegate, QStyleOptionButton, QStyleOptionViewItem, QStyle, QVBoxLayout, QWidget, QSizePolicy)
from .poster import draw_filled_pixmap
from .motion import duration
from ..core.media_identity import MediaIdentity, normalized_title


STATUSES = (("CURRENT", "Watching"), ("REPEATING", "Rewatching"), ("PLANNING", "Plan to watch"),
            ("COMPLETED", "Completed"), ("PAUSED", "On hold"), ("DROPPED", "Dropped"))
SECTIONS = {"CURRENT": "Watching", "REPEATING": "Watching", "PLANNING": "Planning",
             "COMPLETED": "Completed", "PAUSED": "Paused", "DROPPED": "Dropped"}


class LibraryFilter(QPushButton):
    """A full-height tab with an independent count badge and keyboard focus."""
    def __init__(self, caption, section):
        super().__init__(caption)
        self.caption, self.section, self.count = caption, section, 0
        self.shown_count = 0
        self.counter = QVariantAnimation(self)
        self.counter.setEasingCurve(QEasingCurve.OutCubic)
        self.counter.valueChanged.connect(self._show_count)
        self.setCheckable(True)
        self.setFixedHeight(44)
        self.setCursor(Qt.PointingHandCursor)

    def set_count(self, count):
        self.counter.stop()
        cfg = getattr(self.window(), "cfg", None)
        if (cfg and self.isVisible() and cfg.data.smooth_animations and cfg.data.performance_profile != "low"
                and count != self.shown_count):
            self.counter.setDuration(duration(cfg.data, 350))
            self.counter.setStartValue(self.shown_count)
            self.counter.setEndValue(count)
            self.counter.start()
        else:
            self.shown_count = count
        self.count = count
        self.setText(f"{self.caption}  {count}")
        self.setAccessibleName(f"{self.caption}, {count} anime")
        self.updateGeometry(); self.update()

    def _show_count(self, value):
        self.shown_count = value
        self.update()

    def sizeHint(self):
        font=QFont(self.font());font.setWeight(QFont.DemiBold)
        return QSize(QFontMetrics(font).horizontalAdvance(self.caption)+100, 44)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        from .sidebar import colors
        w = self.window()
        palette = colors(w)
        ink = palette["text"]
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        self.style().drawControl(QStyle.CE_PushButton, option, p, self)
        p.setPen(QPen(ink, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        if self.section == "All":
            for x in (16, 23):
                for y in (17, 24): p.drawRoundedRect(QRectF(x,y,4,4),1,1)
        else:
            draw_status(p, QPointF(22, 22), self.section)
        count = str(self.shown_count)
        badge_width = max(29, self.fontMetrics().horizontalAdvance(count)+16)
        badge = QRectF(self.width()-badge_width-10, 10, badge_width, 24)
        tint = palette["muted"]
        tint.setAlpha(47)
        p.setPen(Qt.NoPen); p.setBrush(tint)
        p.drawRoundedRect(badge, 12, 12)
        p.setPen(ink)
        font = QFont(self.font()); font.setWeight(QFont.DemiBold); p.setFont(font)
        p.drawText(badge, Qt.AlignCenter, count)
        title = QRectF(40, 0, max(1, badge.left()-47), self.height())
        p.drawText(title, Qt.AlignVCenter, p.fontMetrics().elidedText(self.caption, Qt.ElideRight, int(title.width())))
        p.end()


def draw_status(p, c, status):
    if status in ("Watching", "CURRENT"):
        path = QPainterPath(c + QPointF(-9, 0))
        path.quadTo(c + QPointF(0, -10), c + QPointF(9, 0))
        path.quadTo(c + QPointF(0, 10), c + QPointF(-9, 0))
        p.drawPath(path)
        p.drawEllipse(c, 3, 3)
    elif status == "REPEATING":
        p.drawArc(QRectF(c.x()-7,c.y()-7,14,14),30*16,270*16)
        p.drawLine(c+QPointF(7,-3),c+QPointF(7,-8));p.drawLine(c+QPointF(7,-3),c+QPointF(2,-3))
    elif status in ("Completed", "COMPLETED"):
        path=QPainterPath(c+QPointF(-6,0));path.lineTo(c+QPointF(-1,5));path.lineTo(c+QPointF(7,-5));p.drawPath(path)
    elif status in ("Paused", "PAUSED"):
        for x in (-3,3):p.drawLine(c+QPointF(x,-6),c+QPointF(x,6))
    elif status == "REMOVE":
        p.drawRect(QRectF(c.x()-5,c.y()-4,10,11))
        p.drawLine(c+QPointF(-7,-6),c+QPointF(7,-6));p.drawLine(c+QPointF(-2,-8),c+QPointF(2,-8))
        for x in (-2,2):p.drawLine(c+QPointF(x,-1),c+QPointF(x,4))
    elif status in ("Dropped", "DROPPED"):
        p.drawLine(c+QPointF(-5,-5),c+QPointF(5,5));p.drawLine(c+QPointF(5,-5),c+QPointF(-5,5))
    elif status in ("Planning", "PLANNING"):
        bookmark=QPainterPath(c+QPointF(-5,-7));bookmark.lineTo(c+QPointF(5,-7))
        bookmark.lineTo(c+QPointF(5,7));bookmark.lineTo(c+QPointF(0,3));bookmark.lineTo(c+QPointF(-5,7));bookmark.closeSubpath();p.drawPath(bookmark)
    else:
        p.drawLine(c+QPointF(-6,0),c+QPointF(6,0)); p.drawLine(c+QPointF(0,-6),c+QPointF(0,6))


def draw_corner(p, badge, status, pixmap=None, area=None):
    """One frosted surface and glyph treatment for actions over artwork."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    radius = badge.width() * .35
    clip = QPainterPath()
    clip.addRoundedRect(badge, radius, radius)
    if pixmap is not None and not pixmap.isNull():
        p.save()
        p.setClipPath(clip, Qt.IntersectClip)
        key = f"ap-badge:{pixmap.cacheKey()}"
        blurred = QPixmapCache.find(key)
        if blurred is None:
            blurred = pixmap.scaled(18, 28, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            QPixmapCache.insert(key, blurred)
        draw_filled_pixmap(p, area, blurred, 20)
        p.restore()
    sheen = QLinearGradient(badge.topLeft(), badge.bottomRight())
    sheen.setColorAt(0, QColor(255, 255, 255, 215))
    sheen.setColorAt(1, QColor(235, 240, 247, 175))
    p.fillPath(clip, sheen)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 150), 1))
    p.drawPath(clip)
    p.setPen(QPen(QColor("#20232d"), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    draw_status(p, badge.center(), status)
    p.restore()


class RemoveCorner(QPushButton):
    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(34, 34)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        draw_corner(p, rect, "DROPPED")
        if self.hasFocus() or self.underMouse():
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(self.window().cfg.data.accent), 2))
            p.drawRoundedRect(rect, 11, 11)
        p.end()


def status_icon(status, light):
    pixmap = QPixmap(40,40);pixmap.fill(Qt.transparent);pixmap.setDevicePixelRatio(2)
    p=QPainter(pixmap);p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#dc586a" if status=="REMOVE" else "#5d536c" if light else "#c6c1ce"),1.7,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    draw_status(p,QPointF(10,10),status);p.end()
    return QIcon(pixmap)


class StatusMenu(QMenu):
    """Frosted popup shared by poster corner actions and the details eye."""
    def __init__(self, parent, light):
        super().__init__(parent)
        self.light = light
        self.setMinimumWidth(230)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.frost = QPixmap()
        self.setStyleSheet(f"""
            QMenu {{background:transparent;color:{'#24202b' if light else 'white'};
                   border:0;padding:7px;font-size:14px;}}
            QMenu::item {{padding:10px 32px 10px 10px;border-radius:9px;}}
            QMenu::item:selected {{background:rgba(130,125,150,60);}}
            QMenu::item:disabled {{color:#9797a2;}}
            QMenu::indicator {{width:0px;height:0px;}}
            QMenu::separator {{height:1px;background:rgba(130,125,150,80);margin:5px;}}
        """)

    def showEvent(self, event):
        super().showEvent(event)
        from .frost import capture
        self.frost = capture(self)

    def paintEvent(self, event):
        from .frost import draw
        draw(self, self.frost, self.light)
        super().paintEvent(event)
        painter = QPainter(self);painter.setRenderHint(QPainter.Antialiasing)
        for action in self.actions():
            if action.isChecked():
                rect = self.actionGeometry(action)
                center = QPointF(rect.right()-16, rect.center().y())
                color = QColor("#332b40" if self.light else "#f3eff9")
                painter.setPen(QPen(color, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                path=QPainterPath(center+QPointF(-4,0));path.lineTo(center+QPointF(-1,3));path.lineTo(center+QPointF(5,-4))
                painter.drawPath(path)


def draw_star(painter, center):
    star = QPainterPath()
    for i in range(10):
        angle = -math.pi/2+i*math.pi/5
        radius = 6 if i%2 == 0 else 2.8
        point = center+QPointF(math.cos(angle)*radius, math.sin(angle)*radius)
        star.moveTo(point) if i == 0 else star.lineTo(point)
    star.closeSubpath()
    painter.fillPath(star, QColor("#f5d976"))


class PosterDelegate(QStyledItemDelegate):
    def __init__(self, parent):
        super().__init__(parent)
        self.frames = OrderedDict()
        self.frame_bytes = 0
        self.reveals=OrderedDict()
        self.reveal_timer=QTimer(self);self.reveal_timer.setInterval(16)
        self.reveal_timer.timeout.connect(self._reveal_tick)

    def _reveal_tick(self):
        now = time.monotonic()
        grid = self.parent()
        # Invalidate only cards whose artwork has just arrived.
        remaining = False
        for key, (start, end, index) in list(self.reveals.items()):
            if index is None:
                continue
            if index.isValid() and grid.isVisible():
                grid.viewport().update(grid.visualRect(index))
            if now >= end or not index.isValid():
                self.reveals[key] = (start, end, None)
            else:
                remaining = True
        if not remaining:
            self.reveal_timer.stop()

    def sizeHint(self, option, index):
        return self.parent().gridSize()

    def paint(self, painter, option, index):
        window = self.parent().window()
        raw = index.data(Qt.UserRole)
        entry = window._artwork.enrich(raw, priority=5, images=("poster",))
        area = self.parent().poster_rect(option.rect)
        cover = entry.get("cover") or ""
        dpr = painter.device().devicePixelRatioF()
        pixmap = window._images.get(window._cover_cache_path(cover), math.ceil(area.width()*dpr), math.ceil(area.height()*dpr)) if cover else QPixmap()
        if pixmap.isNull() and cover:
            window._request_library_poster(cover)
        key = (tuple(entry.get(field) for field in ("title", "title_english", "cover", "progress", "episodes", "mean_score", "status", "library_section","relation","season_year","suggestion_reason","format","airing_at","next_episode")),
               tuple(entry.get("genres") or []),
               option.rect.width(),option.rect.height(),dpr,pixmap.cacheKey(),window._applied_theme,window.cfg.data.accent,option.font.key())
        if key not in self.frames:
            frame = QPixmap(math.ceil(option.rect.width()*dpr),math.ceil(option.rect.height()*dpr))
            frame.setDevicePixelRatio(dpr);frame.fill(Qt.transparent)
            local = QStyleOptionViewItem(option);local.rect=QRect(0,0,option.rect.width(),option.rect.height())
            local.state &= ~(QStyle.State_Selected|QStyle.State_MouseOver)
            canvas=QPainter(frame);self._paint_card(canvas,local,entry,pixmap);canvas.end()
            cost=frame.width()*frame.height()*4
            limit = 8 if window.cfg.data.performance_profile == "low" else 24
            while self.frames and self.frame_bytes+cost>limit*1024*1024:
                _,old=self.frames.popitem(last=False)
                self.frame_bytes-=old.width()*old.height()*4
            self.frames[key]=frame;self.frame_bytes+=cost
        self.frames.move_to_end(key)
        painter.save()
        if self.parent().motion_enabled() and not pixmap.isNull():
            reveal=(cover,pixmap.cacheKey())
            if reveal not in self.reveals:
                start = time.monotonic()
                self.reveals[reveal] = (start, start + duration(window.cfg.data, 200)/1000, QPersistentModelIndex(index))
                while len(self.reveals)>256:self.reveals.popitem(last=False)
                self.reveal_timer.start()
            start, end, _ = self.reveals[reveal]
            opacity=min(1,(time.monotonic()-start)/(end-start))
            painter.setOpacity(opacity)
        lift = self.parent().lift(index)
        if lift:
            center = area.center()
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            # Keep the top edge and the status button inside their hit areas.
            scale = 1 + (8 / max(1, area.height())) * lift
            painter.translate(center.x(), center.y())
            painter.scale(scale, scale)
            painter.translate(-center.x(), -center.y())
        painter.drawPixmap(option.rect.topLeft(), self.frames[key])
        selected = bool(option.state & QStyle.State_Selected)
        if selected or lift or option.state & QStyle.State_MouseOver:
            painter.setRenderHint(QPainter.Antialiasing)
            edge = QColor(window.cfg.data.accent).lighter(125)
            if not selected and self.parent().motion_enabled():
                edge.setAlphaF(lift)
            painter.setPen(QPen(edge, 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(area, 20, 20)
        painter.restore()

    def _paint_card(self, painter, option, entry, pixmap):
        window = self.parent().window()
        area = self.parent().poster_rect(option.rect)
        catalogue = self.parent().catalogue
        light = window._applied_theme == "light"
        p = painter; p.save(); p.setRenderHint(QPainter.Antialiasing)
        if not pixmap.isNull():
            draw_filled_pixmap(p, area, pixmap, 20)
        else:
            from .details import artwork_placeholder
            p.setPen(Qt.NoPen); p.setBrush(QColor("#ded8eb" if light else "#202020")); p.drawRoundedRect(area, 20, 20)
            artwork_placeholder(p,area,light)
        clip = QPainterPath(); clip.addRoundedRect(area, 20, 20)
        p.setClipPath(clip, Qt.IntersectClip)
        gradient = QLinearGradient(0, area.top()+area.height()*.42, 0, area.bottom())
        gradient.setColorAt(0, QColor(0,0,0,0)); gradient.setColorAt(1, QColor(0,0,0,238))
        p.fillRect(area, gradient)
        scale = getattr(window.cfg.data, "text_scale", 100) / 100
        font = QFont(option.font); font.setPixelSize(round((16 if catalogue else 14)*scale)); font.setWeight(QFont.DemiBold)
        p.setFont(font); p.setPen(Qt.white)
        title = entry.get("title_english") or entry.get("title") or "Unknown"
        title_rect = area.adjusted(10, area.height()-65, -10, -35)
        align = Qt.AlignLeft | Qt.AlignVCenter if catalogue else Qt.AlignCenter
        p.drawText(title_rect, align, p.fontMetrics().elidedText(title, Qt.ElideRight, int(title_rect.width())))
        font.setPixelSize(round(12*scale)); font.setWeight(QFont.Normal); p.setFont(font)
        count = entry.get("episodes")
        score = entry.get("mean_score")
        text = f"{count} eps" if count else "Episodes TBA"
        if entry.get("genres"):
            text = f"{entry['genres'][0][:9]} · {count or '—'} eps"
        p.setPen(QColor("#f5d976") if score else QColor("#dad6e1"))
        meta = area.adjusted(8, area.height()-34, -8, -10)
        if catalogue:
            from datetime import datetime
            genre = (entry.get("genres") or [entry.get("format") or "Anime"])[0]
            text = f"{genre} · {count} eps" if count else genre
            if entry.get("airing_at"):
                text = f"Ep {entry.get('next_episode') or '?'} · {datetime.fromtimestamp(entry['airing_at']):%a %H:%M}"
            p.setPen(QColor("#edeaf3"))
            info = meta.adjusted(2, 0, -44 if score else -2, 0)
            if count and not entry.get("airing_at") and p.fontMetrics().horizontalAdvance(text) > info.width():
                text = f"{count} eps"
            p.drawText(info, align, p.fontMetrics().elidedText(text, Qt.ElideRight, int(info.width())))
            if score:
                p.setPen(QColor("#ffda62"))
                font.setBold(True)
                p.setFont(font)
                rating = f"{score/10:.1f}"
                draw_star(p, QPointF(meta.right()-12-p.fontMetrics().horizontalAdvance(rating), meta.center().y()))
                p.drawText(meta.adjusted(0,0,-2,0), Qt.AlignVCenter | Qt.AlignRight, rating)
        elif score:
            rating = f"{score/10:.1f}"
            width = p.fontMetrics().horizontalAdvance(text)
            total = width + 29 + p.fontMetrics().horizontalAdvance(rating)
            x = meta.center().x()-total/2
            p.drawText(QRectF(x, meta.top(), width, meta.height()), Qt.AlignVCenter, text)
            center = QPointF(x+width+16, meta.center().y())
            draw_star(p, center)
            p.drawText(QRectF(x+width+29,meta.top(),40,meta.height()),Qt.AlignVCenter,rating)
        else:
            p.drawText(meta, Qt.AlignCenter, text)
        status = entry.get("library_section")
        draw_corner(p, self.parent().corner_rect(area), entry.get("status") or status, pixmap, area)
        p.setClipping(False)
        font.setBold(False)
        p.setFont(font)
        progress = entry.get("progress") or 0
        if status and status != "Planning":
            p.setPen(QColor("#71657e" if light else "#aeaeae"))
            text = f"{progress:,}/{count:,} watched" if count else f"{progress:,} watched"
            p.drawText(QRectF(area.left()+2,area.bottom()+7,area.width()-4,22),Qt.AlignLeft|Qt.AlignVCenter,text)
        elif entry.get("relation"):
            p.setPen(QColor("#666666" if light else "#bbbbbb"))
            label=entry["relation"]+(f" · {entry['season_year']}" if entry.get("season_year") else "")
            p.drawText(QRectF(area.left()+2,area.bottom()+7,area.width()-4,22),Qt.AlignLeft|Qt.AlignVCenter,label)
        elif entry.get("suggestion_reason"):
            p.setPen(QColor("#666666" if light else "#bbbbbb"))
            label=p.fontMetrics().elidedText(entry["suggestion_reason"],Qt.ElideRight,int(area.width()-4))
            p.drawText(QRectF(area.left()+2,area.bottom()+7,area.width()-4,22),Qt.AlignLeft|Qt.AlignVCenter,label)
        p.restore()


class PosterGrid(QListWidget):
    status_requested = Signal(object, object)
    def __init__(self, catalogue=False):
        super().__init__()
        self.catalogue = catalogue
        self.setViewMode(QListView.IconMode)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setWrapping(True)
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet("QListWidget { background: transparent; border: none; padding: 0; } "
                           "QListWidget::item { padding: 0; margin: 0; border: none; }")
        self.setItemDelegate(PosterDelegate(self))
        self.setMinimumHeight(280)
        self.setGridSize(QSize(190, 302))
        # Coalesce bulk inserts. A short, single row needs centering too.
        self.layout_timer = QTimer(self, singleShot=True)
        self.layout_timer.timeout.connect(self.reflow)
        self.model().modelReset.connect(self._row_count_changed)
        self.model().rowsInserted.connect(self._row_count_changed)
        self.model().rowsRemoved.connect(self._row_count_changed)
        self._loading = False
        self.skeleton_timer = QTimer(self, interval=50)
        self.skeleton_timer.timeout.connect(self._skeleton_tick)
        self.preview = None
        self.setAccessibleName("Anime posters")
        self.setAccessibleDescription("Press P for a preview, Enter for details or Space for library actions.")
        self._hover = QPersistentModelIndex()
        self._lifts = {}
        self.hover_timer = QTimer(self, interval=16)
        self.hover_timer.timeout.connect(self._advance_hover)
        self.entered.connect(self._hover_item)
        self.viewportEntered.connect(self.reset_hover)
        self.verticalScrollBar().valueChanged.connect(self.reset_hover)
        self.model().modelAboutToBeReset.connect(self.reset_hover)
        self.model().rowsAboutToBeRemoved.connect(self.reset_hover)
        self.model().rowsInserted.connect(self._describe_posters)
        self.model().dataChanged.connect(self._poster_changed)

    def _describe_posters(self, parent, first, last):
        for row in range(first, last+1):
            item = self.item(row)
            entry = item.data(Qt.UserRole) or {}
            item.setData(Qt.AccessibleTextRole, entry.get("title_english") or entry.get("title") or "Anime")

    def _poster_changed(self, first, last, roles):
        if self.preview and self.preview.grid is self and (not roles or Qt.UserRole in roles):
            if first.row() <= self.preview.index.row() <= last.row():
                self.preview.dismiss()

    def _preview_item(self, index, keyboard=False):
        if self.preview is None:
            from .poster_preview import PosterPreview
            owner = self.window()
            if not hasattr(owner, "_poster_preview"):
                owner._poster_preview = PosterPreview(owner)
            self.preview = owner._poster_preview
        self.preview.target(self, index, keyboard)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        pos = event.position()
        item = self.itemAt(pos.toPoint())
        if (item and not event.buttons() and self.poster_rect(self.visualItemRect(item)).contains(pos)
                and not self.badge_rect(item).contains(pos)):
            self._preview_item(self.indexFromItem(item))
        elif self.preview and self.preview.grid is self:
            self.preview.leave_poster()

    def motion_enabled(self):
        cfg = self.window().cfg.data
        return cfg.smooth_animations and cfg.performance_profile != "low"

    def lift(self, index):
        t = self._lifts.get(QPersistentModelIndex(index), 0) if self._lifts else 0
        return t*t*(3-2*t)

    def _hover_item(self, index):
        if not self.motion_enabled():
            return
        self._hover = QPersistentModelIndex(index)
        if index.isValid():
            self._lifts.setdefault(self._hover, 0.)
        if self._lifts and not self.hover_timer.isActive():
            self._last_tick = time.monotonic()
            self.hover_timer.start()

    def _advance_hover(self):
        if not self.motion_enabled():
            self.reset_hover()
            return
        now = time.monotonic()
        step = min(1., (now - self._last_tick)*1000 / duration(self.window().cfg.data, 170))
        self._last_tick = now
        moving = False
        for index, value in list(self._lifts.items()):
            target = 1. if index == self._hover and index.isValid() else 0.
            value = min(1., value + step) if target else max(0., value - step)
            if value:
                self._lifts[index] = value
            else:
                del self._lifts[index]
            if index.isValid():
                self.viewport().update(self.visualRect(index))
            moving |= value != target
        if not moving:
            self.hover_timer.stop()

    def reset_hover(self):
        if self.preview and self.preview.grid is self:
            self.preview.dismiss()
        if self.skeleton_timer.isActive() and not self.motion_enabled():
            self.skeleton_timer.stop()
        if self._lifts:
            self.hover_timer.stop()
            self._lifts.clear()
            self._hover = QPersistentModelIndex()
            self.viewport().update()

    def viewportEvent(self, event):
        if event.type() == QEvent.ToolTip:
            # The interactive preview replaces native (non-hoverable) tooltips.
            event.ignore()
            return True
        if event.type() == QEvent.Leave:
            if getattr(self, "preview", None) and self.preview.grid is self:
                self.preview.leave_poster()
            if getattr(self, "_lifts", None):
                self._hover_item(QPersistentModelIndex())
        return super().viewportEvent(event)

    def hideEvent(self, event):
        self.reset_hover()
        self.skeleton_timer.stop()
        self.release_frames()
        super().hideEvent(event)

    def release_frames(self):
        self.itemDelegate().reveal_timer.stop()
        delegate = self.itemDelegate()
        delegate.frames.clear()
        delegate.frame_bytes = 0
        delegate.reveals.clear()

    @property
    def loading(self):
        return self._loading

    @loading.setter
    def loading(self, value):
        self._loading = value
        if not value:
            self.skeleton_timer.stop()
        self.viewport().update()

    def _skeleton_tick(self):
        if (not self.isVisible() or self.count() or not self.loading or not self.motion_enabled()
                or self.window().isMinimized() or self.visibleRegion().isEmpty()):
            self.skeleton_timer.stop()
            return
        self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.count() or not self.loading:
            return
        view = self.viewport()
        width, height = self.gridSize().width(), self.gridSize().height()
        columns = max(1, view.width()//width)
        p = QPainter(view)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        light = self.window()._applied_theme == "light"
        base = QColor("#e5e3ed" if light else "#23232d")
        fill = base
        if self.motion_enabled() and self.isVisible() and not self.window().isMinimized():
            if not self.skeleton_timer.isActive():
                self.skeleton_timer.start()
            x = (time.monotonic() % 1.8)/1.8*(view.width()+2*width) - width
            fill = QLinearGradient(x-width, 0, x+width, -width*.4)
            fill.setColorAt(0, base)
            fill.setColorAt(.5, base.lighter(106 if light else 140))
            fill.setColorAt(1, base)
        for i in range(columns*math.ceil(view.height()/height)):
            rect = self.poster_rect(QRectF(i%columns*width, i//columns*height, width, height))
            p.setBrush(fill)
            p.drawRoundedRect(rect, 20, 20)
            p.setBrush(QColor(0, 0, 0, 18) if light else QColor(255, 255, 255, 24))
            for offset, fraction in ((54, .78), (30, .5)):
                p.drawRoundedRect(QRectF(rect.left()+12, rect.bottom()-offset, rect.width()*fraction, 12), 6, 6)
        p.end()

    def poster_rect(self, rect):
        return QRectF(rect).adjusted(7, 5, -7, -33)

    @staticmethod
    def corner_rect(area):
        return QRectF(area.right()-46, area.top()+12, 34, 34)

    def badge_rect(self, item):
        area = self.poster_rect(self.visualItemRect(item))
        return self.corner_rect(area).translated(0, -round(4 * self.lift(self.indexFromItem(item))))

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item and event.button() == Qt.LeftButton and self.badge_rect(item).contains(event.position()):
            self.setCurrentItem(item)
            self.status_requested.emit(item.data(Qt.UserRole), self.viewport().mapToGlobal(self.badge_rect(item).bottomLeft().toPoint()))
            event.accept()
            return
        super().mousePressEvent(event)

    def contextMenuEvent(self, event):
        self.reset_hover()
        item = self.itemAt(event.pos()) or self.currentItem()
        if item:
            self.status_requested.emit(item.data(Qt.UserRole), event.globalPos())
            event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_P and not event.modifiers() and self.currentItem():
            if not event.isAutoRepeat():
                self._preview_item(self.currentIndex(), keyboard=True)
            event.accept()
            return
        if self.preview and self.preview.grid is self:
            self.preview.dismiss()
        if event.key() == Qt.Key_Space and self.currentItem():
            item=self.currentItem()
            self.status_requested.emit(item.data(Qt.UserRole), self.viewport().mapToGlobal(self.badge_rect(item).bottomLeft().toPoint()))
            event.accept();return
        super().keyPressEvent(event)

    def resizeEvent(self, event):
        self.reset_hover()
        super().resizeEvent(event)
        self.reflow()

    def _row_count_changed(self, parent=None, first=0, last=0):
        if first < 8 and self.isWrapping() and not self.layout_timer.isActive():
            self.layout_timer.start()

    def reflow(self):
        # Center the viewport itself so painting, hit testing and previews agree.
        space = self.contentsRect().width()
        bar = self.verticalScrollBar().width() if self.verticalScrollBar().isVisible() else 0
        available = space - 2*bar
        columns = max(1, min(8, available//210))
        # Qt wraps the final icon if the row ends exactly at the viewport edge.
        width = max(140, (available-1)//columns)
        used = min(columns, self.count() or columns)
        margin = max(0, (space - used*width)//2)
        right = max(0, space-used*width-margin-bar-1)
        if (self.viewportMargins().left(), self.viewportMargins().right()) != (margin, right):
            self.setViewportMargins(margin, 0, right, 0)
        height = int((width-14)*1.5)+38
        size = QSize(width, height)
        if size != self.gridSize():
            self.setGridSize(size)
            self.doItemsLayout()


class LibraryPanel(QWidget):
    activated = Signal(object)
    calendar_requested = Signal()
    status_changed = Signal(object, str)

    def __init__(self):
        super().__init__()
        # Let the panel shrink before reflowing its toolbar. Otherwise the old
        # single-row minimum can pin a QScrollArea wider than its viewport.
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.entries = []
        self.section = "All"
        self.pending_edits = set()
        self.layout_root = QVBoxLayout(self); self.layout_root.setContentsMargins(0,0,0,0);self.layout_root.setSpacing(16)
        self.bar = QGridLayout();self.bar.setContentsMargins(0,0,0,0);self.bar.setSpacing(12)
        self.tabs = QWidget(); tab_layout=QGridLayout(self.tabs);tab_layout.setContentsMargins(0,0,0,0);tab_layout.setSpacing(8)
        self.buttons = {}
        for section, label in (("All","All"),("Watching","Watching"),("Planning","Plan to watch"),("Completed","Completed")):
            btn=LibraryFilter(label,section)
            btn.clicked.connect(lambda checked=False,s=section:self.select_section(s))
            self.buttons[section]=btn;tab_layout.addWidget(btn,0,len(self.buttons)-1)
        self.tools=QWidget();tools=QHBoxLayout(self.tools);tools.setContentsMargins(0,0,0,0);tools.setSpacing(8)
        self.search=QLineEdit();self.search.setPlaceholderText("Search list…");self.search.setClearButtonEnabled(True);self.search.setMinimumWidth(100)
        tools.addWidget(self.search,1)
        self.sort=QComboBox();self.sort.addItems(["Recently added","Title A–Z","Highest score","Newest year","Most episodes"]);tools.addWidget(self.sort)
        self.filters_button=QPushButton("Filters");self.filters_button.setCheckable(True);tools.addWidget(self.filters_button)
        more=QPushButton("More");more.setFixedWidth(78);tools.addWidget(more)
        menu=QMenu(more)
        menu.addAction("Calendar", self.calendar_requested.emit);menu.addAction("Reset filters", self.reset_filters);more.setMenu(menu)
        menu.addAction("Smart Queue", lambda: self.window()._open_organization())
        menu.addAction("Collections", lambda: self.window()._open_organization("Collections"))
        menu.addAction("Backlog", lambda: self.window()._open_organization("Backlog"))
        menu.addAction("Advanced editor", lambda: self.window()._open_library_editor())
        menu.addAction("MyAnimeList…", lambda: self.window().mal_panel.open_list())
        self.bar.addWidget(self.tabs,0,0);self.bar.addWidget(self.tools,0,1);self.bar.setColumnStretch(1,1)
        self.layout_root.addLayout(self.bar)
        self.filter_box=QWidget();filters=QHBoxLayout(self.filter_box);filters.setContentsMargins(0,0,0,0)
        self.genre=QComboBox();self.year=QComboBox();self.score=QComboBox();self.status=QComboBox()
        self.genre.addItem("All genres");self.year.addItem("All years")
        self.score.addItems(["Any score","Score 7+","Score 8+","Score 9+"])
        self.status.addItems(["Any status","Watching","Planning","Completed","Paused","Dropped"])
        for control in (self.genre,self.year,self.score,self.status):filters.addWidget(control)
        self.layout_root.addWidget(self.filter_box);self.filter_box.hide()
        self.filters_button.toggled.connect(self.filter_box.setVisible)
        self.empty=QLabel("Add an AniList account and refresh to load your library.");self.empty.setObjectName("subLabel");self.empty.setWordWrap(True)
        self.layout_root.addWidget(self.empty)
        self.notice=QLabel();self.notice.setObjectName("subLabel");self.notice.setWordWrap(True);self.notice.hide()
        self.layout_root.addWidget(self.notice)
        self.grid=PosterGrid();self.layout_root.addWidget(self.grid,1)
        self.grid.status_requested.connect(self.show_status_menu)
        self.grid.itemActivated.connect(lambda item:self.activated.emit(item.data(Qt.UserRole)))
        self.grid.itemClicked.connect(lambda item:self.activated.emit(item.data(Qt.UserRole)))
        self.search.textChanged.connect(self.refresh)
        for control in (self.sort,self.genre,self.year,self.score,self.status):control.currentIndexChanged.connect(self.refresh)
        self.buttons["All"].setChecked(True)

    def show_status_menu(self, entry, position):
        from ..core.media_identity import media_id
        window = self.window()
        controller = window.controller
        def session():
            privacy = getattr(controller, "privacy", None)
            return controller.active_anilist_account, controller._account_generation, getattr(privacy, "epoch", None)
        opened = session()
        light=window._applied_theme=="light"
        menu=StatusMenu(self.grid,light)
        current=entry.get("status") or next((s for s,section in SECTIONS.items() if section==entry.get("library_section")),"")
        def change(status):
            if session() == opened and media_id(entry) not in self.pending_edits:
                self.status_changed.emit(entry,status)
        for status,label in STATUSES:
            action=menu.addAction(status_icon(status,light),label)
            action.setData(status);action.setCheckable(True);action.setChecked(status==current)
            action.setEnabled(media_id(entry) not in self.pending_edits)
            action.triggered.connect(lambda checked=False,s=status:change(s))
        menu.addSeparator()
        remove=menu.addAction(status_icon("REMOVE",light),"Remove from library")
        remove.setData("REMOVE");remove.setEnabled(media_id(entry) not in self.pending_edits)
        remove.triggered.connect(lambda:change("REMOVE"))
        menu.addSeparator()
        queue = menu.addAction("Add to Smart Queue")
        queue.triggered.connect(lambda: window._open_organization(entry=entry)
                                if session() == opened else None)
        if hasattr(window, "mal_panel") and controller.mal.session():
            edit_mal = menu.addAction("Edit on MyAnimeList…")
            edit_mal.triggered.connect(lambda: window.mal_panel.open_list(entry) if session() == opened else None)
        menu.aboutToHide.connect(menu.deleteLater)
        self._status_menu=menu
        menu.popup(position)

    def configure(self, light):
        for button in self.buttons.values():
            button.update()
        self.grid.viewport().update()
        self.grid.reflow()

    def select_section(self, section):
        self.section=section
        for key,button in self.buttons.items():button.setChecked(key==section)
        self.status.setCurrentIndex(0)
        self.refresh()

    def set_sections(self, sections, message=""):
        entries=[dict(e,library_section=section) for section,rows in sections.items() for e in rows]
        resolver=MediaIdentity(entries);unique={}
        for entry in entries:
            key=resolver.key(entry)
            unique.setdefault(key,dict(entry,title=resolver.title(entry)))
        entries=list(unique.values())
        if entries==self.entries:
            self.grid.viewport().update()
            if not entries:
                self.empty.setText(message or "Your library is empty.")
            return
        self.entries=entries
        self._resolver = resolver
        self._search_text = [normalized_title(" ".join(str(word) for word in (
            e.get("title"), e.get("title_english"), *(e.get("aliases") or []), *(e.get("genres") or [])) if word))
                             for e in entries]
        labels={"All":"All","Watching":"Watching","Planning":"Plan to watch","Completed":"Completed"}
        for section,button in self.buttons.items():
            count=len(entries) if section=="All" else sum(e["library_section"]==section for e in entries)
            button.set_count(count)
        for control,values,placeholder in ((self.genre,sorted({g for e in entries for g in e.get("genres") or []}),"All genres"),
                                           (self.year,sorted({str(e["season_year"]) for e in entries if e.get("season_year")},reverse=True),"All years")):
            current=control.currentText();control.blockSignals(True);control.clear();control.addItems([placeholder,*values])
            control.setCurrentIndex(max(0,control.findText(current)));control.blockSignals(False)
        self.refresh()
        if not entries and message:
            self.empty.setText(message)

    def refresh(self, *_):
        if not self.isVisible():
            self._grid_dirty=True
            return
        self._grid_dirty=False
        query=normalized_title(self.search.text())
        minimum=(0,70,80,90)[self.score.currentIndex()]
        status, genre, year = (control.currentText() if control.currentIndex() > 0 else ""
                               for control in (self.status, self.genre, self.year))
        rows=[e for i,e in enumerate(self.entries) if (self.section=="All" or e["library_section"]==self.section)
              and (not status or e["library_section"]==status)
              and (not genre or genre in (e.get("genres") or []))
              and (not year or str(e.get("season_year"))==year)
              and (e.get("mean_score") or 0)>=minimum
              and (not query or query in self._search_text[i])]
        mode=self.sort.currentIndex()
        if mode==1:rows.sort(key=lambda e:normalized_title(e.get("title_english") or e.get("title")))
        else:
            field=("created_at","title","mean_score","season_year","episodes")[mode]
            rows.sort(key=lambda e:e.get(field) or 0,reverse=True)
        selected=self.grid.currentItem().data(Qt.UserRole) if self.grid.currentItem() else None
        selected_key=self._resolver.key(selected) if selected and self.entries else None
        scroll=self.grid.verticalScrollBar().value();self.grid.clear()
        for entry in rows:
            item=QListWidgetItem();item.setData(Qt.UserRole,entry)
            item.setToolTip(f"{entry.get('title_english') or entry.get('title')} · {entry['library_section']}")
            self.grid.addItem(item)
            if selected_key and self._resolver.key(entry)==selected_key:self.grid.setCurrentItem(item)
        self.grid.verticalScrollBar().setValue(scroll)
        self.empty.setVisible(not rows)
        self.empty.setText("No matching anime. Adjust your filters." if self.entries else "Add an AniList account and refresh to load your library.")

    def reset_filters(self):
        self.search.clear()
        for control in (self.genre,self.year,self.score,self.status):control.setCurrentIndex(0)
        self.sort.setCurrentIndex(0);self.select_section("All")

    def showEvent(self,event):
        super().showEvent(event)
        if getattr(self,"_grid_dirty",False):self.refresh()

    def resizeEvent(self,event):
        compact = self.width() < 620
        if compact != getattr(self, "_compact_tabs", None):
            self._compact_tabs = compact
            for i, button in enumerate(self.buttons.values()):
                self.tabs.layout().removeWidget(button)
                self.tabs.layout().addWidget(button, i//2 if compact else 0, i%2 if compact else i)
        needed=self.tabs.minimumSizeHint().width()+self.tools.minimumSizeHint().width()+12
        stacked = self.width() < max(1100, needed)
        if stacked != getattr(self, "_stacked_tools", None):
            self._stacked_tools = stacked
            self.bar.removeWidget(self.tabs);self.bar.removeWidget(self.tools)
            if stacked:
                self.bar.addWidget(self.tabs,0,0,1,2);self.bar.addWidget(self.tools,1,0,1,2)
            else:
                self.bar.addWidget(self.tabs,0,0);self.bar.addWidget(self.tools,0,1)
        super().resizeEvent(event)
