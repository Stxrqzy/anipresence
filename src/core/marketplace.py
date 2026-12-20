"""Resolve untrusted item names using application-owned and signed catalogues.

The website is a discovery surface, not an installation authority. No URL,
permission, version or publisher supplied by the browser is trusted.
"""
from dataclasses import dataclass
from hashlib import sha256
import re

from anipresence_sdk.community import CREATIVE
from anipresence_sdk.packages import MAX_ARCHIVE, read_package
from anipresence_sdk.trust import authorize_package
from anipresence_sdk.validation import version
from .extension_registry import RegistryStore, check_package_url, checkpoint
from .integrations import digest, registry

SOURCE = "community-stable"
CONTENT_SOURCE = "creative-stable"
URI = re.compile(r"anipresence://install/(extension|theme|preset|layout)/([a-z][a-z0-9-]{2,63})")


def parse_link(value):
    match = URI.fullmatch(value) if isinstance(value, str) and len(value) <= 128 else None
    if not match:
        raise ValueError("Invalid Marketplace link. Open the item again from the Marketplace.")
    return match.groups()


def read_import(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_ARCHIVE+1)
    if not raw or len(raw) > MAX_ARCHIVE:
        raise ValueError("Empty package or package larger than the registry limit (4 MB).")
    if path.suffix.lower() == ".apext":
        item = read_package(raw)["manifest"]
        return "extension", item["id"], raw
    if path.suffix.lower() == ".apcontent":
        from .creative import decode
        item = decode(raw)
        return item["kind"], item["id"], raw
    raise ValueError("Choose a Marketplace .apext or .apcontent package.")


def creative_store(remote):
    """Share the existing monotonic ledger, pinned key and sticky revocations.

    Keep the creative feed in a separate namespace so legacy clients never
    mistake a theme for a detector. It cannot supply its own signing key.
    """
    store = RegistryStore(remote.store, transport=remote.transport, clock=remote.clock)
    store.sources = {CONTENT_SOURCE: dict(remote.sources[SOURCE], id=CONTENT_SOURCE, url=CREATIVE)}
    return store


def latest(remote, source, identity, raw=None):
    with remote.store.connect() as db:
        current = remote._current(db, source)
        records = [r for r in current["payload"]["packages"] if r["id"] == identity]
        if not records:
            raise ValueError("This item is unavailable in the trusted registry. Check for a desktop update.")
        record = max(records, key=lambda r: version(r["version"]))
        remote._revoked(db, source, identity, record["version"])
        check_package_url(remote.sources[source], record)
        if raw is not None and (len(raw) != record["size"] or sha256(raw).hexdigest() != record["sha256"]):
            raise ValueError("The file does not match the latest signed version. Download it again.")
        return record


def verify_creative(raw, record, verified):
    from .creative import decode, encode
    authorize_package(verified, {"manifest": record, "sha256": sha256(raw).hexdigest(), "size": len(raw)})
    item = decode(raw)
    if encode(item) != raw:
        raise ValueError("Creative packages must use canonical encoding.")
    if (record["id"] != item["kind"]+"-"+item["id"] or item["version"] != record["version"]
            or item["publisher"] != record["publisher"]):
        raise ValueError("Package identity or publisher differs from its signed listing.")
    return item


@dataclass(frozen=True)
class Review:
    kind: str
    item: dict
    publisher: str
    sha256: str
    bundled: bool
    revision: int = 0
    installed: bool = False
    enabled: bool = False

    def permissions(self):
        if self.kind != "extension":
            return {"theme": "Appearance and embedded artwork", "preset": "Rich Presence formatting and buttons",
                    "layout": "Dashboard sections and display preferences"}[self.kind]
        if self.bundled:
            from ..ui.extension_catalogue import domains
            return "Bundled detector · "+", ".join(domains(self.item))
        p = self.item["rules"]["manifest"]["permissions"]
        lines = ["Sites: "+", ".join(p["domains"]), "Access: "+", ".join(p["capabilities"])]
        if p.get("embedded_domains"):
            lines.append("Embedded players: "+", ".join(p["embedded_domains"]))
        return "\n".join(lines)


