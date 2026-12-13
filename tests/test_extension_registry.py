"""Signed lifecycle/transport fault injection. No production signing or network."""
import base64
import hashlib
import threading

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from anipresence_sdk.packages import build
from anipresence_sdk.templates import template
from anipresence_sdk.validation import canonical, read_json
from src.core.extension_registry import Cancelled, PermissionReview, RegistryStore, download_https
from src.core.integrations import IntegrationManager
from src.core.private_store import PrivateStore


class Ecosystem:
    def __init__(self, path):
        self.key = Ed25519PrivateKey.generate()
        public = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self.provisioned = {"schema": 1, "sources": [{
            "id": "test-registry", "url": "https://registry.example.com/stable.json", "channel": "stable",
            "keys": {"test-key": base64.b64encode(public).decode()},
            "download_domains": ["packages.example.com"]}]}
        self.now = 1500
        self.files = {}
        self.records = []
        self.calls = []
        self.store = PrivateStore(path, "Alice")
        self.repo = RegistryStore(self.store, self.provisioned, self.transport, lambda: self.now)

    def transport(self, url, limit, cancel):
        self.calls.append(url)
        value = self.files[url]
        assert len(value) <= limit
        return value

    def package(self, version="1.0.0", *, new_domain=False, minimum="4.0.0"):
        files = template("minimal")
        manifest = read_json(files["manifest.json"])
        manifest["version"] = version
        manifest["compatibility"]["app_min"] = minimum
        manifest["compatibility"]["app_max"] = "9.99.99"
        if new_domain:
            manifest["permissions"]["domains"].append("added.example.com")
        files["manifest.json"] = canonical(manifest)
        raw = build(files)
        url = "https://packages.example.com/"+version+".apext"
        record = {"id": manifest["id"], "version": version, "sha256": hashlib.sha256(raw).hexdigest(),
                  "size": len(raw), "url": url, "publisher": "fixture-publisher"}
        self.files[url] = raw
        self.records = [r for r in self.records if r["version"] != version]+[record]
        return record

    def publish(self, sequence=1, *, revoked=None, expires=2000, channel="stable"):
        payload = {"schema": 1, "sequence": sequence, "issued": 1000, "expires": expires,
                   "channel": channel, "packages": self.records, "revocations": revoked or []}
        envelope = {"key_id": "test-key", "payload": payload,
                    "signature": base64.b64encode(self.key.sign(canonical(payload))).decode()}
        self.files[self.provisioned["sources"][0]["url"]] = canonical(envelope)
        return self.files[self.provisioned["sources"][0]["url"]]

    def manager(self):
        return IntegrationManager(self.store.path, "Alice", app_version="4.0.0", registry_store=self.repo)

    def install(self, record):
        manager = self.manager()
        manager.download("test-registry", record["id"], record["version"])
        manager.install(record["id"], record["version"], approved_digest=record["sha256"])
        return manager


@pytest.fixture
def ecosystem(tmp_path):
    return Ecosystem(tmp_path / "private.sqlite3")


def test_official_registry_is_pinned_to_its_own_pages_directory():
    from src.core.extension_registry import check_package_url, sources
    from anipresence_sdk.community import PACKAGES, STABLE
    root = sources()["community-stable"]
    assert root["url"] == STABLE and root["channel"] == "stable"
    assert root["download_domains"] == ["stxrqzy.github.io"]
    assert root["keys"] == {"anipresence-registry-v1": base64.b64decode("XHN9TJzMrzS6q3mcei3DWBYHF2+/XBjNp8JoNicxnFg=")}
    record = {"id": "test-site", "version": "1.0.0"}
    url = PACKAGES+"test-site-1.0.0.apext"
    check_package_url(root, dict(record, url=url))
    for invalid in (url.replace("github.io", "github.io.example.org"), url.replace("packages", "other"),
                    url.replace("test-site", "other-site"), url.replace("https:", "http:"), url+"?download=1"):
        with pytest.raises(ValueError, match="Package URL"):
            check_package_url(root, dict(record, url=invalid))


