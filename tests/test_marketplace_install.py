"""External links must end at the same signed, account-bound activation as manual imports."""
import base64
import hashlib
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from anipresence_sdk.community import CREATIVE, PACKAGES, STABLE
from anipresence_sdk.packages import build
from anipresence_sdk.templates import template
from anipresence_sdk.validation import canonical, read_json
from src.core import creative, marketplace as market
from src.core.extension_registry import RegistryStore
from src.core.integrations import IntegrationManager
from src.core.private_store import PrivateStore


@pytest.mark.parametrize("link", [
    "", None, "https://anipresence/install/extension/reanime", "anipresence://install/extension/../abc",
    "anipresence://install/extension/a%2fb", "anipresence://install/extension/reanime?source=evil",
    "anipresence://install/theme/abc\n", "anipresence://install/extension/abc#bad",
    "anipresence://install/layout/abc\" --config \"c:\\test", "anipresence://install/extension/abc\\test",
    "anipresence://install/other/abc", "anipresence://install/theme/"+"a"*65, "anipresence://install/preset/аbc",
])
def test_rejects_noncanonical_links(link):
    with pytest.raises(ValueError):
        market.parse_link(link)


@pytest.mark.parametrize("identity", ["arc-tracker", "spoiler-free"])
def test_retired_presets_are_unavailable_without_network(identity):
    with pytest.raises(ValueError, match="retired"):
        market.resolve(None, "preset", identity)


class Feed:
    def __init__(self, tmp_path):
        self.key = Ed25519PrivateKey.generate()
        self.files = {}
        self.store = PrivateStore(tmp_path/"account.db", "Alice")
        self.now = 200
        self.remote = RegistryStore(self.store, transport=lambda url, *_: self.files[url], clock=lambda: self.now)
        self.remote.sources[market.SOURCE]["keys"] = {"test": self.key.public_key().public_bytes_raw()}
        self.manager = IntegrationManager(self.store.path, "Alice", registry_store=self.remote)

    def publish(self, identity, raw, kind="extension", seq=1, revoke=False, publisher="test-publisher"):
        extension = kind == "extension"
        key = identity if extension else kind+"-"+identity
        path = PACKAGES+key+"-1.0.0."+("apext" if extension else "apcontent")
        self.files[path] = raw
        record = dict(id=key, version="1.0.0", size=len(raw), url=path, publisher=publisher,
                      sha256=hashlib.sha256(raw).hexdigest())
        payload = dict(schema=1, channel="stable", issued=100, expires=300, sequence=seq, packages=[record],
                       revocations=[dict(id=key, version="*", reason="retired")] if revoke else [])
        self.files[STABLE if extension else CREATIVE] = canonical(dict(key_id="test", payload=payload,
            signature=base64.b64encode(self.key.sign(canonical(payload))).decode()))
        return path


def sample():
    files = template("minimal")
    manifest = dict(read_json(files["manifest.json"]), id="fixture-site", version="1.0.0")
    files["manifest.json"] = canonical(manifest)
    return build(files)


@pytest.mark.parametrize("manual", [True, False])
def test_review_is_not_an_install_and_other_profiles_do_not_get_access(tmp_path, manual):
    feed = Feed(tmp_path)
    raw = sample()
    url = feed.publish("fixture-site", raw)
    if manual:
        path = tmp_path/"untrusted-name.apext"
        path.write_bytes(raw)
        del feed.files[url]
        args = market.read_import(path)
    else:
        args = market.parse_link("anipresence://install/extension/fixture-site")
    manager = feed.manager
    review = market.resolve(manager, *args)
    assert review.publisher == "test-publisher" and "anime.detect" in review.permissions()
    assert "fixture-site" not in manager.installed()
    assert market.activate_extension(manager, review) == "Installed"
    assert any(item["id"] == "fixture-site" for item in manager.active())
    assert "fixture-site" not in IntegrationManager(feed.store.path, "Bob").installed()
    with pytest.raises(ValueError, match="changed"):
        market.activate_extension(manager, review)
    again = market.resolve(manager, *args)
    assert market.activate_extension(manager, again) == "Already installed"
    manager.action("fixture-site", "disable")
    disabled = market.resolve(manager, *args)
    assert market.activate_extension(manager, disabled) == "Enabled"


