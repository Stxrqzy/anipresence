"""Ed25519 verification with independently supplied trust roots.

Neither package manifests nor registry payloads can add a trusted public key.
Network transport and persistent highest-sequence state belong to the manager.
"""
import base64
import hashlib
import re
import time
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .packages import MAX_ARCHIVE
from .validation import ValidationError, canonical, domain, read_json, version

MAX_REGISTRY = 2_000_000
ID = re.compile(r"[a-z][a-z0-9-]{2,63}\Z")
SHA256 = re.compile(r"[a-f0-9]{64}\Z")


def _https(value):
    try:
        url = urlsplit(value)
        if (not isinstance(value, str) or len(value) > 2000 or url.scheme != "https"
                or not url.hostname or url.username or url.password or url.port not in (None, 443)
                or url.fragment or url.query):
            raise ValidationError("Registry URLs require public HTTPS without credentials/query/fragment")
        domain(url.hostname)
    except (ValueError, TypeError) as exc:
        raise ValidationError("Invalid registry URL") from exc
    return value


def _integer(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def verify(envelope, keys, *, minimum_sequence=0, now=None, allow_expired=False):
    """Verify a registry. Expired cache is display-only, never install authority."""
    if isinstance(envelope, bytes):
        envelope = read_json(envelope, MAX_REGISTRY)
    if not isinstance(envelope, dict) or set(envelope) != {"key_id", "payload", "signature"}:
        raise ValidationError("Invalid signed registry envelope")
    try:
        if len(canonical(envelope)) > MAX_REGISTRY:
            raise ValidationError("Registry exceeds the resource limit")
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValidationError("Invalid or oversized registry data") from exc
    key_id = envelope["key_id"]
    if not isinstance(key_id, str) or key_id not in keys:
        raise ValidationError("Registry signing key is not independently trusted")
    try:
        public = keys[key_id]
        signature = base64.b64decode(envelope["signature"], validate=True)
        Ed25519PublicKey.from_public_bytes(public).verify(signature, canonical(envelope["payload"]))
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise ValidationError("Registry signature verification failed") from exc
    payload = envelope["payload"]
    if not isinstance(payload, dict) or set(payload) != {
            "schema", "sequence", "issued", "expires", "channel", "packages", "revocations"} or type(payload["schema"]) is not int or payload["schema"] != 1:
        raise ValidationError("Unsupported registry payload schema")
    now = int(time.time()) if now is None else now
    if not _integer(payload["sequence"], max(1, minimum_sequence), 2**53-1):
        raise ValidationError("Registry rollback or invalid sequence")
    if (not _integer(payload["issued"], 0, int(now)+300)
            or not _integer(payload["expires"], payload["issued"]+1, payload["issued"]+366*86400)):
        raise ValidationError("Invalid registry validity interval")
    expired = payload["expires"] <= now
    if expired and not allow_expired:
        raise ValidationError("Registry is expired")
    if payload["channel"] not in {"stable", "preview"}:
        raise ValidationError("Unsupported registry channel")
    if not isinstance(payload["packages"], list) or len(payload["packages"]) > 2000:
        raise ValidationError("Registry has too many packages")
    seen = set()
    for record in payload["packages"]:
        if not isinstance(record, dict) or set(record) != {
                "id", "version", "sha256", "size", "url", "publisher"}:
            raise ValidationError("Invalid registry package record")
        if not isinstance(record["id"], str) or not ID.fullmatch(record["id"]):
            raise ValidationError("Invalid registry extension ID")
        version(record["version"])
        if not isinstance(record["sha256"], str) or not SHA256.fullmatch(record["sha256"]):
            raise ValidationError("Invalid registry package digest")
        if not _integer(record["size"], 1, MAX_ARCHIVE):
            raise ValidationError("Invalid registry package size")
        if not isinstance(record["publisher"], str) or not ID.fullmatch(record["publisher"]):
            raise ValidationError("Invalid publisher identity")
        _https(record["url"])
        identity = record["id"], record["version"]
        if identity in seen:
            raise ValidationError("Duplicate registry package version")
        seen.add(identity)
    if not isinstance(payload["revocations"], list) or len(payload["revocations"]) > 2000:
        raise ValidationError("Invalid registry revocations")
    revoked = set()
    for item in payload["revocations"]:
        if (not isinstance(item, dict) or set(item) != {"id", "version", "reason"}
                or not isinstance(item["id"], str) or not ID.fullmatch(item["id"])
                or not isinstance(item["reason"], str) or not 1 <= len(item["reason"]) <= 1000):
            raise ValidationError("Invalid revocation")
        if item["version"] != "*":
            version(item["version"])
        revoked.add((item["id"], item["version"]))
    return {"payload": payload, "key_id": key_id, "expired": expired,
            "sha256": hashlib.sha256(canonical(payload)).hexdigest(),
            "revoked": revoked}


def authorize_package(verified, package):
    if verified["expired"]:
        raise ValidationError("Expired offline catalogues cannot authorize installs or updates")
    manifest = package["manifest"]
    identity = manifest["id"], manifest["version"]
    if identity in verified["revoked"] or (identity[0], "*") in verified["revoked"]:
        raise ValidationError("This extension version is revoked")
    record = next((item for item in verified["payload"]["packages"]
                   if (item["id"], item["version"]) == identity), None)
    if not record or record["sha256"] != package["sha256"] or record["size"] != package["size"]:
        raise ValidationError("Package does not match the independently signed registry")
    return dict(record)
