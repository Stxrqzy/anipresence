"""Desktop-owned signed catalogue, bounded artifact cache and install receipts.

Trust roots come from the application distribution, never a package or backup.
The trust ledger shares the private database transaction with activation, but
uses dedicated tables excluded from portable account backups.
"""
import base64
import hashlib
import http.client
import ipaddress
import json
import socket
import ssl
import time
from pathlib import Path
from urllib.parse import urlsplit

from anipresence_sdk.community import CREATIVE, PACKAGES, STABLE
from anipresence_sdk.packages import MAX_ARCHIVE, read_package
from anipresence_sdk.trust import MAX_REGISTRY, _https, authorize_package, verify
from anipresence_sdk.validation import canonical, compatible, permission_changes, read_json, settings, version

from ..browser.sites import BRIDGE_VERSION
from .private_store import RevisionConflict

CACHE_BYTES = 128_000_000
MAX_SOURCES = 8


class Cancelled(ValueError):
    pass


class PermissionReview(ValueError):
    def __init__(self, digest, changes):
        super().__init__("Review the extension's added domains and capabilities before activation")
        self.digest, self.changes = digest, changes


def checkpoint(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled("Extension operation cancelled")


def sources():
    path = Path(__file__).resolve().parents[2] / "assets/integrations/trust.json"
    return validate_sources(read_json(path.read_bytes()))


def validate_sources(value):
    if (not isinstance(value, dict) or set(value) != {"schema", "sources"} or value["schema"] != 1
            or not isinstance(value["sources"], list) or len(value["sources"]) > MAX_SOURCES):
        raise ValueError("Invalid independently provisioned registry sources")
    from anipresence_sdk.trust import ID
    from anipresence_sdk.validation import domain
    result = {}
    for item in value["sources"]:
        if not isinstance(item, dict) or set(item) != {"id", "url", "channel", "keys", "download_domains"}:
            raise ValueError("Invalid registry source")
        identity = item["id"]
        if (not isinstance(identity, str) or not ID.fullmatch(identity) or identity in result
                or item["channel"] not in {"stable", "preview"}):
            raise ValueError("Invalid or duplicate registry identity")
        _https(item["url"])
        domains = item["download_domains"]
        if not isinstance(domains, list) or not 1 <= len(domains) <= 16:
            raise ValueError("Registry requires bounded download domains")
        for host in domains:
            domain(host)
        if not isinstance(item["keys"], dict) or not 1 <= len(item["keys"]) <= 8:
            raise ValueError("Registry requires independently provisioned signing keys")
        keys = {}
        for key_id, encoded in item["keys"].items():
            if not isinstance(key_id, str) or not ID.fullmatch(key_id):
                raise ValueError("Invalid signing key identity")
            try:
                key = base64.b64decode(encoded, validate=True)
            except (ValueError, TypeError) as exc:
                raise ValueError("Invalid signing public key") from exc
            if len(key) != 32:
                raise ValueError("Signing public keys must contain 32 bytes")
            keys[key_id] = key
        result[identity] = dict(item, keys=keys)
    return result


def check_package_url(root, record):
    """Match the official publisher's immutable filename convention on shared Pages hosting."""
    if urlsplit(record["url"]).hostname not in root["download_domains"]:
        raise ValueError("Package URL is outside the provisioned download domains")
    if root["url"] == STABLE and record["url"] != f"{PACKAGES}{record['id']}-{record['version']}.apext":
        raise ValueError("Package URL is outside the official package directory or has the wrong filename")
    if root["url"] == CREATIVE and record["url"] != f"{PACKAGES}{record['id']}-{record['version']}.apcontent":
        raise ValueError("Unexpected creative package address")


def download_https(url, limit, cancel=None):
    """No redirects/proxies/cookies; pin a public DNS answer for the TLS socket."""
    _https(url)
    checkpoint(cancel)
    parts = urlsplit(url)
    addresses = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
        raise ValueError("Registry transport requires a public network destination")
    address = str(addresses[0][4][0])
    deadline = time.monotonic()+30
    context = ssl.create_default_context()

    class PinnedHTTPS(http.client.HTTPSConnection):
        def connect(self):
            raw = socket.create_connection((address, 443), timeout=10)
            try:
                self.sock = context.wrap_socket(raw, server_hostname=self.host)
            except BaseException:
                raw.close()
                raise

    connection = PinnedHTTPS(parts.hostname, timeout=10, context=context)
    try:
        checkpoint(cancel)
        connection.request("GET", parts.path or "/", headers={
            "Accept": "application/octet-stream", "Accept-Encoding": "identity",
            "User-Agent": "AniPresence-ExtensionManager/1"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Registry download failed; redirects are not followed")
        length = response.getheader("Content-Length")
        if length and (not length.isdecimal() or int(length) > limit):
            raise ValueError("Registry download exceeds its resource limit")
        if response.getheader("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("Compressed HTTP responses are unsupported")
        chunks, size = [], 0
        while True:
            checkpoint(cancel)
            remaining = deadline-time.monotonic()
            if remaining <= 0:
                raise ValueError("Registry download timed out")
            if connection.sock:
                connection.sock.settimeout(min(10, remaining))
            chunk = response.read1(min(65536, limit+1-size))
            if not chunk:
                break
            chunks.append(chunk); size += len(chunk)
            if size > limit:
                raise ValueError("Registry download exceeds its resource limit")
        if length and size != int(length):
            raise ValueError("Incomplete registry download")
        return b"".join(chunks)
    finally:
        connection.close()


class RegistryStore:
    def __init__(self, store, provisioned=None, transport=None, clock=None):
        self.store = store
        self.sources = sources() if provisioned is None else validate_sources(provisioned)
        self.transport = transport or download_https
        self.clock = clock or time.time
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS extension_authorities(
                    digest TEXT PRIMARY KEY, source TEXT NOT NULL, envelope BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS extension_catalogues(
                    source TEXT PRIMARY KEY, sequence INTEGER NOT NULL, authority TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS extension_artifacts(
                    digest TEXT PRIMARY KEY, source TEXT NOT NULL, identity TEXT NOT NULL,
                    version TEXT NOT NULL, authority TEXT NOT NULL, archive BLOB NOT NULL,
                    accessed REAL NOT NULL, UNIQUE(source,identity,version));
                CREATE TABLE IF NOT EXISTS extension_receipts(
                    owner TEXT NOT NULL, identity TEXT NOT NULL, version TEXT NOT NULL,
                    digest TEXT NOT NULL, authority TEXT NOT NULL, installed REAL NOT NULL,
                    PRIMARY KEY(owner,identity,version));
                CREATE TABLE IF NOT EXISTS extension_deferred(
                    owner TEXT NOT NULL, identity TEXT NOT NULL, source TEXT NOT NULL,
                    digest TEXT NOT NULL, base_digest TEXT NOT NULL,
                    PRIMARY KEY(owner,identity));
                CREATE TABLE IF NOT EXISTS extension_revocations(
                    source TEXT NOT NULL, identity TEXT NOT NULL, version TEXT NOT NULL,
                    reason TEXT NOT NULL, PRIMARY KEY(source,identity,version));
                CREATE TABLE IF NOT EXISTS extension_versions(
                    source TEXT NOT NULL, identity TEXT NOT NULL, version TEXT NOT NULL,
                    digest TEXT NOT NULL, PRIMARY KEY(source,identity,version));
            """)

    def _verified(self, source, envelope, **options):
        root = self.sources.get(source)
        if not root:
            raise ValueError("Registry source is not independently trusted")
        result = verify(bytes(envelope), root["keys"], now=self.clock(), **options)
        if result["payload"]["channel"] != root["channel"]:
            raise ValueError("Registry channel does not match its provisioned source")
        return result

    def _current(self, db, source, *, expired=False):
        row = db.execute("""SELECT c.sequence,a.envelope FROM extension_catalogues c
            JOIN extension_authorities a ON a.digest=c.authority WHERE c.source=?""", (source,)).fetchone()
        if not row:
            raise ValueError("Refresh this signed registry before downloading extensions")
        return self._verified(source, row["envelope"], minimum_sequence=row["sequence"], allow_expired=expired)

    def refresh(self, source, cancel=None):
        root = self.sources.get(source)
        if not root:
            raise ValueError("Registry source is not independently trusted")
        raw = self.transport(root["url"], MAX_REGISTRY, cancel)
        checkpoint(cancel)
        verified = self._verified(source, raw)
        authority = hashlib.sha256(raw).hexdigest()
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT * FROM extension_catalogues WHERE source=?", (source,)).fetchone()
            if old:
                if verified["payload"]["sequence"] < old["sequence"]:
                    raise ValueError("Registry rollback is forbidden")
                if verified["payload"]["sequence"] == old["sequence"]:
                    previous = self._current(db, source, expired=True)
                    if verified["sha256"] != previous["sha256"]:
                        raise ValueError("Registry sequence was reused with different contents")
            for record in verified["payload"]["packages"]:
                if root["url"] in (STABLE, CREATIVE):
                    check_package_url(root, record)
                prior = db.execute("""SELECT digest FROM extension_versions
                    WHERE source=? AND identity=? AND version=?""",
                                   (source, record["id"], record["version"])).fetchone()
                if prior and prior["digest"] != record["sha256"]:
                    raise ValueError("Published extension versions are immutable")
                db.execute("INSERT OR IGNORE INTO extension_versions VALUES(?,?,?,?)",
                           (source, record["id"], record["version"], record["sha256"]))
            checkpoint(cancel)
            db.execute("INSERT OR IGNORE INTO extension_authorities VALUES(?,?,?)", (authority, source, raw))
            db.execute("INSERT OR REPLACE INTO extension_catalogues VALUES(?,?,?)",
                       (source, verified["payload"]["sequence"], authority))
            # Revocation is sticky across channels/catalogue pruning and offline restarts.
            for row in verified["payload"]["revocations"]:
                db.execute("INSERT OR REPLACE INTO extension_revocations VALUES(?,?,?,?)",
                           (source, row["id"], row["version"], row["reason"]))
            for table in ("extension_versions", "extension_revocations"):
                if db.execute(f"SELECT count(*) FROM {table} WHERE source=?", (source,)).fetchone()[0] > 50000:
                    raise ValueError("Registry history exceeds the supported resource limit")
            self._prune(db)
        return verified

    def listing(self, source):
        with self.store.connect() as db:
            current = self._current(db, source, expired=True)
            return {"source": source, "channel": current["payload"]["channel"],
                    "expired": current["expired"], "sequence": current["payload"]["sequence"],
                    "packages": current["payload"]["packages"]}

    @staticmethod
    def _revoked(db, source, identity, target):
        row = db.execute("""SELECT reason FROM extension_revocations
            WHERE source=? AND identity=? AND version IN (?, '*') LIMIT 1""", (source, identity, target)).fetchone()
        if row:
            raise ValueError("Extension revoked: "+row["reason"])

    def download(self, source, identity, target, cancel=None, *, supplied=None):
        with self.store.connect() as db:
            current = self._current(db, source)
            self._revoked(db, source, identity, target)
            record = next((item for item in current["payload"]["packages"]
                           if (item["id"], item["version"]) == (identity, target)), None)
            if not record:
                raise ValueError("Extension version is absent from the signed registry")
            existing = db.execute("SELECT archive FROM extension_artifacts WHERE digest=?",
                                  (record["sha256"],)).fetchone()
        check_package_url(self.sources[source], record)
        raw = supplied if supplied is not None else (
            bytes(existing["archive"]) if existing else self.transport(record["url"], record["size"], cancel))
        checkpoint(cancel)
        package = read_package(raw, record["sha256"])
        authorize_package(current, package)
        if (package["manifest"]["id"], package["manifest"]["version"]) != (identity, target):
            raise ValueError("Downloaded package identity does not match the requested version")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            latest = self._current(db, source)
            authorize_package(latest, package)
            self._revoked(db, source, identity, target)
            old = db.execute("SELECT digest FROM extension_artifacts WHERE source=? AND identity=? AND version=?",
                             (source, identity, target)).fetchone()
            if old and old["digest"] != package["sha256"]:
                raise ValueError("Published extension versions are immutable")
            collision = db.execute("SELECT source FROM extension_artifacts WHERE identity=? AND source<>? LIMIT 1",
                                   (identity, source)).fetchone()
            if collision:
                raise ValueError("An extension identity is already owned by another registry source")
            checkpoint(cancel)
            self._prune(db, incoming=0 if existing else len(raw))
            authority = db.execute("SELECT authority FROM extension_catalogues WHERE source=?", (source,)).fetchone()[0]
            db.execute("INSERT OR REPLACE INTO extension_artifacts VALUES(?,?,?,?,?,?,?)",
                       (package["sha256"], source, identity, target, authority, raw, self.clock()))
        return package

    def _prune(self, db, incoming=0):
        total = db.execute("SELECT coalesce(sum(length(archive)),0) FROM extension_artifacts").fetchone()[0]
        count = db.execute("SELECT count(*) FROM extension_artifacts").fetchone()[0]
        if total+incoming > CACHE_BYTES or count+bool(incoming) > 500:
            candidates = db.execute("""SELECT digest,length(archive) AS size FROM extension_artifacts
                WHERE digest NOT IN (SELECT digest FROM extension_receipts)
                AND digest NOT IN (SELECT digest FROM extension_deferred)
                ORDER BY accessed,digest""").fetchall()
            for row in candidates:
                db.execute("DELETE FROM extension_artifacts WHERE digest=?", (row["digest"],))
                total -= row["size"]; count -= 1
                if total+incoming <= CACHE_BYTES and count+bool(incoming) <= 500:
                    break
        if total+incoming > CACHE_BYTES or count+bool(incoming) > 500:
            raise ValueError("Extension cache is full; remove unused installed versions before downloading")
        db.execute("""DELETE FROM extension_authorities WHERE digest NOT IN
            (SELECT authority FROM extension_catalogues UNION SELECT authority FROM extension_artifacts
             UNION SELECT authority FROM extension_receipts)""")

    def catalogue(self):
        """Verified cached metadata, including installed known-good offline versions."""
        from .integrations import digest, sdk_package
        result = {}
        with self.store.connect() as db:
            rows = db.execute("""SELECT p.*,a.envelope FROM extension_artifacts p
                JOIN extension_authorities a ON a.digest=p.authority ORDER BY p.identity,p.version LIMIT 500""").fetchall()
            for row in rows:
                if row["source"] not in self.sources:
                    continue
                try:
                    package = read_package(bytes(row["archive"]), row["digest"])
                    original = self._verified(row["source"], row["envelope"], allow_expired=True)
                    # Expired signatures still authenticate existing package bytes.
                    record = authorize_package(dict(original, expired=False), package)
                    projected = sdk_package(package["manifest"], package["rules"])
                    blocked = ""
                    try:
                        self._revoked(db, row["source"], row["identity"], row["version"])
                    except ValueError as exc:
                        blocked = str(exc)
                    result[(row["identity"], row["version"])] = {
                        "package": projected, "digest": digest(projected),
                        "reviewed": "Signed registry · "+record["publisher"],
                        "publisher": record["publisher"], "revoked": bool(blocked), "reason": blocked,
                        "icon": package["files"]["icon.png"],
                        "changelog": package["files"]["CHANGELOG.md"].decode("utf-8", "replace")[:8000],
                        "source": row["source"], "package_sha256": row["digest"], "official": False}
                except ValueError:
                    continue
        return result

    def authorize(self, projected, source, *, installing=False, require_receipt=False, db=None):
        from .integrations import sdk_package
        if db is None:
            with self.store.connect() as connection:
                return self.authorize(projected, source, installing=installing, require_receipt=require_receipt, db=connection)
        identity, target = projected["id"], projected["version"]
        row = db.execute("""SELECT p.*,a.envelope FROM extension_artifacts p
            JOIN extension_authorities a ON a.digest=p.authority
            WHERE p.source=? AND p.identity=? AND p.version=?""", (source, identity, target)).fetchone()
        if not row:
            raise ValueError("Verified extension artifact is unavailable")
        self._revoked(db, source, identity, target)
        package = read_package(bytes(row["archive"]), row["digest"])
        if sdk_package(package["manifest"], package["rules"]) != projected:
            raise ValueError("Installed extension differs from its signed artifact")
        original = self._verified(source, row["envelope"], allow_expired=True)
        authorize_package(dict(original, expired=False), package)
        receipt = db.execute("""SELECT 1 FROM extension_receipts
            WHERE owner=? AND identity=? AND version=? AND digest=?""",
                             (self.store.owner, identity, target, row["digest"])).fetchone()
        if require_receipt and not receipt:
            raise ValueError("Extension requires a local reviewed installation receipt")
        if installing or not receipt:
            authorize_package(self._current(db, source), package)
        return dict(row)

    def activate(self, projected, source, *, approved_digest=None, cancel=None, defer=False, expected_revision=None):
        identity, target = projected["id"], projected["version"]
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            artifact = self.authorize(projected, source, installing=True, db=db)
            old = db.execute("""SELECT revision,body FROM documents
                WHERE owner=? AND collection='integrations' AND identity=?""", (self.store.owner, identity)).fetchone()
            if expected_revision is not None and (old["revision"] if old else 0) != expected_revision:
                raise RevisionConflict("Extension changed during the update; refresh and retry")
            body = json.loads(old["body"]) if old else {}
            previous = body.get("package")
            manifest = projected["rules"]["manifest"]
            before = previous["rules"]["manifest"] if previous and previous.get("kind") == "anime-sdk" else {"permissions": {}}
            if previous:
                try:
                    self.authorize(previous, source, require_receipt=True, db=db)
                except ValueError:
                    before = {"permissions": {}}  # Restored preferences cannot manufacture permission consent.
            settings(manifest, body.get("settings", {}))
            changes = permission_changes(before, manifest)
            if any(changes.values()) and approved_digest != artifact["digest"]:
                raise PermissionReview(artifact["digest"], changes)
            if previous and version(previous["version"]) > version(target):
                raise ValueError("Use rollback to activate a previous extension version")
            checkpoint(cancel)
            if defer and previous:
                body["pending"] = {"package": projected, "source": source, "digest": artifact["digest"],
                                   "base_digest": hashlib.sha256(canonical(previous)).hexdigest()}
                db.execute("INSERT OR REPLACE INTO extension_deferred VALUES(?,?,?,?,?)",
                           (self.store.owner, identity, source, artifact["digest"], body["pending"]["base_digest"]))
            else:
                body.update(package=projected, previous=previous if previous != projected else body.get("previous"),
                            enabled=body.get("enabled", True), settings=body.get("settings", {}),
                            installed_at=self.clock(), origin="registry", registry_source=source)
                body.pop("pending", None)
                self._receipt(db, identity, target, artifact, body.get("previous"))
            db.execute("INSERT OR REPLACE INTO documents VALUES(?,'integrations',?,?,?,?)",
                       (self.store.owner, identity, old["revision"]+1 if old else 1, self.clock(), self.store._encode(body)))
        return {"id": identity, "version": target, "deferred": bool(defer and previous)}

    def _receipt(self, db, identity, target, artifact, previous=None):
        db.execute("DELETE FROM extension_deferred WHERE owner=? AND identity=?", (self.store.owner, identity))
        db.execute("INSERT OR REPLACE INTO extension_receipts VALUES(?,?,?,?,?,?)",
                   (self.store.owner, identity, target, artifact["digest"], artifact["authority"], self.clock()))
        # Pin current + rollback version, rather than an unbounded installed history.
        prior = previous.get("version") if previous else None
        db.execute("DELETE FROM extension_receipts WHERE owner=? AND identity=? AND version NOT IN (?,?)",
                   (self.store.owner, identity, target, prior or target))

    def rollback(self, body, expected):
        projected = body.get("previous")
        if not isinstance(projected, dict):
            raise ValueError("No previous extension version is available")
        source = body.get("registry_source")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.authorize(projected, source, db=db)
            receipt = db.execute("SELECT 1 FROM extension_receipts WHERE owner=? AND identity=? AND version=?",
                                 (self.store.owner, projected["id"], projected["version"])).fetchone()
            if not receipt:
                raise ValueError("Rollback requires a previously installed, verified version")
            body["previous"], body["package"] = body["package"], projected
            settings(projected["rules"]["manifest"], body.get("settings", {}))
            body.pop("pending", None)
            db.execute("DELETE FROM extension_deferred WHERE owner=? AND identity=?", (self.store.owner, projected["id"]))
            changed = db.execute("""UPDATE documents SET body=?,revision=revision+1,updated=?
                WHERE owner=? AND collection='integrations' AND identity=? AND revision=?""",
                                 (self.store._encode(body), self.clock(), self.store.owner, projected["id"], expected))
            if not changed.rowcount:
                raise RevisionConflict("Extension changed; refresh and retry")

    def activate_pending(self, cancel=None, *, app_version=None, bridge_version=BRIDGE_VERSION):
        from .. import __version__
        activated = []
        for row in self.store.list("integrations", limit=500):
            pending = row["body"].get("pending")
            if not pending:
                continue
            with self.store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                current = db.execute("""SELECT body,revision FROM documents
                    WHERE owner=? AND collection='integrations' AND identity=?""", (self.store.owner, row["identity"])).fetchone()
                if not current or current["revision"] != row["revision"]:
                    continue
                body = json.loads(current["body"])
                # Portable documents are not proof of local permission review.
                approval = db.execute("SELECT * FROM extension_deferred WHERE owner=? AND identity=?",
                                      (self.store.owner, row["identity"])).fetchone()
                if (not approval or not isinstance(pending, dict)
                        or any(approval[k] != pending.get(k) for k in ("digest", "source", "base_digest"))
                        or pending.get("package", {}).get("id") != row["identity"]):
                    raise ValueError("Deferred extension requires local permission review")
                if hashlib.sha256(canonical(body["package"])).hexdigest() != pending["base_digest"]:
                    raise RevisionConflict("Extension changed before deferred activation")
                artifact = self.authorize(pending["package"], pending["source"], installing=True, db=db)
                if artifact["digest"] != pending["digest"]:
                    raise ValueError("Deferred artifact changed")
                manifest = pending["package"]["rules"]["manifest"]
                if not compatible(manifest, app_version or __version__, bridge_version):
                    raise ValueError("Deferred extension no longer compatible with this app or browser")
                settings(manifest, body.get("settings", {}))
                checkpoint(cancel)
                body.update(previous=body["package"], package=pending["package"], origin="registry",
                            registry_source=pending["source"], installed_at=self.clock())
                body.pop("pending")
                self._receipt(db, row["identity"], body["package"]["version"], artifact, body.get("previous"))
                db.execute("""UPDATE documents SET body=?,revision=revision+1,updated=?
                    WHERE owner=? AND collection='integrations' AND identity=?""",
                           (self.store._encode(body), self.clock(), self.store.owner, row["identity"]))
                activated.append(row["identity"])
        return activated