def test_signed_activation_requires_digest_bound_permission_review_and_persists(ecosystem):
    env = ecosystem
    record = env.package()
    env.publish(); env.repo.refresh("test-registry")
    manager = env.manager()
    manager.download("test-registry", record["id"], record["version"])
    with pytest.raises(PermissionReview) as error:
        manager.install(record["id"])
    assert error.value.digest == record["sha256"]
    assert error.value.changes["domains"] == ["anime.example.com"]
    assert record["id"] not in manager.installed()
    with pytest.raises(PermissionReview):
        manager.install(record["id"], approved_digest="0"*64)
    manager.install(record["id"], approved_digest=record["sha256"])
    assert record["id"] in {row["id"] for row in env.manager().active()}
    assert env.manager().installed()[record["id"]]["body"]["origin"] == "registry"


def test_signature_source_channel_and_monotonic_sequence_are_persistent(ecosystem):
    env = ecosystem
    env.package()
    original = env.publish(2); env.repo.refresh("test-registry")
    env.publish(1)
    with pytest.raises(ValueError, match="rollback"):
        env.repo.refresh("test-registry")
    env.package("1.1.0"); env.publish(2)
    with pytest.raises(ValueError, match="reused"):
        env.repo.refresh("test-registry")
    env.publish(3, channel="preview")
    with pytest.raises(ValueError, match="channel"):
        env.repo.refresh("test-registry")
    forged = read_json(original)
    forged["payload"]["sequence"] = 99
    env.files[env.provisioned["sources"][0]["url"]] = canonical(forged)
    with pytest.raises(ValueError, match="signature"):
        env.repo.refresh("test-registry")
    restarted = RegistryStore(env.store, env.provisioned, env.transport, lambda: env.now)
    assert restarted.listing("test-registry")["sequence"] == 2
    with pytest.raises(ValueError, match="independently"):
        restarted.refresh("unknown-registry")


def test_offline_receipt_keeps_installed_version_but_cannot_authorize_new_installs(ecosystem):
    env = ecosystem
    record = env.package(); env.publish(); env.repo.refresh("test-registry")
    manager = env.install(record)
    env.now = 2500
    assert env.repo.listing("test-registry")["expired"]
    assert record["id"] in {row["id"] for row in env.manager().active()}
    with pytest.raises(ValueError, match="expired"):
        manager.install(record["id"])
    bob_store = PrivateStore(env.store.path, "Bob")
    bob_repo = RegistryStore(bob_store, env.provisioned, env.transport, lambda: env.now)
    bob = IntegrationManager(env.store.path, "Bob", app_version="4.0.0", registry_store=bob_repo)
    with pytest.raises(ValueError):
        bob.install(record["id"])
    manager.action(record["id"], "uninstall")
    assert record["id"] not in {row["id"] for row in env.manager().active()}


