"""Atmospheric theme pairs and app-owned, persistent custom artwork."""
from functools import lru_cache
import hashlib
from pathlib import Path

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QImageReader, QPixmap
from .theme_portable import EFFECTS, PALETTES, style_options

SCENES = tuple(PALETTES)
ASSETS = Path(__file__).resolve().parents[2] / "assets" / "themes"


def theme_definition(config, *, overrides=True):
    name = config.artwork_theme
    custom = config.custom_themes.get(name, {})
    if name.startswith("custom:") and isinstance(custom, dict):
        definition = dict(custom)
        try:
            style_options(definition)
        except ValueError:
            definition.pop("colors", None)
            definition.pop("transparency", None)
            definition.pop("effects", None)
    else:
        base = name if name in PALETTES else "Midnight Violet"
        definition = {"name": base, "base": base}
    if not overrides:
        return definition
    radius = getattr(config, "interface_radius", -1)
    opacity = getattr(config, "panel_opacity", -1)
    if radius >= 0:
        definition["effects"] = {**definition.get("effects", {}), "radius": radius}
    if opacity >= 0:
        definition["effects"] = {**definition.get("effects", {}), "opacity": opacity}
        definition["transparency"] = {**definition.get("transparency", {}), "panels": 100-opacity}
    return definition


@lru_cache(maxsize=40)
def _pixmap(path):
    return QPixmap(path)


def effects(config):
    selected = theme_definition(config).get("effects", {}) if hasattr(config, "artwork_theme") else {}
    return {k: selected.get(k, default) for k, (default, _) in EFFECTS.items()}


@lru_cache(maxsize=2)
def wallpaper(path):
    if not path or not isinstance(path, str):
        return QPixmap()
    try:
        return QPixmap.fromImage(read_art(path))
    except (OSError, ValueError):
        return QPixmap()


def theme_art(name, sidebar=False, custom=None):
    role = "sidebar" if sidebar else "top_banner"
    custom = custom or {}
    path = custom.get(role, "")
    if isinstance(path, str) and path:
        art = _pixmap(path)
        if not art.isNull():
            return art
    base = custom.get("base", name)
    if base not in PALETTES:
        base = "Midnight Violet"
    return _pixmap(str(ASSETS / (base.lower().replace(" ", "_") + "_" + role + ".webp")))


def read_art(path):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid() or size.width()*size.height() > 40_000_000:
        raise ValueError("Choose an image up to 40 megapixels.")
    if max(size.width(), size.height()) > 4096:
        reader.setScaledSize(size.scaled(QSize(4096, 4096), Qt.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError("This image could not be opened. Choose a PNG, JPEG or WebP image.")
    return image


def import_art(path, directory):
    """Normalize and copy art so moving the original never breaks a saved theme."""
    image = read_art(path)
    digest = hashlib.sha256(bytes(image.constBits())).hexdigest()[:24]
    folder = Path(directory) / "themes"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (digest + ".png")
    if not target.exists() and not image.save(str(target), "PNG"):
        raise ValueError("The theme image could not be saved.")
    return str(target)


def surface_color(theme, accent, level=0):
    if theme == "light":
        base = QColor(246-level*10, 246-level*10, 248-level*10)
        amount = .035
    elif theme == "oled":
        if level == 0:
            return QColor("#000000")
        base = QColor(17+level*9, 18+level*9, 22+level*9)
        amount = .065
    else:
        # Canvas, card, raised control, outline. Limit the tint so even a
        # bright custom accent keeps the canvas close to black.
        base = QColor(("#050507", "#0e0e11", "#16161a", "#28282e")[level])
        amount = .025
    tint = QColor(accent)
    return QColor(*(round(a*(1-amount)+b*amount) for a, b in zip(base.getRgb()[:3], tint.getRgb()[:3])))


def page_title_style(theme, muted=None):
    ink = muted or ("#6b7280" if theme == "light" else "#969caf")
    return f"color:{ink};font-size:14px;font-weight:700;letter-spacing:1.2px;background:transparent;"


def atmospheric_qss(theme, accent, definition=None):
    """Quiet tinted panels, with the illustration carrying the theme's identity."""
    options = style_options(definition or {})
    colors = options.get("colors", {})
    base, panel, raised = (surface_color(theme, accent, i).name() for i in range(3))
    base, panel = colors.get("background", base), colors.get("surface", panel)
    transparency = options.get("transparency", {}).get("panels", 0)
    radius = min(14, options.get("effects", {}).get("radius", 19))
    if transparency:
        rgb = QColor(panel)
        panel = f"rgba({rgb.red()},{rgb.green()},{rgb.blue()},{round(255*(1-transparency/100))})"
    edge = colors.get("border", surface_color(theme, accent, 3).name())
    ink = colors.get("text", "#26232c" if theme == "light" else "#f3f1f7")
    muted = colors.get("muted", "#625c6b" if theme == "light" else "#bbb5c7")
    c = QColor(base)
    nav = f"rgba({c.red()},{c.green()},{c.blue()},150)"
    rules = f"""
    ROOT {{background:{base};}}
    ROOT QFrame#card, ROOT QFrame#controls, ROOT QFrame#preview, ROOT QFrame#continueStrip {{
        background:{panel};border:1px solid {edge};border-radius:{radius}px;}}
    ROOT QFrame#sidebar {{background:{base};border:1px solid {edge};}}
    ROOT QPushButton#navButton {{background:{nav};color:{ink};border:1px solid transparent;}}
    ROOT QPushButton#navButton:hover {{background:{raised};color:{ink};}}
    ROOT QPushButton#navButton:checked {{background:{panel};color:{ink};border:1px solid {accent};border-left:3px solid {accent};}}
    ROOT QPushButton#profileButton {{background:{panel};border:1px solid {edge};}}
    ROOT QLabel#pageTitle {{{page_title_style(theme, colors.get("muted"))}}}
    ROOT QLabel#pageDescription {{color:{ink};background:transparent;}}
    """
    if "text" in colors:
        rules += f"""
        ROOT QLabel, ROOT QCheckBox, ROOT QLabel#cinemaHeading, ROOT QLabel#cinemaSection,
        ROOT QLabel#cardHeading, ROOT QLabel#sectionLabel {{color:{ink};}}
        """
    if "muted" in colors:
        rules += f"""
        ROOT QLabel#pageDescription, ROOT QLabel#cinemaMuted,
        ROOT QLabel#subLabel, ROOT QLabel#muted {{color:{muted};}}
        """
    return "\n".join(rules.replace("ROOT", f"QWidget#{root}") for root in ("classicRoot", "modernRoot", "cinemaRoot")) + f"""
    QDialog#themeEditor {{background:{base};color:{ink};}}
    QDialog#themeEditor QLabel {{background:transparent;color:{ink};}}
    QDialog#themeEditor QLabel#subLabel {{color:{muted};}}
    QDialog#themeEditor QLabel#cardHeading {{font-size:22px;font-weight:700;}}
    """
