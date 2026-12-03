"""Reviewed declarative integrations. No downloaded code, regex, selectors or I/O.

The registry is shipped with the application. Its exact canonical SHA-256 pins
are the trust root; a package cannot authorize itself by saying it is reviewed.
SQLite replaces each account's installed version and rollback pointer atomically.
"""
import copy
import hashlib
import ipaddress
import json
import re
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from .private_store import PrivateStore
from .. import __version__

FIELDS = {"schema", "id", "name", "version", "description", "author", "license",
          "homepage", "min_app", "max_app", "min_extension", "kind", "hosts", "rules"}
ID = re.compile(r"[a-z][a-z0-9-]{2,63}\Z")
VERSION = re.compile(r"(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})\Z")


def version(value):
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        raise ValueError("Expected semantic version major.minor.patch")
    return tuple(map(int, value.split(".")))


def digest(package):
    return hashlib.sha256(json.dumps(package, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def validate(package):
    if not isinstance(package, dict) or set(package) != FIELDS or package["schema"] != 1:
        raise ValueError("Unknown package schema or fields")
    if not isinstance(package["id"], str) or not ID.fullmatch(package["id"]):
        raise ValueError("Invalid integration ID")
    if len(json.dumps(package)) > 16000:
        raise ValueError("Integration exceeds 16 KB")
    for key in ("version", "min_app", "max_app", "min_extension"):
        version(package[key])
    if version(package["min_app"]) > version(package["max_app"]):
        raise ValueError("Invalid compatibility interval")
    for key in ("name", "description", "author", "license", "homepage"):
        if not isinstance(package[key], str) or not 1 <= len(package[key]) <= 1000:
            raise ValueError(f"Invalid {key}")
    homepage = urlsplit(package["homepage"])
    if homepage.scheme != "https" or not homepage.hostname or homepage.username or homepage.password:
        raise ValueError("Homepage must be HTTPS")
    hosts = package["hosts"]
    if not isinstance(hosts, list) or not 1 <= len(hosts) <= 8:
        raise ValueError("Expected 1–8 exact hosts")
    for host in hosts:
        if (not isinstance(host, str) or len(host) > 253 or host != host.lower()
                or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host)
                or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid"))):
            raise ValueError("Only explicit public DNS hosts are supported")
        try: ipaddress.ip_address(host)
        except ValueError: pass
        else: raise ValueError("IP hosts are forbidden")
    rules = package["rules"]
    if not isinstance(rules, dict):
        raise ValueError("Invalid rules")
    if package["kind"] == "anime-title":
        if set(rules) != {"path_prefix", "title_separator", "require_episode"}:
            raise ValueError("Unknown anime rules")
        if (not isinstance(rules["path_prefix"], str) or not rules["path_prefix"].startswith("/")
                or len(rules["path_prefix"]) > 100 or not rules["path_prefix"].endswith("/")
                or not isinstance(rules["title_separator"], str) or not 1 <= len(rules["title_separator"]) <= 30
                or type(rules["require_episode"]) is not bool):
            raise ValueError("Invalid anime rule values")
    elif package["kind"] == "reading-query":
        if set(rules) != {"identity_query", "chapter_query", "path_suffix"}:
            raise ValueError("Unknown reading rules")
        if any(not isinstance(rules[k], str) or not re.fullmatch(r"[a-z_]{1,40}", rules[k])
               for k in ("identity_query", "chapter_query")):
            raise ValueError("Invalid query field")
        if rules["identity_query"] == rules["chapter_query"]:
            raise ValueError("Title and chapter keys must differ")
        if not isinstance(rules["path_suffix"], str) or not re.fullmatch(r"/[a-z/-]{1,80}", rules["path_suffix"]):
            raise ValueError("Invalid reading path")
    else:
        raise ValueError("Unsupported capability")
    return copy.deepcopy(package)


@lru_cache(maxsize=1)
def registry():
    base = Path(__file__).resolve().parents[2] / "assets" / "integrations"
    catalogue = json.loads((base / "registry.json").read_text(encoding="utf-8"))
    result = {}
    for record in catalogue["packages"]:
        filename = record["file"]
        if not re.fullmatch(r"[a-z0-9.-]+\.json", filename):
            raise ValueError("Invalid reviewed package path")
        package = validate(json.loads((base / filename).read_text(encoding="utf-8")))
        if digest(package) != record["sha256"]:
            raise ValueError("Reviewed registry integrity failure")
        result[(package["id"], package["version"])] = dict(package=package, digest=record["sha256"],
            reviewed=record["reviewed"], revoked=bool(record.get("revoked")), reason=record.get("reason", ""))
    return result


class IntegrationManager:
    def __init__(self, path, account, app_version=__version__, extension_version="1.9.0", catalogue=None):
        self.store = PrivateStore(path, account)
        self.app_version, self.extension_version = app_version, extension_version
        self.catalogue = registry() if catalogue is None else catalogue

    def trusted(self, package):
        package = validate(package)
        record = self.catalogue.get((package["id"], package["version"]))
        if not record or digest(package) != record["digest"]:
            raise ValueError("Package has not been reviewed in this application's registry")
        if record["revoked"]:
            raise ValueError("Integration revoked: "+record["reason"])
        if not version(package["min_app"]) <= version(self.app_version) <= version(package["max_app"]):
            raise ValueError("This integration is incompatible with the application version")
        if version(self.extension_version) < version(package["min_extension"]):
            raise ValueError("Update the browser extension before enabling this integration")
        return package

    def installed(self):
        return {r["identity"]: r for r in self.store.list("integrations", limit=500)}

    def available(self):
        newest = {}
        for (identity, ver), record in self.catalogue.items():
            if identity not in newest or version(ver) > version(newest[identity]["package"]["version"]):
                newest[identity] = copy.deepcopy(record)
        installed = self.installed()
        for identity, record in newest.items():
            row = installed.get(identity)
            record["installed"] = row["body"] if row else None
            record["is_installed"] = row is not None
            record["installed_version"] = "No" if row is None else "Invalid"
            record["update_available"] = False
            try: self.trusted(record["package"]); record["health"] = "Reviewed · ready"
            except ValueError as exc: record["health"] = str(exc)
            if row:
                try:
                    body = row["body"]
                    package = validate(body["package"])
                    if package["id"] != identity or type(body.get("enabled")) is not bool:
                        raise ValueError("Invalid installed integration state")
                    record["installed_version"] = package["version"]
                    record["update_available"] = version(package["version"]) < version(record["package"]["version"])
                    self.trusted(package)
                    record["health"] = "Enabled · awaiting a matching page" if row["body"]["enabled"] else "Disabled"
                except (ValueError, KeyError, TypeError) as exc: record["health"] = "Blocked · "+str(exc)
        return list(newest.values())

    def install(self, identity, target=None):
        choices = [ver for key, ver in self.catalogue if key == identity]
        if not choices: raise ValueError("Unknown integration")
        target = target or max(choices, key=version)
        record = self.catalogue.get((identity, target))
        if not record: raise ValueError("Unknown integration version")
        package = self.trusted(record["package"])
        old = self.store.get("integrations", identity)
        body = old["body"] if old else {}
        if not isinstance(body, dict):
            body = {}
        previous = body.get("package")
        self.store.put("integrations", identity,
            {"package": package, "previous": previous if previous != package else body.get("previous"),
             "enabled": body.get("enabled") if type(body.get("enabled")) is bool else True,
             "settings": body.get("settings", {}) if isinstance(body.get("settings", {}), dict) else {},
             "installed_at": time.time()},
            expected=old["revision"] if old else 0)

    def action(self, identity, action):
        old = self.store.get("integrations", identity)
        if not old: raise ValueError("Integration is not installed")
        body = old["body"]
        if action == "uninstall":
            with self.store.connect() as db:
                result = db.execute("DELETE FROM documents WHERE owner=? AND collection='integrations' AND identity=? AND revision=?",
                                    (self.store.owner, identity, old["revision"]))
                if not result.rowcount: raise ValueError("Integration changed; refresh and retry")
            return
        if action == "rollback":
            package = self.trusted(body.get("previous"))
            body["previous"], body["package"] = body["package"], package
        elif action == "enable":
            self.trusted(body["package"]); body["enabled"] = True
        elif action == "disable": body["enabled"] = False
        elif action == "reset":
            body["settings"] = {}; body["enabled"] = False
        elif action == "reinstall":
            body["package"] = self.trusted(self.catalogue[(identity, body["package"]["version"])]["package"])
        else: raise ValueError("Unknown integration action")
        self.store.put("integrations", identity, body, expected=old["revision"])

    def active(self):
        active = []
        for row in self.installed().values():
            body = row["body"]
            if not isinstance(body, dict): continue
            if body.get("enabled") is not True: continue
            try:
                package = self.trusted(body["package"])
                if package["id"] == row["identity"]:
                    active.append(package)
            except (ValueError, KeyError, TypeError): continue
        return active


class IntegrationRuntime:
    """One immutable snapshot per account, refreshed by the detection worker."""
    def __init__(self, path):
        self.path = path; self.account = None; self.packages = (); self.checked = 0
        self.health = {}

    def refresh(self, account):
        if account == self.account and time.monotonic()-self.checked < 2: return
        if account != self.account: self.health = {}
        self.packages = tuple(IntegrationManager(self.path, account).active())
        self.account = account; self.checked = time.monotonic()

    def matched(self, package):
        from .privacy import blocked
        if self.account is None or blocked(self.path, self.account, "history"):
            return
        self.health[package["id"]] = time.time()

    @staticmethod
    def url(package, url):
        if not isinstance(url, str) or len(url) > 4096: return None
        try:
            parts = urlsplit(url)
            if (parts.scheme != "https" or parts.hostname not in package["hosts"]
                    or parts.username or parts.password or parts.port not in (None, 443)): return None
            return parts
        except ValueError: return None

    def anime(self, context):
        from ..browser.detectors import Detection, _extract_title_episode_from_page_title
        for package in self.packages:
            if package["kind"] != "anime-title": continue
            url = self.url(package, context.url); rules = package["rules"]
            if not url or not url.path.startswith(rules["path_prefix"]): continue
            title, episode = _extract_title_episode_from_page_title(context.document_title[:1000].split(rules["title_separator"])[0])
            if not title or rules["require_episode"] and not episode: continue
            self.matched(package)
            return Detection(package["name"], context.url, raw_title=context.document_title[:1000],
                             cleaned_title=title, episode=episode, source="integration:"+package["id"])

    def reading(self, url, entry):
        from .media import ReadingPosition
        for package in self.packages:
            if package["kind"] != "reading-query": continue
            current, saved = self.url(package, url), self.url(package, entry.get("url", ""))
            rules = package["rules"]
            if not current or not saved or current.hostname != saved.hostname: continue
            if not current.path.endswith(rules["path_suffix"]) or not saved.path.endswith(rules["path_suffix"]): continue
            a, b = parse_qs(current.query, max_num_fields=40), parse_qs(saved.query, max_num_fields=40)
            identity, chapter = a.get(rules["identity_query"]), a.get(rules["chapter_query"])
            if (not identity or len(identity) != 1 or identity != b.get(rules["identity_query"])
                    or not chapter or len(chapter) != 1): continue
            if not re.fullmatch(r"\d{1,6}(?:\.\d{1,4})?", chapter[0]): continue
            self.matched(package)
            return ReadingPosition(chapter[0])
