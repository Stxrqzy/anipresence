"""One-way import of the former global site list into account-owned title rules."""
import hashlib
import json
import logging
import sqlite3
import time

from anipresence_sdk.packages import atomic_write
from ..notifications import NotificationCenter

MAX_SITES = 128
LEGACY_ID = "official-custom-sites"


def site_package(entry):
    """Only two bounded strings are inputs. Never import a rule, pattern or URL path."""
    from ..integrations import validate
    if not isinstance(entry, dict):
        raise ValueError("Invalid site")
    raw, name = entry.get("host"), entry.get("name", "")
    if not isinstance(raw, str) or len(raw) > 2048 or not isinstance(name, str):
        raise ValueError("Invalid site metadata")
    host = raw.strip().lower()
    if host.startswith(("http://", "https://")):
        host = host.split("://", 1)[1]
    host = host.split("/", 1)[0].removesuffix(".")
    name = name.strip() or host
    if not name.isprintable() or len(name) > 120 or any(c in name for c in "<>"):
        raise ValueError("Invalid site name")
    return validate({
        "schema": 1, "id": "local-site-" + hashlib.sha256(host.encode()).hexdigest()[:24],
        "name": name, "version": "1.0.0", "author": "Local profile", "license": "Personal use",
        "description": "Migrated site · reads the page title on this exact HTTPS host only.",
        "homepage": "https://" + host, "min_app": "4.0.0", "max_app": "4.99.99",
        "min_extension": "1.9.0", "kind": "anime-title", "hosts": [host],
        "rules": {"path_prefix": "/", "title_separator": " | ", "require_episode": True},
    })


def add_local_packages(store, catalogue):
    """Rebuild the fixed template from local pins, never from installed/backup data."""
    from ..integrations import digest
    reserved = {key[0] for key in catalogue}
    for row in store.list("local_sites", limit=MAX_SITES):
        try:
            package = site_package(row["body"])
        except ValueError:
            continue
        identity = package["id"]
        if row["identity"] == identity and identity not in reserved:
            catalogue[identity, package["version"]] = {
                "package": package, "digest": digest(package), "official": False, "local": True,
                "reviewed": "Local · migrated site", "revoked": False, "reason": ""}


def _import(manager, packages, fingerprint, total):
    from .native_v400 import migrate
    store = manager.store
    owner = store.owner
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        migrate(db, store)

        def lookup(collection, identity):
            row = db.execute("SELECT body FROM documents WHERE owner=? AND collection=? AND identity=?",
                             (owner, collection, identity)).fetchone()
            return json.loads(row[0]) if row else None

        def insert(collection, identity, body):
            db.execute("INSERT INTO documents VALUES(?,?,?,1,?,?)",
                       (owner, collection, identity, time.time(), store._encode(body)))

        done = lookup("legacy_sites", fingerprint)
        if done is not None:
            return done
        adapter = lookup("legacy_sites", "adapter")
        bootstrap = lookup("workspace", "official_extensions_v1")
        removed = adapter is None and bootstrap is not None and bootstrap != {"schema": 2}
        enabled = adapter is None or (isinstance(adapter, dict) and adapter.get("enabled") is True)
        reserved = {key[0] for key in manager.catalogue}
        remaining = MAX_SITES - db.execute(
            "SELECT COUNT(*) FROM documents WHERE owner=? AND collection='local_sites'", (owner,)).fetchone()[0]
        imported = {}
        if not removed:
            for package in packages:
                identity = package["id"]
                if (remaining <= 0 or identity in reserved or lookup("integrations", identity) is not None
                        or lookup("local_sites", identity) is not None):
                    continue
                insert("local_sites", identity, {"host": package["hosts"][0], "name": package["name"]})
                insert("integrations", identity, {
                    "package": package, "origin": "local-migration", "enabled": enabled,
                    "settings": {}, "previous": None, "installed_at": time.time()})
                imported[package["hosts"][0]] = identity
                remaining -= 1
        preferences = lookup("workspace", "extension_preferences")
        if imported and isinstance(preferences, dict):
            preferred = preferences.get("preferred")
            priorities = preferences.get("priorities")
            changed = False
            if isinstance(preferred, dict):
                for host, identity in imported.items():
                    if preferred.get(host) == LEGACY_ID:
                        preferred[host] = identity
                        changed = True
            if isinstance(priorities, dict) and type(priorities.get(LEGACY_ID)) is int:
                priority = priorities.pop(LEGACY_ID)
                for identity in imported.values():
                    priorities.setdefault(identity, priority)
                changed = True
            if changed:
                db.execute("""UPDATE documents SET body=?,updated=?,revision=revision+1
                              WHERE owner=? AND collection='workspace' AND identity='extension_preferences'""",
                           (store._encode(preferences), time.time(), owner))
        result = {"imported": len(imported), "skipped": total-len(imported), "enabled": enabled and not removed}
        insert("legacy_sites", fingerprint, result)
        return result


def migrate_sites(cfg, database):
    """Archive before writes. A crash between accounts or before config save is replayable."""
    from ..integrations import IntegrationManager
    sites = cfg.data.custom_sites
    if sites == []:
        return
    try:
        raw = json.dumps(sites, indent=2).encode()
        fingerprint = hashlib.sha256(raw).hexdigest()
        archive = cfg.path.parent / "legacy" / "custom-sites-v1.json"
        if archive.exists() and archive.read_bytes() != raw:
            archive = archive.with_name(f"custom-sites-v1-{fingerprint}.json")
        if not archive.exists():
            atomic_write(archive, raw)
        if archive.read_bytes() != raw:
            raise ValueError("Recovery file changed")
        packages = {}
        entries = sites if isinstance(sites, list) else [None]
        for entry in entries[:MAX_SITES]:
            try:
                package = site_package(entry)
            except ValueError:
                continue
            packages.setdefault(package["id"], package)
        for account in dict.fromkeys([cfg.data.anilist_username, *cfg.data.anilist_accounts, ""]):
            manager = IntegrationManager(database, account, bootstrap=False)
            result = _import(manager, packages.values(), fingerprint, len(entries))
            status = "enabled" if result["enabled"] else "disabled"
            NotificationCenter(manager.store).add(
                "extension", "custom-sites:" + fingerprint, "Custom sites moved to Extensions",
                f"{result['imported']} local extensions ({status}); {result['skipped']} skipped. "
                "Detection now requires an exact HTTPS host and an episode in the page title. "
                f"Original entries: legacy/{archive.name}")
        cfg.set(custom_sites=[])
    except (OSError, ValueError, sqlite3.Error):
        logging.getLogger(__name__).warning("Site migration incomplete; original entries retained for retry.")