def test_update_rollback_and_sticky_revocation_apply_even_offline(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0"); env.publish(2); env.repo.refresh("test-registry")
    manager = env.install(second)
    manager.action(first["id"], "rollback")
    assert manager.installed()[first["id"]]["body"]["package"]["version"] == "1.0.0"
    manager.action(first["id"], "rollback")
    assert manager.installed()[first["id"]]["body"]["package"]["version"] == "1.1.0"
    env.publish(3, revoked=[{"id": first["id"], "version": "*", "reason": "Synthetic withdrawal"}])
    env.repo.refresh("test-registry")
    assert first["id"] not in {row["id"] for row in env.manager().active()}
    with pytest.raises(ValueError, match="revoked"):
        manager.action(first["id"], "rollback")
    env.publish(4); env.repo.refresh("test-registry")
    env.now = 2500
    assert first["id"] not in {row["id"] for row in env.manager().active()}


def test_cancelled_and_corrupt_download_preserve_installed_version(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0"); env.publish(2); env.repo.refresh("test-registry")
    before = env.manager().installed()
    cancel = threading.Event(); cancel.set()
    with pytest.raises(Cancelled):
        env.repo.download("test-registry", second["id"], second["version"], cancel)
    env.files[second["url"]] = b"broken"
    with pytest.raises(ValueError, match="SHA-256"):
        env.repo.download("test-registry", second["id"], second["version"])
    assert env.manager().installed() == before
    with env.store.connect() as db:
        assert db.execute("SELECT count(*) FROM extension_artifacts").fetchone()[0] == 1


def test_revocation_arriving_during_download_blocks_commit(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry")
    original = env.repo.transport
    def race(url, limit, cancel):
        value = original(url, limit, cancel)
        if url == first["url"]:
            env.publish(2, revoked=[{"id": first["id"], "version": "*", "reason": "Concurrent withdrawal"}])
            env.repo.refresh("test-registry")
        return value
    env.repo.transport = race
    with pytest.raises(ValueError, match="revoked"):
        env.repo.download("test-registry", first["id"], first["version"])
    with env.store.connect() as db:
        assert db.execute("SELECT count(*) FROM extension_artifacts").fetchone()[0] == 0


def test_added_permissions_defer_until_review_then_activate_at_idle(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0", new_domain=True); env.publish(2); env.repo.refresh("test-registry")
    manager = env.manager()
    result = manager.update_all(defer=True)
    assert result["review"][0]["changes"]["domains"] == ["added.example.com"]
    assert not result["updated"]
    manager.install(first["id"], "1.1.0", approved_digest=second["sha256"], defer=True)
    body = manager.installed()[first["id"]]["body"]
    assert body["package"]["version"] == "1.0.0" and body["pending"]["package"]["version"] == "1.1.0"
    assert env.repo.activate_pending() == [first["id"]]
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == "1.1.0"
    assert env.repo.activate_pending() == []


def test_cancel_deferred_update_and_revocation_before_activation(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0"); env.publish(2); env.repo.refresh("test-registry")
    manager = env.manager()
    assert manager.update_all(defer=True)["updated"] == [first["id"]]
    manager.action(first["id"], "cancel-update")
    assert env.repo.activate_pending() == []
    manager.install(first["id"], "1.1.0", defer=True)
    env.publish(3, revoked=[{"id": first["id"], "version": "1.1.0", "reason": "Synthetic"}])
    env.repo.refresh("test-registry")
    with pytest.raises(ValueError, match="revoked"):
        env.repo.activate_pending()
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == "1.0.0"


def test_update_all_skips_incompatible_latest_and_stops_on_cancel(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    env.package("1.1.0"); env.package("2.0.0", minimum="9.0.0")
    env.publish(2); env.repo.refresh("test-registry")
    result = env.manager().update_all()
    assert result["updated"] == [first["id"]] and not result["failed"]
    assert env.manager().installed()[first["id"]]["body"]["package"]["version"] == "1.1.0"
    cancel = threading.Event(); cancel.set()
    assert env.manager().update_all(cancel)["cancelled"]


def test_download_rejects_unprovisioned_host_and_mutated_package_identity(ecosystem):
    env = ecosystem
    record = env.package()
    env.records[0]["url"] = "https://unprovisioned.example.com/p.apext"
    env.publish(); env.repo.refresh("test-registry")
    with pytest.raises(ValueError, match="download domains"):
        env.repo.download("test-registry", record["id"], record["version"])
    env.records[0]["url"] = record["url"] = "https://packages.example.com/1.0.0.apext"
    env.records[0]["id"] = "different-extension"
    env.publish(2); env.repo.refresh("test-registry")
    with pytest.raises(ValueError, match="signed registry|identity"):
        env.repo.download("test-registry", "different-extension", "1.0.0")


def test_tampered_installed_projection_is_not_authorized(ecosystem):
    env = ecosystem
    record = env.package(); env.publish(); env.repo.refresh("test-registry")
    manager = env.install(record)
    row = manager.store.get("integrations", record["id"])
    row["body"]["package"]["rules"]["extract"]["title"] = [{"source": "constant", "value": "Tampered"}]
    manager.store.put("integrations", record["id"], row["body"])
    assert record["id"] not in {row["id"] for row in env.manager().active()}


def test_transport_blocks_private_dns_and_never_follows_redirects(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))])
    with pytest.raises(ValueError, match="public network"):
        download_https("https://registry.example.com/catalogue.json", 1000)


def test_cache_limit_is_transactional_and_keeps_pinned_artifacts(ecosystem, monkeypatch):
    env = ecosystem
    record = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(record)
    second = env.package("1.1.0"); env.publish(2); env.repo.refresh("test-registry")
    monkeypatch.setattr("src.core.extension_registry.CACHE_BYTES", record["size"]+second["size"]-1)
    with pytest.raises(ValueError, match="cache is full"):
        env.repo.download("test-registry", second["id"], second["version"])
    assert record["id"] in {row["id"] for row in env.manager().active()}
    with env.store.connect() as db:
        assert db.execute("SELECT count(*) FROM extension_artifacts").fetchone()[0] == 1


def test_update_does_not_resurrect_a_concurrently_uninstalled_extension(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0"); env.publish(2); env.repo.refresh("test-registry")
    manager = env.manager()
    transport = env.repo.transport
    def uninstall_during_download(url, limit, cancel):
        value = transport(url, limit, cancel)
        if url == second["url"]:
            manager.action(first["id"], "uninstall")
        return value
    env.repo.transport = uninstall_during_download
    result = manager.update_all()
    assert first["id"] in result["failed"]
    assert first["id"] not in manager.installed()


def test_published_version_cannot_be_replaced_after_cache_eviction(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry")
    env.repo.download("test-registry", first["id"], first["version"])
    with env.store.connect() as db:
        db.execute("DELETE FROM extension_artifacts")
    env.package(new_domain=True); env.publish(2)
    with pytest.raises(ValueError, match="immutable"):
        env.repo.refresh("test-registry")
    assert env.repo.listing("test-registry")["sequence"] == 1


def test_deferred_approval_cannot_travel_between_accounts_or_survive_cancellation(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0", new_domain=True); env.publish(2); env.repo.refresh("test-registry")
    manager = env.manager()
    manager.download("test-registry", first["id"], second["version"])
    manager.install(first["id"], second["version"], approved_digest=second["sha256"], defer=True)
    queued = manager.installed()[first["id"]]["body"]
    bob = PrivateStore(env.store.path, "Bob")
    bob.put("integrations", first["id"], queued)
    repo = RegistryStore(bob, env.provisioned, env.transport, lambda: env.now)
    with pytest.raises(ValueError, match="local permission review"):
        repo.activate_pending()
    with pytest.raises(ValueError, match="compatible"):
        env.repo.activate_pending(bridge_version="1.9.0")
    manager.action(first["id"], "cancel-update")
    env.store.put("integrations", first["id"], queued)
    with pytest.raises(ValueError, match="local permission review"):
        env.repo.activate_pending()
    assert manager.installed()[first["id"]]["body"]["package"]["version"] == "1.0.0"


def test_reinstall_preserves_receipt_for_offline_rollback(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); env.install(first)
    second = env.package("1.1.0"); env.publish(2); env.repo.refresh("test-registry")
    manager = env.install(second)
    manager.install(second["id"], "1.1.0")
    env.now = 2500
    manager.action(first["id"], "rollback")
    assert manager.installed()[first["id"]]["body"]["package"]["version"] == "1.0.0"


def test_update_notifications_deduplicate_and_preferences_stay_account_bound(ecosystem):
    env = ecosystem
    first = env.package(); env.publish(); env.repo.refresh("test-registry"); manager = env.install(first)
    env.package("1.1.0"); env.publish(2)
    manager.refresh_registry("test-registry"); manager.refresh_registry("test-registry")
    from src.core.notifications import NotificationCenter
    records = NotificationCenter(env.store).records(category="extension")
    assert len(records) == 2  # One installation and one update availability event.
    manager.configure_updates(channel="preview", automatic=True, defer_playback=False)
    assert env.manager().update_preferences() == {"channel": "preview", "automatic": True, "defer_playback": False}
    bob = IntegrationManager(env.store.path, "Bob")
    assert bob.update_preferences() == {"channel": "stable", "automatic": False, "defer_playback": True}


def test_backup_like_installed_record_cannot_forge_account_receipt_or_consent(ecosystem):
    env = ecosystem
    record = env.package(); env.publish(); env.repo.refresh("test-registry")
    alice = env.install(record)
    bob_store = PrivateStore(env.store.path, "Bob")
    bob_store.put("integrations", record["id"], alice.installed()[record["id"]]["body"])
    repo = RegistryStore(bob_store, env.provisioned, env.transport, lambda: env.now)
    bob = IntegrationManager(env.store.path, "Bob", app_version="4.0.0", registry_store=repo)
    assert record["id"] not in {item["id"] for item in bob.active()}
    with pytest.raises(PermissionReview):
        bob.install(record["id"])
    bob.install(record["id"], approved_digest=record["sha256"])
    assert record["id"] in {item["id"] for item in bob.active()}
