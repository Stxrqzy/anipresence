"""Versioned, declarative .apcontent packages. Registry trust is checked separately."""
import copy
import re
from urllib.parse import urlsplit

from anipresence_sdk.validation import canonical, domain, read_json, version

from ..ui.theme_portable import PALETTES, decode_images, validate_theme
from . import dashboard, presence

KINDS = ("theme", "preset", "layout")
MAX_FILE = 4_000_000
_SLUG = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
_FIELDS = {"schema", "kind", "id", "version", "name", "description", "publisher", "data"}
_FLAGS = ("enabled", "spoiler_free", "watch_button", "anilist_button")


def design_defaults():
    return dict(enabled=True, spoiler_free=False, timing="progress", watch_button=True,
                anilist_button=True, profiles=copy.deepcopy(presence.PROFILES), artwork={})


def builtins() -> list[dict]:
    """Return fresh data, without reading files, constructing widgets or loading Qt."""
    result = []

    def add(kind, identity, name, description, data):
        result.append(dict(schema=1, kind=kind, id=identity, version="1.0.0", name=name,
                           description=description, publisher="stxrqzy", data=data))

    for name, accent in PALETTES.items():
        add("theme", name.lower().replace(" ", "-"), name,
            f"{name} banner and sidebar with a matching {accent} accent.",
            dict(base=name, accent=accent, images={}))

    add("preset", "classic", "Classic", "Episode, title and next airing with playback progress.",
        design_defaults())
    add("preset", "spoiler-free", "Spoiler-free", "Hide episode details, covers and progress.",
        dict(design_defaults(), spoiler_free=True, timing="hidden", watch_button=False))
    quiet = dict(design_defaults(), timing="hidden", watch_button=False, anilist_button=False)
    for mode in ("watching", "paused", "rewatching"):
        quiet["profiles"][mode]["state"] = "{status}"
    add("preset", "quiet-mode", "Quiet Mode", "Just the title and playback state, without buttons or timers.", quiet)
    arcs = dict(design_defaults(), timing="elapsed")
    arcs["profiles"]["watching"]["state"] = "{episode} · {arc_name} · Arc {arc_episode}/{arc_total}"
    add("preset", "arc-tracker", "Arc Tracker", "Show story arc progress when available and elapsed time.", arcs)

    for identity, sections in dashboard.PRESETS.items():
        add("layout", identity, identity.replace("-", " ").title(),
            "Show " + ", ".join(dashboard.SECTIONS[key] for key in sections) + ".",
            dashboard.preset(identity))
    return result


def _fields(value, required):
    if not isinstance(value, dict) or value.keys() != required:
        raise ValueError("Missing or unsupported package fields")


def _text(value, length, *, optional=False):
    if (not isinstance(value, str) or len(value) > length or not value.isprintable()
            or (not optional and (not value or value.strip() != value))):
        raise ValueError(f"Expected plain text up to {length} characters")


def _preset(data):
    _fields(data, {*_FLAGS, "timing", "profiles", "artwork"})
    if (any(type(data[key]) is not bool for key in _FLAGS)
            or data["timing"] not in ("progress", "elapsed", "hidden")):
        raise ValueError("Invalid presence options")
    _fields(data["profiles"], presence.PROFILES.keys())
    for profile in data["profiles"].values():
        _fields(profile, {"details", "state"})
        for template in profile.values():
            _text(template, 256, optional=True)
            presence.validate_template(template)
    artwork = data["artwork"]
    if not isinstance(artwork, dict) or len(artwork) > 100:
        raise ValueError("Expected up to 100 artwork overrides")
    for key, url in artwork.items():
        if (not isinstance(key, str) or not re.fullmatch("[1-9][0-9]{0,9}", key)
                or int(key) > 2_000_000_000):
            raise ValueError("Invalid AniList artwork ID")
        _text(url, 2048)
        if (not presence.artwork_url(url) or not url.isascii()
                or any(c in url for c in " @\\?#")):
            raise ValueError("Use public HTTPS artwork URLs without credentials, queries or fragments")
        parts = urlsplit(url)
        domain(parts.hostname)
        if parts.port not in (None, 443):
            raise ValueError("Artwork requires standard HTTPS")


def _validate(package):
    _fields(package, _FIELDS)
    if type(package["schema"]) is not int or package["schema"] != 1 or package["kind"] not in KINDS:
        raise ValueError("Unsupported creative package kind or schema")
    for field, maximum in (("id", 57), ("publisher", 64)):
        value = package[field]
        if not isinstance(value, str) or not 3 <= len(value) <= maximum or not _SLUG.fullmatch(value):
            raise ValueError(f"Invalid package {field}: use a lowercase ASCII slug")
    version(package["version"])
    if not package["version"].isascii():
        raise ValueError("Use an ASCII major.minor.patch version")
    _text(package["name"], 60)
    _text(package["description"], 500)
    if any(c in package[key] for key in ("name", "description") for c in "<>"):
        raise ValueError("Package metadata must be plain text")
    data = package["data"]
    if package["kind"] == "theme":
        if not isinstance(data, dict) or data.keys() - {"colors", "transparency"} != {"base", "accent", "images"}:
            raise ValueError("Missing or unsupported theme fields")
        validate_theme(dict(data, schema=1, name=package["name"]))
        decode_images(data["images"])
    elif package["kind"] == "preset":
        _preset(data)
    else:
        _fields(data, {"order", "hidden", "pinned", "sizes", "densities"})
        # Legacy layout migration tolerates retired keys, duplicates and missing
        # sections. Portable files must instead be complete and unambiguous.
        try:
            if dashboard.validate_layout(data) != data:
                raise ValueError("Expected each dashboard section exactly once")
        except TypeError as exc:
            raise ValueError("Invalid dashboard sections") from exc


def decode(raw: bytes) -> dict:
    if not isinstance(raw, bytes) or len(raw) > MAX_FILE:
        raise ValueError("Creative packages must be UTF-8 JSON up to 4 MB")
    package = read_json(raw.decode("utf-8"), limit=MAX_FILE)
    _validate(package)
    return package


def encode(package: dict) -> bytes:
    _validate(package)
    raw = canonical(package)
    if len(raw) > MAX_FILE:
        raise ValueError("Creative packages must be at most 4 MB. Try smaller artwork.")
    return raw
