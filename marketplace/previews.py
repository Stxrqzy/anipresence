"""Offline catalogue artwork using the desktop's assets, palette, fonts and presence renderer."""
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer

from src.config import Config
from src.core.dashboard import SECTIONS
from src.core.presence import build_presence
from src.ui.modern import navigation_icon
from src.ui.theme_art import surface_color, theme_art
from src.ui.theme_portable import decode_images


def render(item, data, icon, preview, thumbnail):
    kind = item["kind"]
    theme = data if kind == "theme" else {}
    accent = theme.get("accent", "#957aff")
    base = theme.get("base", "Midnight Violet")
    images = decode_images(theme.get("images", {}))
    bg, panel, raised, line = [surface_color("dark", accent, level).name() for level in range(4)]
    palette = theme.get("colors", {})
    bg, panel, line = palette.get("background", bg), palette.get("surface", panel), palette.get("border", line)
    ink, muted = palette.get("text", "#f6f5fb"), palette.get("muted", "#b9b6c7")
    opacity = theme.get("transparency", {})
    panel = QColor(panel)
    panel.setAlphaF(1-opacity.get("panels", 0)/100)
    output = QImage(960, 540, QImage.Format_RGB32)
    output.fill(QColor(bg))
    p = QPainter(output)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

    def box(x, y, w, h, color=panel, border=line, radius=14):
        p.setPen(QPen(QColor(border), 1) if border else Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(x, y, w, h, radius, radius)

    def label(x, y, width, text, size=18, color=ink, bold=False):
        font = QFont("Figtree")
        font.setPixelSize(size)
        font.setBold(bold)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(QRect(x, y, width, size+12), Qt.AlignVCenter,
                   QFontMetrics(font).elidedText(text, Qt.ElideRight, width))

    def art(rect, role):
        pix = QPixmap.fromImage(images[role]) if role in images else theme_art(base, sidebar=role == "sidebar")
        pix = pix.scaled(rect.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        clip = QPainterPath()
        clip.addRoundedRect(rect.toRectF(), 16, 16)
        p.save()
        p.setClipPath(clip)
        p.setOpacity(1-opacity.get(role, 0)/100)
        p.drawPixmap(rect, pix, QRect((pix.width()-rect.width())//2, (pix.height()-rect.height())//2,
                                     rect.width(), rect.height()))
        p.fillRect(rect, QColor(5, 5, 10, 104))
        p.restore()

    thumb = QImage(192, 192, QImage.Format_ARGB32)
    thumb.fill(Qt.transparent)
    try:
        if icon:
            if item["official"]:
                svg = QSvgRenderer(icon)
                if not svg.isValid():
                    raise ValueError("Missing bundled icon")
                brush = QPainter(thumb)
                svg.render(brush)
                brush.end()
            else:
                thumb = QImage.fromData(icon, "PNG").scaled(192, 192, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            box(60, 46, 840, 448)
            p.drawImage(QRect(93, 84, 88, 88), thumb)
            label(205, 84, 650, item["name"], 31, bold=True)
            label(205, 132, 650, f"@{item['publisher']}   ·   {item['version']}", 19, muted)
            for i, (key, value) in enumerate((
                ("Supported sites", ", ".join(item["websites"])),
                ("Permissions", "   ·   ".join(item["permissions"])),
                ("Compatibility", item["compatibility"]),
            )):
                y = 205+i*88
                box(93, y, 772, 78, raised, None)
                label(112, y+7, 720, key, 15, muted)
                label(112, y+33, 720, value, 20, bold=True)
        elif kind == "preset":
            activity = build_presence(dict(title="One Piece", episode=3,
                current_time=495, duration=1440, session_start=505,
                arc_name="Romance Dawn", arc_episode=3, arc_total=3,
                url="https://example.org/", anilist_url="https://anilist.co/anime/21"), Config(), data, now=1000)
            box(116, 70, 728, 400, "#1a1b21", "#353642", 24)
            label(158, 103, 620, "WATCHING ANIME", 16, muted, True)
            art(QRect(158, 160, 129, 158), "sidebar")
            label(312, 166, 485, activity["details"], 25, bold=True)
            label(312, 212, 485, activity["state"], 19, muted)
            if activity["start"] is not None:
                label(312, 255, 470, "08:15 elapsed", 17, muted)
                if activity["end"] is not None:
                    box(312, 299, 440, 6, "#494a50", None, 3)
                    box(312, 299, 151, 6, "#f2f2f6", None, 3)
            for i, action in enumerate(activity["buttons"]):
                x = 158+i*328
                box(x, 360, 312, 60, "#37383f", None)
                label(x+24, 374, 264, action["label"], 18, bold=True)
        else:
            art(QRect(15, 15, 212, 510), "sidebar")
            art(QRect(245, 15, 700, 140), "top_banner")
            label(39, 40, 170, "AniPresence", 24, "#ffffff", True)
            for i, text in enumerate(("Overview", "Browse", "History", "Library", "Statistics", "Settings")):
                y = 113+57*i
                box(28, y, 185, 48, panel, accent if not i else line, 12)
                navigation_icon(i, ink).paint(p, 42, y+13, 22, 22)
                label(78, y+10, 130, text, 17, bold=True)
            label(270, 61, 590, "Overview", 34, "#ffffff", True)
            if kind == "layout":
                order = sorted((key for key in data["order"] if key not in data["hidden"]),
                               key=lambda key: key not in data["pinned"])
                for i, key in enumerate(order[:6]):
                    y = 181+i*54
                    box(245, y, 700, 46, panel, line, 10)
                    label(267, y+9, 34, str(i+1).zfill(2), 17, accent, True)
                    label(318, y+8, 589, SECTIONS[key], 18, bold=True)
            else:
                label(248, 177, 665, "Continue Watching", 23, bold=True)
                for i, name in enumerate(("Spring Bloom", "Ocean Depths", "Summer Sunset")):
                    x = 245+238*i
                    box(x, 230, 222, 269)
                    base = name
                    art(QRect(x, 230, 222, 163), "top_banner")
                    label(x+14, 404, 196, name, 19, bold=True)
                    box(x+14, 462, 194, 6, raised, None, 3)
                    box(x+14, 462, 126-i*29, 6, accent, None, 3)
    finally:
        p.end()
    if not icon:
        if kind == "theme":
            thumb = output.copy(713, 15, 140, 140)
        else:
            thumb.fill(QColor(raised))
            brush = QPainter(thumb)
            navigation_icon(3 if kind == "layout" else 1, accent).paint(brush, 36, 36, 120, 120)
            brush.end()
    if not thumb.save(str(thumbnail)) or not output.save(str(preview), "WEBP", 90):
        raise ValueError("Failed to render "+item["name"])
