"""Unified account-owned extension lifecycle and detection snapshots.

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
import uuid
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from .private_store import PrivateStore
from .. import __version__
from ..browser.sites import BRIDGE_VERSION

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
    if len(json.dumps(package)) > (400000 if package.get("kind") == "anime-sdk" else 16000):
        raise ValueError("Extension metadata exceeds its resource limit")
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
    if package["kind"] == "trusted-adapter":
        from ..browser.official import packages
        if package != packages().get(package["id"]):
            raise ValueError("Only exact compiled-in adapter descriptors are trusted")
        return copy.deepcopy(package)
    if package["kind"] == "anime-sdk":
        from anipresence_sdk.validation import validate as validate_sdk
        rules = package["rules"]
        if not isinstance(rules, dict) or set(rules) != {"manifest", "extract"}:
            raise ValueError("Invalid SDK extension envelope")
        manifest, extract = validate_sdk(rules["manifest"], rules["extract"])
        if package != sdk_package(manifest, extract):
            raise ValueError("SDK extension metadata disagrees with its manifest")
        return copy.deepcopy(package)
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
    else:
        raise ValueError("Unsupported capability")
    return copy.deepcopy(package)


def sdk_package(manifest, rules):
    """Project the public SDK into the existing account-owned lifecycle record."""
    compatibility = manifest["compatibility"]
    return {"schema": 1, "id": manifest["id"], "name": manifest["name"], "version": manifest["version"],
            "description": manifest["description"][:1000], "author": manifest["author"],
            "license": manifest["license"], "homepage": manifest["homepage"],
            "min_app": compatibility["app_min"], "max_app": compatibility["app_max"],
            "min_extension": compatibility["bridge_min"], "kind": "anime-sdk",
            "hosts": copy.deepcopy(manifest["permissions"]["domains"]),
            "rules": {"manifest": copy.deepcopy(manifest), "extract": copy.deepcopy(rules)}}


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
            reviewed=record["reviewed"], revoked=bool(record.get("revoked")), reason=record.get("reason", ""),
            official=package["kind"] == "anime-title")
    from ..browser.official import packages
    for package in packages().values():
        result[(package["id"], package["version"])] = dict(package=copy.deepcopy(package), digest=digest(package),
            reviewed="Bundled native adapter · fixture tested · live playback not certified",
            revoked=False, reason="", official=True, desktop_update=True)
    return result


class IntegrationManager:
    def __init__(self, path, account, app_version=__version__, extension_version=BRIDGE_VERSION, catalogue=None,
                 bootstrap=True, registry_store=None):
        self.store = PrivateStore(path, account)
        self.app_version, self.extension_version = app_version, extension_version
        self.catalogue = dict(registry() if catalogue is None else catalogue)
        if registry_store is None:
            from .extension_registry import RegistryStore, sources
            self.remote = RegistryStore(self.store) if sources() else None
        else:
            if registry_store.store.path != self.store.path or registry_store.store.owner != self.store.owner:
                raise ValueError("Registry state must belong to this account and database")
            self.remote = registry_store
        signed = self.remote.catalogue() if self.remote else {}
        signed_ids = {key[0] for key in signed}
        for row in self.store.list("extension_development", limit=500):
            body = row["body"]
            if not isinstance(body, dict):
                continue
            try:
                package = validate(body["package"])
                if package["kind"] != "anime-sdk" or row["identity"] != package["id"]:
                    continue
                if any(identity == package["id"] for identity, _ in self.catalogue):
                    continue
                # A signed artifact downloaded by a different profile must not
                # hide this profile's project or its removal action.
                if package["id"] in signed_ids:
                    installed = self.store.get("integrations", package["id"])
                    if installed and (not isinstance(installed["body"], dict)
                                      or installed["body"].get("origin") != "development"):
                        continue
                self.catalogue[(package["id"], package["version"])] = {
                    "package": package, "digest": body["digest"], "reviewed": "Local development · synthetic fixtures",
                    "revoked": False, "reason": "", "development": True, "official": False,
                    "folder": body.get("folder"), "package_sha256": body.get("package_sha256"),
                    "fixtures": body.get("fixtures"), "validated_at": body.get("validated_at"),
                    "development_revision": row["revision"]}
            except (ValueError, KeyError, TypeError):
                continue
        for key, record in signed.items():
            if not any(identity == key[0] for identity, _ in self.catalogue):
                self.catalogue[key] = record
            elif any(identity == key[0] and row.get("source") == record["source"]
                     for (identity, _), row in self.catalogue.items()):
                self.catalogue[key] = record
        from .migrations.custom_sites import add_local_packages
        add_local_packages(self.store, self.catalogue)
        if bootstrap:
            self.preinstall()

    def preinstall(self):
        """Once per account; preserve disabled versions/settings and uninstall intent."""
        marker = "official_extensions_v1"
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            from .migrations.native_v400 import migrate
            migrate(db, self.store)
            if db.execute("SELECT 1 FROM documents WHERE owner=? AND collection='workspace' AND identity=?",
                          (self.store.owner, marker)).fetchone():
                return
            defaults = [record["package"] for record in self.catalogue.values()
                        if record["package"]["kind"] == "trusted-adapter"]
            for key in sorted((key for key in self.catalogue if key[0] == "retrocrush-episodes"),
                              key=lambda key: version(key[1]), reverse=True):
                try:
                    defaults.append(self.trusted(self.catalogue[key]["package"]))
                    break
                except ValueError:
                    continue
            for package in defaults:
                try:
                    package = self.trusted(package)
                except ValueError:
                    continue  # Revocation/compatibility must not prevent startup.
                body = {"package": package, "previous": None, "enabled": True, "settings": {},
                        "installed_at": time.time(), "preinstalled": True}
                if package["id"] == "retrocrush-episodes" and package["version"] == "1.2.0":
                    # 1.1 has the identical two-host scope. A 1.0 installation
                    # only included www; leave that expansion for explicit review.
                    legacy = self.catalogue.get((package["id"], "1.1.0"))
                    existing = db.execute("""SELECT body FROM documents WHERE owner=?
                        AND collection='integrations' AND identity=?""", (self.store.owner, package["id"])).fetchone()
                    if existing and legacy and not legacy["revoked"]:
                        saved = json.loads(existing["body"])
                        if (isinstance(saved, dict) and saved.get("enabled") is True
                                and saved.get("package") == legacy["package"]
                                and legacy["package"]["hosts"] == package["hosts"]):
                            saved.update(previous=saved["package"], package=package, installed_at=time.time())
                            db.execute("""UPDATE documents SET body=?,updated=?,revision=revision+1
                                WHERE owner=? AND collection='integrations' AND identity=?""",
                                (self.store._encode(saved), time.time(), self.store.owner, package["id"]))
                db.execute("INSERT OR IGNORE INTO documents VALUES(?,'integrations',?,1,?,?)",
                           (self.store.owner, package["id"], time.time(), self.store._encode(body)))
            # A missing custom adapter implies uninstall only on older bootstraps.
            db.execute("INSERT INTO documents VALUES(?,'workspace',?,1,?,?)",
                       (self.store.owner, marker, time.time(), '{"schema":2}'))

    def trusted(self, package):
        package = validate(package)
        record = self.catalogue.get((package["id"], package["version"]))
        if not record or digest(package) != record["digest"]:
            raise ValueError("Package has not been reviewed in this application's registry")
        if record["revoked"]:
            raise ValueError("Integration revoked: "+record["reason"])
        if record.get("development") and not self.preferences()["developer"]:
            raise ValueError("Development extensions are disabled for this account")
        if record.get("source"):
            self.remote.authorize(package, record["source"])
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
            try:
                self.trusted(record["package"])
            except ValueError:
                # Keep an unavailable listing only if no compatible choice exists.
                if identity not in newest:
                    newest[identity] = copy.deepcopy(record)
                continue
            previous = newest.get(identity)
            compatible_previous = False
            if previous:
                try:
                    self.trusted(previous["package"]); compatible_previous = True
                except ValueError:
                    pass
            if not compatible_previous or version(ver) > version(newest[identity]["package"]["version"]):
                newest[identity] = copy.deepcopy(record)
        installed = self.installed()
        for identity, row in installed.items():
            if identity not in newest:
                try:
                    package = validate(row["body"]["package"])
                    newest[identity] = {"package": package, "digest": digest(package), "revoked": False,
                                        "reviewed": "Installed record · trust source unavailable", "unavailable": True}
                except (ValueError, TypeError, KeyError):
                    continue
        for identity, record in newest.items():
            row = installed.get(identity)
            record["installed"] = row["body"] if row else None
            record["revision"] = row["revision"] if row else 0
            record["is_installed"] = row is not None
            record["installed_version"] = "No" if row is None else "Invalid"
            record["update_available"] = False
            try: self.trusted(record["package"]); record["health"] = "Reviewed · ready"
            except ValueError as exc:
                record["health"] = str(exc)
                record["unavailable"] = True
            if row:
                try:
                    body = row["body"]
                    package = validate(body["package"])
                    if package["id"] != identity or type(body.get("enabled")) is not bool:
                        raise ValueError("Invalid installed integration state")
                    record["installed_version"] = package["version"]
                    record["update_available"] = (not record.get("unavailable")
                                                  and version(package["version"]) < version(record["package"]["version"]))
                    self.trusted(package)
                    if record.get("source"):
                        self.remote.authorize(package, record["source"], require_receipt=True)
                    record["health"] = "Enabled · awaiting a matching page" if row["body"]["enabled"] else "Disabled"
                except (ValueError, KeyError, TypeError) as exc: record["health"] = "Blocked · "+str(exc)
        return list(newest.values())

    def install(self, identity, target=None, *, approved_digest=None, cancel=None, defer=False, expected_revision=None):
        automatic_target = target is None
        choices = [ver for key, ver in self.catalogue if key == identity]
        if not choices: raise ValueError("Unknown integration")
        if target is None:
            for candidate in sorted(choices, key=version, reverse=True):
                try:
                    self.trusted(self.catalogue[(identity, candidate)]["package"])
                except ValueError:
                    continue
                target = candidate
                break
            if target is None:
                raise ValueError("No compatible, non-revoked extension version is available")
        record = self.catalogue.get((identity, target))
        if not record: raise ValueError("Unknown integration version")
        package = self.trusted(record["package"])
        if record.get("source"):
            result = self.remote.activate(package, record["source"], approved_digest=approved_digest,
                                          cancel=cancel, defer=defer, expected_revision=expected_revision)
            self._notify(identity+":"+target+(":deferred" if result["deferred"] else ":installed"),
                         "Extension update queued" if result["deferred"] else "Extension installed",
                         package["name"]+" "+target+(" · activates when playback ends" if result["deferred"] else ""))
            return result
        old = self.store.get("integrations", identity)
        if expected_revision is not None and (old["revision"] if old else 0) != expected_revision:
            raise ValueError("Extension changed since review. Open it again.")
        body = old["body"] if old else {}
        if not isinstance(body, dict):
            body = {}
        previous = body.get("package")
        if automatic_target and isinstance(previous, dict):
            prior_record = self.catalogue.get((identity, previous.get("version")))
            if (prior_record and digest(previous) == prior_record["digest"]
                    and version(previous["version"]) > version(package["version"])):
                raise ValueError("No compatible update; choose an explicit trusted rollback version")
        self.store.put("integrations", identity,
            {**body, "package": package, "previous": previous if previous != package else body.get("previous"),
             "enabled": body.get("enabled") if type(body.get("enabled")) is bool else True,
             "settings": body.get("settings", {}) if isinstance(body.get("settings", {}), dict) else {},
             "installed_at": time.time()},
            expected=old["revision"] if old else 0)

    def _uninstall(self, identity, expected_revision, development_revision):
        """Remove only this profile's database records, never the imported files."""
        owner = self.store.owner
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = dict(db.execute("""SELECT collection,revision FROM documents
                WHERE owner=? AND identity=? AND collection IN ('integrations','extension_development')""",
                (owner, identity)))
            # Revision zero is a legacy snapshot without an installation. Never
            # let an old Remove action uninstall a newly imported/signed copy.
            if ((expected_revision is not None and rows.get("integrations", 0) != expected_revision)
                    or (development_revision is not None and rows.get("extension_development") != development_revision)):
                raise ValueError("Extension changed since review. Open it again.")
            if not rows:
                raise ValueError("Integration is not installed")
            db.execute("""DELETE FROM documents WHERE owner=? AND identity=?
                AND collection IN ('integrations','extension_development')""", (owner, identity))
            for table in ("development_artwork", "extension_receipts", "extension_deferred"):
                if db.execute("SELECT 1 FROM sqlite_master WHERE name=? AND type='table'", (table,)).fetchone():
                    db.execute(f"DELETE FROM {table} WHERE owner=? AND identity=?", (owner, identity))
            # A future install under the same ID may have a different publisher.
            saved = db.execute("""SELECT body FROM documents WHERE owner=? AND collection='workspace'
                AND identity='extension_preferences'""", (owner,)).fetchone()
            prefs = json.loads(saved["body"]) if saved else {}
            if isinstance(prefs, dict):
                priorities = prefs.get("priorities")
                preferred = prefs.get("preferred")
                changed = isinstance(priorities, dict) and identity in priorities
                if changed:
                    del priorities[identity]
                if isinstance(preferred, dict) and identity in preferred.values():
                    prefs["preferred"] = {host: key for host, key in preferred.items() if key != identity}
                    changed = True
                if changed:
                    db.execute("""UPDATE documents SET body=?,updated=?,revision=revision+1
                        WHERE owner=? AND collection='workspace' AND identity='extension_preferences'""",
                        (self.store._encode(prefs), time.time(), owner))
        self.catalogue = {key: record for key, record in self.catalogue.items()
                          if key[0] != identity or not record.get("development")}

    def action(self, identity, action, *, expected_revision=None, development_revision=None):
        if action == "uninstall":
            return self._uninstall(identity, expected_revision, development_revision)
        old = self.store.get("integrations", identity)
        if not old: raise ValueError("Integration is not installed")
        if expected_revision is not None and old["revision"] != expected_revision:
            raise ValueError("Extension changed since review. Open it again.")
        body = old["body"]
        if action == "rollback":
            if body.get("origin") == "development":
                return self.rollback_development(identity, old)
            if body.get("origin") == "registry":
                if not self.remote:
                    raise ValueError("Registry trust source is unavailable")
                self.trusted(body.get("previous"))
                return self.remote.rollback(body, old["revision"])
            package = self.trusted(body.get("previous"))
            body["previous"], body["package"] = body["package"], package
        elif action == "enable":
            self.trusted(body["package"]); body["enabled"] = True
        elif action == "disable": body["enabled"] = False
        elif action == "reset":
            body["settings"] = {}; body["enabled"] = False
        elif action == "cancel-update":
            body.pop("pending", None)
            with self.store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                changed = db.execute("""UPDATE documents SET body=?,revision=revision+1,updated=?
                    WHERE owner=? AND collection='integrations' AND identity=? AND revision=?""",
                    (self.store._encode(body), time.time(), self.store.owner, identity, old["revision"]))
                if not changed.rowcount:
                    raise ValueError("Extension changed; refresh and retry")
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='extension_deferred' AND type='table'").fetchone():
                    db.execute("DELETE FROM extension_deferred WHERE owner=? AND identity=?", (self.store.owner, identity))
            return
        elif action == "reinstall":
            body["package"] = self.trusted(self.catalogue[(identity, body["package"]["version"])]["package"])
        else: raise ValueError("Unknown integration action")
        self.store.put("integrations", identity, body, expected=old["revision"])

    def refresh_registry(self, source, cancel=None):
        if not self.remote:
            raise ValueError("No independently trusted registry has been provisioned")
        self.remote.refresh(source, cancel)
        listing = self.remote.listing(source)
        for identity, row in self.installed().items():
            body = row["body"]
            if body.get("registry_source") != source:
                continue
            package = body["package"]
            try:
                self.remote.authorize(package, source)
            except ValueError:
                self._notify(identity+":"+package["version"]+":blocked", "Extension needs attention",
                             package["name"]+" no longer passes registry verification.")
                continue
            choices = [item for item in listing["packages"] if item["id"] == identity
                       and version(item["version"]) > version(package["version"])]
            if choices:
                newest = max(choices, key=lambda item: version(item["version"]))
                self._notify(identity+":"+newest["version"]+":available", "Extension update available",
                             package["name"]+" "+newest["version"]+" · compatibility is checked before activation.")
        return listing

    def _notify(self, dedup, title, message):
        from .notifications import NotificationCenter
        try:
            NotificationCenter(self.store).add("extension", dedup, title, message, "diagnostics")
        except ValueError:
            pass  # A privacy/account transition must not turn a committed install into a failure.

    def download(self, source, identity, target, cancel=None, *, supplied=None):
        if not self.remote:
            raise ValueError("No independently trusted registry has been provisioned")
        if self.remote.sources.get(source, {}).get("channel") != self.update_preferences()["channel"]:
            raise ValueError("Select this registry's update channel before downloading")
        if any(key == identity and record.get("development") for (key, _), record in self.catalogue.items()):
            raise ValueError("This profile has a local project with the same ID. Uninstall it or remove its snapshot "
                             "under Extensions → Developer, then try again.")
        if any(key == identity and record.get("source") != source for (key, _), record in self.catalogue.items()):
            raise ValueError("A registry cannot replace an extension from another trust source")
        self.remote.download(source, identity, target, cancel, **({"supplied": supplied} if supplied is not None else {}))
        for key, record in self.remote.catalogue().items():
            if key[0] == identity and record["source"] == source:
                self.catalogue[key] = record
        return self.catalogue[(identity, target)]

    def update_all(self, cancel=None, defer=False):
        """Only installed signed packages; additions remain explicit per-package reviews."""
        from .extension_registry import Cancelled, PermissionReview, checkpoint
        result = {"updated": [], "review": [], "failed": {}, "cancelled": False}
        if not self.remote:
            result["failed"] = {identity: "Registry trust source is unavailable"
                                for identity, row in self.installed().items() if row["body"].get("origin") == "registry"}
            return result
        for identity, row in self.installed().items():
            body = row["body"]
            if body.get("origin") != "registry" or body.get("pending"):
                continue
            try:
                checkpoint(cancel)
                source = body["registry_source"]
                if self.remote.sources.get(source, {}).get("channel") != self.update_preferences()["channel"]:
                    continue
                listing = self.remote.listing(source)
                choices = sorted((item for item in listing["packages"] if item["id"] == identity
                                  and version(item["version"]) > version(body["package"]["version"])),
                                 key=lambda item: version(item["version"]), reverse=True)
                for candidate in choices:
                    record = self.download(source, identity, candidate["version"], cancel)
                    try:
                        self.trusted(record["package"])
                    except ValueError:
                        continue
                    self.install(identity, candidate["version"], cancel=cancel, defer=defer() if callable(defer) else defer,
                                 expected_revision=row["revision"])
                    result["updated"].append(identity)
                    break
            except Cancelled:
                result["cancelled"] = True
                break
            except PermissionReview as exc:
                result["review"].append({"id": identity, "digest": exc.digest, "changes": exc.changes})
                self._notify(identity+":"+exc.digest+":review", "Extension permission review",
                             "An update requests additional domains or capabilities. Review it in Extensions.")
            except (ValueError, OSError):
                result["failed"][identity] = "Update failed; the installed version was preserved"
        return result

    def update_preferences(self):
        body = (self.store.get("workspace", "extension_updates") or {}).get("body", {})
        body = body if isinstance(body, dict) else {}
        return {"channel": body.get("channel") if body.get("channel") in {"stable", "preview"} else "stable",
                "automatic": body.get("automatic") is True,
                "defer_playback": body.get("defer_playback", True) is True}

    def configure_updates(self, *, channel="stable", automatic=False, defer_playback=True):
        if channel not in {"stable", "preview"} or type(automatic) is not bool or type(defer_playback) is not bool:
            raise ValueError("Invalid extension update preferences")
        old = self.store.get("workspace", "extension_updates")
        self.store.put("workspace", "extension_updates",
                       {"channel": channel, "automatic": automatic, "defer_playback": defer_playback},
                       expected=old["revision"] if old else 0)

    def active(self):
        active = []
        for row in self.installed().values():
            body = row["body"]
            if not isinstance(body, dict): continue
            if body.get("enabled") is not True: continue
            try:
                package = self.trusted(body["package"])
                if package["id"] == row["identity"]:
                    source = self.catalogue[(package["id"], package["version"])].get("source")
                    if source:
                        self.remote.authorize(package, source, require_receipt=True)
                    active.append(package)
            except (ValueError, KeyError, TypeError): continue
        return active

    def preferences(self):
        row = self.store.get("workspace", "extension_preferences")
        body = row["body"] if row and isinstance(row["body"], dict) else {}
        return {"preferred": body.get("preferred", {}) if isinstance(body.get("preferred"), dict) else {},
                "priorities": body.get("priorities", {}) if isinstance(body.get("priorities"), dict) else {},
                "developer": body.get("developer") is True}

    def developer_mode(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Developer mode must be explicit")
        old = self.store.get("workspace", "extension_preferences")
        self.store.put("workspace", "extension_preferences", dict(self.preferences(), developer=enabled),
                       expected=old["revision"] if old else 0)

    def configure_settings(self, identity, values):
        from anipresence_sdk.validation import settings
        old = self.store.get("integrations", identity)
        if not old:
            raise ValueError("Extension is not installed")
        body = old["body"]
        package = self.trusted(body["package"])
        if package["kind"] != "anime-sdk":
            raise ValueError("Native adapter settings use the desktop's site controls")
        validated = settings(package["rules"]["manifest"], values)
        self.store.put("integrations", identity, dict(body, settings=validated), expected=old["revision"])

    def import_development(self, path, *, cancel=None, reload=False):
        """Explicit user-selected import. No publisher trust or execution is granted."""
        from anipresence_sdk.packages import read_folder, read_package, build, MAX_ARCHIVE
        from anipresence_sdk.testing import run
        path = Path(path).resolve()
        if path.is_dir():
            files = read_folder(path)
            raw = build(files)
            folder = str(path)
        else:
            if not path.is_file() or path.stat().st_size > MAX_ARCHIVE:
                raise ValueError("Local package is missing or oversized")
            raw = path.read_bytes()
            files = read_package(raw)["files"]
            folder = None
        tests = run(files)
        if not tests["passed"]:
            raise ValueError("Development import requires passing fixtures")
        from anipresence_sdk.validation import read_json
        package = sdk_package(read_json(files["manifest.json"]), read_json(files["rules.json"]))
        validate(package)
        identity = package["id"]
        if any(key == identity and not record.get("development") for (key, _), record in self.catalogue.items()):
            raise ValueError("Development packages cannot replace a bundled or registry extension")
        previous = self.store.get("extension_development", identity)
        installed = self.store.get("integrations", identity)
        existing = installed["body"] if installed and isinstance(installed["body"], dict) else {}
        if reload:
            from anipresence_sdk.validation import compatible, permission_changes, settings
            from .extension_registry import PermissionReview
            if (not self.preferences()["developer"] or not previous or not installed or not folder
                    or previous["body"].get("folder") != folder or existing.get("origin") != "development"):
                raise ValueError("Hot reload requires this account's explicitly imported development folder")
            changes = permission_changes(existing["package"]["rules"]["manifest"], package["rules"]["manifest"])
            if any(changes.values()):
                raise PermissionReview(hashlib.sha256(raw).hexdigest(), changes)
            if not compatible(package["rules"]["manifest"], self.app_version, self.extension_version):
                raise ValueError("Reloaded extension is incompatible with the current app/browser")
            settings(package["rules"]["manifest"], existing.get("settings", {}))
        prior = previous["body"] if previous else {}
        changed = prior.get("digest") != digest(package)
        saved_previous = ({key: value for key, value in prior.items() if key != "previous"}
                          if changed and prior else prior.get("previous"))
        body = {"package": package, "digest": digest(package), "folder": folder, "validated_at": time.time(),
                "previous": saved_previous,
                "package_sha256": hashlib.sha256(raw).hexdigest(), "fixtures": tests["count"]}
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            from .extension_registry import checkpoint
            checkpoint(cancel)
            # Presentation data is local, bounded by the SDK package reader and
            # separate from executable plans, portable preferences and trust.
            db.execute("""CREATE TABLE IF NOT EXISTS development_artwork(
                owner TEXT, identity TEXT, digest TEXT, icon BLOB, changes TEXT,
                PRIMARY KEY(owner,identity,digest))""")
            db.execute("DELETE FROM development_artwork WHERE owner=? AND identity=? AND digest<>?",
                       (self.store.owner, identity, (saved_previous or {}).get("package_sha256") or ""))
            db.execute("INSERT OR REPLACE INTO development_artwork VALUES(?,?,?,?,?)",
                       (self.store.owner, identity, body["package_sha256"], files["icon.png"],
                        files["CHANGELOG.md"].decode("utf-8", "replace")[:8000]))
            for collection, old, value in (
                    ("extension_development", previous, body),
                    ("integrations", installed, {**existing, "package": package,
                        "previous": existing.get("package") if changed else existing.get("previous"),
                        "previous_settings": existing.get("settings", {}) if changed else existing.get("previous_settings", {}),
                        "enabled": existing.get("enabled") is True if reload else False,
                        "settings": existing.get("settings", {}), "installed_at": time.time(),
                        "origin": "development"})):
                found = db.execute("SELECT revision FROM documents WHERE owner=? AND collection=? AND identity=?",
                                   (self.store.owner, collection, identity)).fetchone()
                expected = old["revision"] if old else 0
                if (found["revision"] if found else 0) != expected:
                    raise ValueError("Development extension changed; retry the import")
                db.execute("INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?,?)",
                           (self.store.owner, collection, identity, expected+1, time.time(), self.store._encode(value)))
        record = {"package": package, "digest": body["digest"], "reviewed": "Local development · synthetic fixtures",
                  "revoked": False, "reason": "", "development": True, "official": False, "folder": folder,
                  "package_sha256": body["package_sha256"], "development_revision": (previous or {}).get("revision", 0)+1}
        self.catalogue = {key: value for key, value in self.catalogue.items() if key[0] != identity}
        self.catalogue[(identity, package["version"])] = record
        return {"id": identity, "version": package["version"], "fixtures": tests["count"],
                "enabled": existing.get("enabled") is True if reload else False}

    def rollback_development(self, identity, installed):
        """Swap two validated local snapshots, including same-version edits."""
        from anipresence_sdk.validation import compatible, settings
        if not self.preferences()["developer"]:
            raise ValueError("Development extensions are disabled for this account")
        development = self.store.get("extension_development", identity)
        current = development["body"] if development else {}
        previous = current.get("previous")
        if not isinstance(previous, dict):
            raise ValueError("No previous development snapshot is available")
        package = validate(previous.get("package"))
        body = installed["body"]
        if (package["id"] != identity or package["kind"] != "anime-sdk"
                or digest(package) != previous.get("digest")
                or package != body.get("previous")
                or current.get("package") != body.get("package")):
            raise ValueError("Development rollback snapshot failed integrity checks")
        record = self.catalogue.get((identity, body["package"]["version"]))
        if not record or not record.get("development"):
            raise ValueError("Development rollback cannot replace another trust source")
        if not compatible(package["rules"]["manifest"], self.app_version, self.extension_version):
            raise ValueError("Previous development snapshot is incompatible with this app/browser")
        restored_settings = settings(package["rules"]["manifest"], body.get("previous_settings", {}))
        target = dict(previous, previous={key: value for key, value in current.items() if key != "previous"})
        installed_body = dict(body, package=package, previous=body["package"], settings=restored_settings,
                              previous_settings=body.get("settings", {}))
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for collection, row, value in (("extension_development", development, target),
                                            ("integrations", installed, installed_body)):
                result = db.execute("""UPDATE documents SET body=?,revision=revision+1,updated=?
                    WHERE owner=? AND collection=? AND identity=? AND revision=?""",
                    (self.store._encode(value), time.time(), self.store.owner, collection, identity, row["revision"]))
                if result.rowcount != 1:
                    raise ValueError("Development extension changed; refresh and retry")
        self.catalogue = {key: value for key, value in self.catalogue.items() if key[0] != identity}
        self.catalogue[(identity, package["version"])] = dict(record, package=package, digest=target["digest"],
            folder=target.get("folder"), package_sha256=target.get("package_sha256"),
            development_revision=development["revision"]+1)
        return {"id": identity, "version": package["version"], "enabled": body.get("enabled") is True}

    def prefer(self, host, identity=None):
        if (not isinstance(host, str) or len(host) > 253
                or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*[a-z0-9]", host)):
            raise ValueError("Choose a valid lowercase host")
        if identity is not None:
            row = self.store.get("integrations", identity)
            if not row or row["body"].get("enabled") is not True:
                raise ValueError("Preferred extension must be installed and enabled")
            self.trusted(row["body"]["package"])
        old = self.store.get("workspace", "extension_preferences")
        body = self.preferences()
        if identity is None:
            body["preferred"].pop(host, None)
        else:
            body["preferred"][host] = identity
        self.store.put("workspace", "extension_preferences", body, expected=old["revision"] if old else 0)

    def priority(self, identity, value=None):
        if value is not None and (type(value) is not int or not -10000 <= value <= 10000):
            raise ValueError("Priority must be an integer from -10000 to 10000")
        if not self.store.get("integrations", identity):
            raise ValueError("Extension is not installed")
        old = self.store.get("workspace", "extension_preferences")
        body = self.preferences()
        if value is None:
            body["priorities"].pop(identity, None)
        else:
            body["priorities"][identity] = value
        self.store.put("workspace", "extension_preferences", body, expected=old["revision"] if old else 0)


class IntegrationRuntime:
    """One immutable snapshot per account, refreshed by the detection worker."""
    def __init__(self, path, app_version=__version__, extension_version=BRIDGE_VERSION):
        self.path = path; self.account = None; self.packages = (); self.checked = 0
        self.app_version, self.extension_version = app_version, extension_version
        self.clear_health()
        self.preferences = {"preferred": {}, "priorities": {}}
        self.sdk = {}
        self.scope = uuid.uuid4().hex
        self._sdk_signature = None
        self._cache_token = object()
        self._pending = False

    def clear_health(self):
        """Drop session observations without changing any detector or account setting."""
        self.health = {}
        self._extracted = {}
        self.attempts = {}
        self.last_errors = {}
        self.errors = {}
        self.last_conflict = None

    def _health_allowed(self):
        from .privacy import service_for
        privacy = service_for(self.path)
        return self.account is not None and (not privacy or (
            privacy.account == self.account and not privacy.active() and not privacy.cfg.data.privacy_mode))

    def session_health(self, account):
        """Return only metadata from this profile's current, non-private session."""
        if account != self.account or not self._health_allowed():
            return {}
        return {"matches": dict(self.health), "attempts": dict(self.attempts),
                "errors": dict(self.errors), "last_errors": dict(self.last_errors),
                "conflict": copy.deepcopy(self.last_conflict)}

    def extracted(self, account, identity):
        """Only for the open details panel. Never attach page text to report rows."""
        if account == self.account and self._health_allowed():
            return self._extracted.get(identity, "")
        return ""

    def restart(self, account, identity):
        """Caller holds the controller lock. Reload trusted plans on the next worker tick."""
        if account != self.account or not any(p["id"] == identity for p in self.packages):
            raise ValueError("Enable this extension and refresh Health first.")
        self._cache_token = object()
        self._sdk_signature = None
        self.checked = 0
        for log in (self.health, self.attempts, self.errors, self.last_errors, self._extracted):
            log.pop(identity, None)
        if self.last_conflict and identity in self.last_conflict["candidates"]:
            self.last_conflict = None

    def _state_token(self, account):
        """Cheap revision snapshot; unchanged polls do not reopen/verify every ZIP."""
        import sqlite3
        from .private_store import account_key
        from .privacy import service_for
        path = Path(self.path)
        rows, catalogues = (), ()
        if path.exists():
            with sqlite3.connect(path, timeout=5) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='documents' AND type='table'").fetchone():
                    rows = tuple(db.execute("""SELECT collection,identity,revision,updated FROM documents
                        WHERE owner=? AND (collection IN ('integrations','extension_development','local_sites')
                        OR collection='workspace' AND identity IN ('extension_preferences','extension_updates'))
                        ORDER BY collection,identity LIMIT 1500""", (account_key(account),)))
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='extension_catalogues' AND type='table'").fetchone():
                    catalogues = tuple(db.execute("SELECT source,sequence,authority FROM extension_catalogues ORDER BY source"))
        trust = Path(__file__).resolve().parents[2] / "assets/integrations/trust.json"
        root_digest = hashlib.sha256(trust.read_bytes()).hexdigest()
        privacy = service_for(self.path)
        return (account, self.app_version, self.extension_version, privacy.epoch if privacy else None,
                root_digest, rows, catalogues)

    def invalidate_snapshots(self):
        self.scope = uuid.uuid4().hex
        self.clear_health()

    def refresh(self, account, *, playback_active=True):
        if account == self.account and time.monotonic()-self.checked < 2: return
        token = self._state_token(account)
        if token == self._cache_token and (playback_active or not self._pending):
            self.checked = time.monotonic()
            return
        if account != self.account:
            self.invalidate_snapshots()
        manager = IntegrationManager(self.path, account, self.app_version, self.extension_version)
        self._pending = any(row["body"].get("pending") for row in manager.installed().values())
        if manager.remote and not playback_active:
            try:
                for identity in manager.remote.activate_pending(app_version=self.app_version, bridge_version=self.extension_version):
                    manager._notify(identity+":activated", "Extension update activated",
                                    "The reviewed update is now active.")
                self._pending = False
            except ValueError:
                # A revoked/expired deferred version cannot replace the current one.
                self.errors["updates"] = "Deferred activation needs review in Extensions"
                self._pending = False  # Retry when catalogue/preferences/installed revisions change.
        previous = {p["id"]: p for p in self.packages}
        self.packages = tuple(manager.active())
        active = {p["id"]: p for p in self.packages}
        for identity in previous:
            if previous[identity] != active.get(identity):
                for log in (self.health, self.attempts, self.errors, self.last_errors, self._extracted):
                    log.pop(identity, None)
                if self.last_conflict and identity in self.last_conflict["candidates"]:
                    self.last_conflict = None
        self.preferences = manager.preferences()
        self.sdk = {}
        for package in self.packages:
            if package["kind"] == "anime-sdk":
                from anipresence_sdk.runtime import Runtime
                try:
                    row = manager.store.get("integrations", package["id"])
                    self.sdk[package["id"]] = Runtime(package["rules"]["manifest"], package["rules"]["extract"],
                                                      row["body"].get("settings", {}) if row else {})
                    self.errors.pop(package["id"], None)
                except ValueError:
                    self.errors[package["id"]] = "Invalid extension settings"
        signature = tuple(sorted((identity, runtime.plan_id, digest(runtime.settings)) for identity, runtime in self.sdk.items()))
        if signature != self._sdk_signature:
            # Rotating collection plans is independent of the session boundary.
            self.scope = uuid.uuid4().hex
            self._sdk_signature = signature
        self.account = account; self.checked = time.monotonic()
        self._cache_token = token

    def collection_plans(self):
        return [dict(runtime.collection_plan(), scope=self.scope) for runtime in list(self.sdk.values())[:64]]

    def _record(self, identity, *, result=None, error=""):
        if not self._health_allowed():
            return
        now = time.time()
        self.attempts[identity] = now
        if result is not None:
            self.health[identity] = now
            self.errors.pop(identity, None)
            title = " ".join(str(result.cleaned_title or "").split())[:120]
            if not title.isprintable() or re.search(r"[:/\\@<>=?]|(?:token|bearer|password)\b", title, re.I):
                title = ""
            fields = [title] if title else []
            for label, value in (("Season", result.season), ("Episode", result.episode), ("AniList", result.anilist_id)):
                if re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,4})?", str(value)):
                    fields.append(f"{label} {value}")
            self._extracted[identity] = " · ".join(fields)
        if error:
            self.errors[identity] = error
            self.last_errors[identity] = (now, error)

    def probe(self, identity, contexts):
        """One adapter, isolated from live arbitration, session and health writes."""
        trial = copy.copy(self)
        trial.packages = tuple(p for p in self.packages if p["id"] == identity)
        if not trial.packages:
            return "Enable a compatible extension and wait for the next detection tick."
        trial.clear_health()
        for context in contexts:
            result = trial.anime(context)
            if result:
                fields = ["title" if result.cleaned_title else "identity"]
                if identity == "official-netflix":
                    fields.append("via " + result.source)
                if result.episode:
                    fields.append("episode")
                if result.season:
                    fields.append("season")
                if result.anilist_id:
                    fields.append("AniList ID")
                return "Matched this snapshot: " + ", ".join(fields) + ". No tracking changes."
        if identity in trial.errors:
            return trial.errors[identity]
        if identity in trial.attempts:
            if identity == "official-netflix":
                return f"Netflix video found · missing player labels. Show playback controls, or reload this watch tab with Bridge {BRIDGE_VERSION}."
            return "Matching domain, but no episode metadata was extracted from this snapshot."
        return "No matching Bridge video. Start an episode on a supported domain and try again."

    @staticmethod
    def url(package, url):
        if not isinstance(url, str) or len(url) > 4096: return None
        try:
            parts = urlsplit(url)
            if (parts.scheme != "https" or parts.hostname not in package["hosts"]
                    or parts.username is not None or parts.port not in (None, 443)): return None
            return parts
        except ValueError: return None

    def anime(self, context):
        from ..browser.official import steps
        installed = {package["id"]: package for package in self.packages}
        ordered = [(priority, identity, detector) for priority, identity, detector in steps()
                   if identity in installed]
        ordered.extend((1300+index, package["id"], None) for index, package in enumerate(self.packages)
                       if package["kind"] in {"anime-title", "anime-sdk"})
        try:
            host = urlsplit(context.url).hostname or ""
        except ValueError:
            return None
        preferred = self.preferences["preferred"].get(host)
        priorities = self.preferences["priorities"]
        ordered.sort(key=lambda item: (item[1] != preferred,
                     priorities.get(item[1], item[0]) if type(priorities.get(item[1], item[0])) is int else item[0],
                     item[0], item[1]))
        matching = []
        for priority, identity, detector in ordered:
            try:
                package = installed[identity]
                if detector is not None:
                    match = detector.matches(context.url)
                else:
                    if package["kind"] == "anime-sdk":
                        match = identity in self.sdk and host in self.sdk[identity].domains
                    else:
                        url = self.url(package, context.url)
                        match = url and url.path.startswith(package["rules"]["path_prefix"])
                        if match and identity.startswith("local-site-"):
                            match = not context.is_navigation_page
                if match:
                    matching.append((priority, identity, detector))
            except Exception:
                self._record(identity, error="Adapter failed for the current snapshot")
        contenders = list(dict.fromkeys(identity for _, identity, _ in matching))
        self.last_conflict = None
        for _, identity, detector in matching:
            package = installed[identity]
            try:
                self._record(identity)
                if detector is not None:
                    if detector.is_navigation(context):
                        self.last_conflict = None
                        return None
                    result = detector.detect(context)
                else:
                    result = self._declarative_anime(package, context)
                if result:
                    result.extension_id = identity
                    self._record(identity, result=result)
                    if len(contenders) > 1 and self._health_allowed():
                        self.last_conflict = {"winner": identity, "preferred": identity == preferred,
                                              "candidates": contenders}
                    return result
            except Exception:
                # No page URL, title, credentials or arbitrary provider errors in diagnostics.
                self._record(identity, error="Adapter failed for the current snapshot")
        return None

    def _declarative_anime(self, package, context):
        from ..browser.detectors import Detection, _extract_title_episode_from_page_title
        if package["kind"] == "anime-sdk":
            runtime = self.sdk.get(package["id"])
            if not runtime:
                return None
            data = context.extension_data if isinstance(context.extension_data, dict) else {}
            data = data.get(package["id"], {})
            data = data if isinstance(data, dict) else {}
            if data.get("plan") != runtime.plan_id or data.get("scope") != self.scope:
                data = {}  # Old content-script snapshots cannot satisfy a new extraction plan.
            # Never trust a per-extension claim about the top page's URL/title.
            result = runtime.evaluate(dict(data, url=context.url, title=context.document_title))
            if not result:
                return None
            from ..browser.detectors import VideoState
            player = result.get("player")
            video = (VideoState(has_video=True, current_time=player["position"], duration=player["duration"],
                                paused=player["paused"], ended=player["ended"], ready_state=player.get("ready_state", 3),
                                player_id=player["id"], sampled_at=player.get("sampled_at"),
                                seek_generation=player.get("seek_generation", 0),
                                playback_rate=player["rate"], seeking=player["seeking"], src=player["id"])
                     if player else None)
            return Detection(package["name"], context.url, raw_title=context.document_title[:1000], video=video,
                             cleaned_title=result.get("title", ""), episode=result.get("episode"),
                             anilist_id=result.get("anilist_id"), episode_title=result.get("episode_title", ""),
                             source="extension:"+package["id"], extraction_confidence=result["confidence"])
        if package["kind"] == "anime-title":
            url = self.url(package, context.url); rules = package["rules"]
            if not url or not url.path.startswith(rules["path_prefix"]): return None
            title, episode = _extract_title_episode_from_page_title(context.document_title[:1000].split(rules["title_separator"])[0])
            if not title or rules["require_episode"] and not episode: return None
            return Detection(package["name"], context.url, raw_title=context.document_title[:1000],
                              cleaned_title=title, episode=episode, source="integration:"+package["id"])