def resolve(manager, kind, identity, raw=None, cancel=None):
    parse_link(f"anipresence://install/{kind}/{identity}")
    checkpoint(cancel)
    if kind != "extension":
        from .creative import RETIRED_PRESETS, builtins, encode
        if kind == "preset" and identity in RETIRED_PRESETS:
            raise ValueError("This preset was retired. Choose Quiet Mode in the presence designer.")
        item = next((i for i in builtins() if (i["kind"], i["id"]) == (kind, identity)), None)
        if item:
            data = encode(item)
            if raw is not None and data != raw:
                raise ValueError("File differs from the official preset. Update AniPresence first.")
            return Review(kind, item, item["publisher"], sha256(data).hexdigest(), True)
        remote = creative_store(manager.remote)
        verified = remote.refresh(CONTENT_SOURCE, cancel)
        record = latest(remote, CONTENT_SOURCE, kind+"-"+identity, raw)
        if raw is None:
            raw = remote.transport(record["url"], record["size"], cancel)
        item = verify_creative(raw, record, verified)
        return Review(kind, item, record["publisher"], record["sha256"], False)

    local = [r for (key, _), r in registry().items() if key == identity and r.get("official")]
    if local:
        if raw is not None:
            raise ValueError("Bundled detectors cannot be replaced by imported files.")
        record = max(local, key=lambda r: version(r["package"]["version"]))
        checksum, publisher = record["digest"], "stxrqzy"
    else:
        manager.refresh_registry(SOURCE, cancel)
        signed = latest(manager.remote, SOURCE, identity, raw)
        record = manager.download(SOURCE, identity, signed["version"], cancel, supplied=raw)
        checksum, publisher = signed["sha256"], signed["publisher"]
        if checksum != record["package_sha256"] or publisher != record["publisher"]:
            raise ValueError("Registry changed while preparing the installation. Please try again.")
    item = manager.trusted(record["package"])
    old = manager.store.get("integrations", identity)
    body = old["body"] if old else {}
    if body.get("origin") == "development":
        raise ValueError("A local project already uses this ID. Manage it in Extensions first.")
    if old and version(body["package"]["version"]) > version(item["version"]):
        raise ValueError("A newer version is installed. Use Extensions for rollback.")
    installed = body.get("package") == item
    if installed and not local:
        try:
            manager.remote.authorize(item, SOURCE, require_receipt=True)
        except ValueError:
            installed = False
    return Review(kind, item, publisher, checksum, bool(local), old["revision"] if old else 0,
                  installed, bool(body.get("enabled")))


def activate_extension(manager, review, *, defer=False, cancel=None):
    """Called only after explicit review; recheck the exact account revision and digest."""
    checkpoint(cancel)
    item = review.item
    key = item["id"], item["version"]
    current = manager.catalogue.get(key)
    if not review.bundled and (not current or current.get("source") != SOURCE):
        raise ValueError("Extension trust source changed.")
    if not current or current["package"] != item:
        raise ValueError("Extension changed since review. Open it again.")
    if review.bundled:
        if not current.get("official") or digest(item) != review.sha256:
            raise ValueError("The bundled extension was modified.")
    else:
        signed = latest(manager.remote, SOURCE, item["id"])
        if (signed["sha256"], signed["publisher"]) != (review.sha256, review.publisher):
            raise ValueError("The signed package changed. Review the new version first.")
    if review.installed:
        if review.enabled:
            return "Already installed"
        manager.action(item["id"], "enable", expected_revision=review.revision)
        return "Enabled"
    result = manager.install(*key, approved_digest=review.sha256, expected_revision=review.revision,
                             defer=defer and review.revision > 0, cancel=cancel)
    return "Update queued until playback ends" if result and result.get("deferred") else "Installed"
