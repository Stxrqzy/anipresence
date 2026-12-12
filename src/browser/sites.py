"""Explicit site families shared with the bundled extension registry."""
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def extension_directory():
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "extension"
    return Path(__file__).resolve().parents[2] / "browser-extension"


REGISTRY = json.loads((extension_directory() / "sites.json").read_text(encoding="utf-8"))
BRIDGE_VERSION = json.loads((extension_directory() / "manifest.json").read_text(encoding="utf-8"))["version"]
ANIPM_HOSTS = tuple(REGISTRY["anipm"]["hosts"])
ANIPM_ALLOWED = frozenset((*ANIPM_HOSTS, *REGISTRY["anipm"]["legacyHosts"]))
ANIPM_LABEL = REGISTRY["anipm"]["label"]


def anipm_host(url):
    try:
        parsed = urlsplit(url)
        if (parsed.scheme not in ("https", "http") or parsed.username or parsed.password
                or parsed.hostname not in ANIPM_ALLOWED or parsed.port not in (None, 80, 443)):
            return ""
        return parsed.hostname
    except (ValueError, TypeError):
        return ""


def correction_key(url):
    """Family aliases share corrections without rewriting the stored watch URL."""
    try:
        parts = urlsplit(url)
    except (ValueError, TypeError):
        return ""
    host = ANIPM_LABEL if anipm_host(url) else parts.netloc
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def correction_aliases(url):
    try:
        parts = urlsplit(url)
    except (ValueError, TypeError):
        return []
    if not anipm_host(url):
        return [correction_key(url)]
    return list(dict.fromkeys(
        urlunsplit((scheme, host, parts.path, "", ""))
        for scheme in (parts.scheme, "https", "http")
        for host in (ANIPM_LABEL, *sorted(ANIPM_ALLOWED - {ANIPM_LABEL}))))