def test_revocation_between_review_and_confirmation_blocks_install(tmp_path):
    feed = Feed(tmp_path)
    raw = sample()
    feed.publish("fixture-site", raw)
    review = market.resolve(feed.manager, "extension", "fixture-site")
    feed.publish("fixture-site", raw, seq=2, revoke=True)
    feed.manager.refresh_registry(market.SOURCE)
    with pytest.raises(ValueError, match="revoked"):
        market.activate_extension(feed.manager, review)
    assert "fixture-site" not in feed.manager.installed()


@pytest.mark.parametrize("kind", ["theme", "layout", "preset"])
def test_creative_files_require_canonical_bytes_and_matching_publisher(tmp_path, kind):
    feed = Feed(tmp_path)
    sample = next(p for p in creative.builtins() if p["kind"] == kind)
    official = creative.encode(sample)
    path = tmp_path/"item.apcontent"
    path.write_bytes(official)
    assert market.resolve(feed.manager, *market.read_import(path)).bundled
    with pytest.raises(ValueError, match="differs"):
        market.resolve(feed.manager, kind, sample["id"], official+b" ")
    package = dict(sample, id="fixture", publisher="test-publisher")
    raw = creative.encode(package)
    feed.publish("fixture", raw, kind)
    review = market.resolve(feed.manager, *market.parse_link("anipresence://install/"+kind+"/fixture"))
    assert review.item == package and not review.bundled
    path.write_bytes(raw)
    assert market.resolve(feed.manager, *market.read_import(path)) == review
    with pytest.raises(ValueError, match="latest signed"):
        market.resolve(feed.manager, kind, "fixture", raw+b"\n")
    feed.publish("fixture", raw, kind, seq=2, publisher="other")
    with pytest.raises(ValueError, match="publisher"):
        market.resolve(feed.manager, kind, "fixture")
    feed.now = 400
    with pytest.raises(ValueError, match="expired"):
        market.resolve(feed.manager, kind, "fixture")


def test_bundled_manage_never_installs_from_file_or_network(tmp_path):
    manager = Feed(tmp_path).manager
    identity = "official-netflix"
    assert market.resolve(manager, "extension", identity).installed
    manager.action(identity, "uninstall")
    with pytest.raises(ValueError, match="Bundled"):
        market.resolve(manager, "extension", identity, sample())
    reviewed = market.resolve(manager, "extension", identity)
    assert reviewed.bundled and not reviewed.installed
    assert market.activate_extension(manager, reviewed) == "Installed"
    assert manager.installed()[identity]["body"]["enabled"]


def test_recalled_creative_content_cannot_be_applied_from_library(tmp_path):
    from src.ui import creative as library
    feed = Feed(tmp_path)
    owner = SimpleNamespace(controller=SimpleNamespace(private_path=feed.store.path, active_anilist_account="Alice"))
    item = dict(next(p for p in creative.builtins() if p["kind"] == "theme"), id="new-theme", publisher="test-publisher")
    raw = creative.encode(item)
    feed.publish(item["id"], raw, "theme")
    reviewed = market.resolve(feed.manager, "theme", item["id"])
    library.install(owner, reviewed.item, reviewed.sha256)
    assert library.installed_package(owner, "theme", item["id"]) == item
    feed.publish(item["id"], raw, "theme", seq=2, revoke=True)
    market.creative_store(feed.remote).refresh(market.CONTENT_SOURCE)
    with pytest.raises(ValueError, match="revoked"):
        library.installed_package(owner, "theme", item["id"])
