"""Opt-in HTTPS smoke test using the desktop client and a disposable trust ledger."""
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from anipresence_sdk.community import STABLE
from anipresence_sdk.trust import verify
from src.core.integrations import IntegrationManager


def expect_rejection(envelope, keys, reason, **options):
    try:
        verify(envelope, keys, **options)
    except ValueError as error:
        if reason not in str(error):
            raise
    else:
        raise AssertionError(f"Expected {reason} rejection")


def check(database):
    source = "community-stable"
    manager = IntegrationManager(database, "smoke")
    root = manager.remote.sources[source]
    assert root["url"] == STABLE
    assert root["download_domains"] == ["stxrqzy.github.io"]
    bundled = {item["id"] for item in manager.active()}
    from src.browser.official import packages
    assert bundled == set(packages()) | {"retrocrush-episodes"}
    first = manager.refresh_registry(source)
    manager = IntegrationManager(database, "smoke")
    second = manager.refresh_registry(source)
    assert second["sequence"] >= first["sequence"] and not second["expired"]
    assert {item["id"] for item in manager.active()} == bundled
    with manager.store.connect() as db:
        envelope = json.loads(db.execute("""SELECT a.envelope FROM extension_authorities a
            JOIN extension_catalogues c ON c.authority=a.digest WHERE c.source=?""", (source,)).fetchone()[0])
    keys = root["keys"]
    verified = verify(envelope, keys)
    payload = verified["payload"]
    assert verified["key_id"] == "anipresence-registry-v1"
    assert payload["expires"] - payload["issued"] == 30 * 86400
    expect_rejection(envelope, keys, "rollback", minimum_sequence=payload["sequence"] + 1)
    expect_rejection(envelope, keys, "expired", now=payload["expires"])
    expect_rejection(envelope, keys, "validity", now=payload["issued"] - 301)
    tampered = dict(envelope, payload=dict(payload, sequence=payload["sequence"] + 1))
    expect_rejection(tampered, keys, "signature")
    return {"url": STABLE, "key": verified["key_id"], "sequence": payload["sequence"],
            "packages": len(payload["packages"]), "bundled": len(bundled),
            "expires": datetime.fromtimestamp(payload["expires"], UTC).isoformat(),
            "payload_sha256": verified["sha256"]}


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        print(json.dumps(check(Path(folder) / "smoke.sqlite3")))
