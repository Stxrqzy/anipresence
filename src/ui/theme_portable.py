"""Portable JSON themes with embedded, validated raster images (no paths or QSS)."""
import base64
import hashlib
import json
import re
from pathlib import Path

PALETTES = {
    "Spring Bloom": "#34d399", "Summer Sunset": "#fb923c",
    "Autumn Ember": "#f87171", "Winter Frost": "#38bdf8",
    "Cherry Blossom": "#f472b6", "Midnight Violet": "#7c5cff",
    "Ocean Depths": "#22d3ee", "Forest Dew": "#a3e635",
}
MAX_FILE = 24_000_000
MAX_IMAGE = 8_000_000
COLOR_ROLES = ("background", "surface", "text", "muted", "border")
TRANSPARENCY_ROLES = ("top_banner", "sidebar", "panels")
ART_ROLES = ("top_banner", "sidebar", "wallpaper")
# Default values keep existing themes visually unchanged.
EFFECTS = {"opacity": (75, 100), "blur": (50, 100), "radius": (19, 19)}


def style_options(value):
    colors = value.get("colors", {})
    if (not isinstance(colors, dict) or colors.keys() - set(COLOR_ROLES)
            or any(not isinstance(c, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", c)
                   for c in colors.values())):
        raise ValueError("Use six-digit hex colors for supported theme roles")
    transparency = value.get("transparency", {})
    if (not isinstance(transparency, dict) or transparency.keys() - set(TRANSPARENCY_ROLES)
            or any(type(n) is not int or not 0 <= n <= 100 for n in transparency.values())):
        raise ValueError("Use whole percentages from 0 to 100 for theme transparency")
    effects = value.get("effects", {})
    if (not isinstance(effects, dict) or effects.keys() - EFFECTS.keys()
            or any(type(n) is not int or not 0 <= n <= EFFECTS[k][1] for k, n in effects.items())):
        raise ValueError("Invalid glass opacity, blur or corner radius")
    return {key: dict(value[key]) for key in ("colors", "transparency", "effects") if key in value}


def decode_image(raw, *, wallpaper=False):
    from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
    from PySide6.QtGui import QImageReader

    if not raw or len(raw) > MAX_IMAGE:
        raise ValueError("Each theme image must be at most 8 MB")
    buffer = QBuffer(); buffer.setData(raw); buffer.open(QIODevice.ReadOnly)
    reader = QImageReader(buffer); reader.setAutoTransform(True)
    fmt = bytes(reader.format()).lower()
    if fmt not in {b"png", b"jpeg", b"webp"} and not (wallpaper and fmt == b"gif"):
        raise ValueError("Only PNG, JPEG and WebP artwork is supported")
    size = reader.size()
    if not size.isValid() or size.width()*size.height() > 40_000_000:
        raise ValueError("Theme artwork must be at most 40 megapixels")
    if max(size.width(), size.height()) > 2048:
        reader.setScaledSize(size.scaled(QSize(2048, 2048), Qt.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError("Invalid theme artwork")
    return image


def validate_theme(value):
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise ValueError("Unsupported portable theme schema")
    name, base, accent = value.get("name"), value.get("base"), value.get("accent")
    if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 60
            or not isinstance(base, str) or base not in PALETTES):
        raise ValueError("Invalid theme name or fallback palette")
    if not isinstance(accent, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        raise ValueError("Theme accent must be a six-digit hex color")
    return {"name": name.strip(), "base": base, "accent": accent.lower(), **style_options(value)}


def portable_theme(definition):
    from PySide6.QtCore import QBuffer, QIODevice

    manifest = dict(validate_theme(dict(definition, schema=1)), schema=1, images={})
    for role in ART_ROLES:
        path = definition.get(role)
        if not path:
            continue
        with open(path, "rb") as stream:
            raw = stream.read(MAX_IMAGE+1)
        image = decode_image(raw, wallpaper=role == "wallpaper")
        buffer = QBuffer(); buffer.open(QIODevice.WriteOnly)
        if not image.save(buffer, "PNG"):
            raise ValueError("Theme artwork could not be encoded")
        data = bytes(buffer.data())
        if len(data) > MAX_IMAGE:
            raise ValueError("Normalized theme image is too large")
        manifest["images"][role] = base64.b64encode(data).decode("ascii")
    return manifest


def export_theme(definition, target):
    encoded = json.dumps(portable_theme(definition), ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(encoded) > MAX_FILE:
        raise ValueError("Portable theme is too large")
    Path(target).write_bytes(encoded)


def import_theme(source, directory):
    with open(source, "rb") as stream:
        raw = stream.read(MAX_FILE+1)
    if len(raw) > MAX_FILE:
        raise ValueError("Portable theme must be at most 24 MB")
    return save_theme(json.loads(raw), directory)


def decode_images(images):
    if not isinstance(images, dict) or set(images)-set(ART_ROLES):
        raise ValueError("Unsupported theme image fields")
    decoded = {}
    for role, encoded in images.items():
        if not isinstance(encoded, str) or len(encoded) > MAX_IMAGE*4//3+4:
            raise ValueError("Invalid embedded artwork")
        decoded[role] = decode_image(base64.b64decode(encoded, validate=True))
    return decoded


def save_theme(value, directory):
    definition = validate_theme(value)
    decoded = decode_images(value.get("images", {}))
    folder = Path(directory) / "themes"
    folder.mkdir(parents=True, exist_ok=True)
    for role, image in decoded.items():
        digest = hashlib.sha256(bytes(image.constBits())).hexdigest()[:24]
        target = folder / (digest+".png")
        if not target.exists() and not image.save(str(target), "PNG"):
            raise ValueError("Could not save imported artwork")
        definition[role] = str(target)
    return definition
