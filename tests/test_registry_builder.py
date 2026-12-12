import base64
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, PrivateFormat, NoEncryption

from anipresence_sdk.packages import read_package
from anipresence_sdk.registry import build_registry, sign_payload
from anipresence_sdk.templates import create
from anipresence_sdk.trust import authorize_package, verify
from anipresence_sdk.validation import read_json


def inputs(tmp_path):
    root = tmp_path / "extensions"
    root.mkdir()
    create(root / "example-anime")
    publishers = {"schema": 1, "publishers": {"example-anime": "example-publisher"}}
    return root, publishers


def test_registry_rebuild_is_deterministic_and_signature_authorizes_exact_bytes(tmp_path):
    root, publishers = inputs(tmp_path)
    for name in ("one", "two"):
        build_registry(root, publishers, "https://registry.example.com/packages/", tmp_path / name,
                       sequence=10, issued=1000, expires=2000)
    first, second = tmp_path / "one", tmp_path / "two"
    assert {p.name: p.read_bytes() for p in first.iterdir()} == {p.name: p.read_bytes() for p in second.iterdir()}
    payload = read_json((first / "payload.json").read_bytes())
    key = Ed25519PrivateKey.generate()
    signed = sign_payload(payload, "maintainer-key", key, now=1500)
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    verified = verify(signed, {"maintainer-key": public}, now=1500)
    package = read_package((first / "example-anime-1.0.0.apext").read_bytes())
    assert authorize_package(verified, package)["publisher"] == "example-publisher"
    assert read_json((first / "evidence.json").read_bytes())["packages"][0]["fixtures"] == 2


def test_registry_rejects_failed_fixtures_and_does_not_leave_partial_output(tmp_path):
    root, publishers = inputs(tmp_path)
    path = root / "example-anime/fixtures/example.json"
    body = read_json(path.read_bytes()); body["expected"]["title"] = "Wrong"
    path.write_text(json.dumps(body))
    with pytest.raises(ValueError, match="fixtures"):
        build_registry(root, publishers, "https://registry.example.com/", tmp_path / "out", sequence=1)
    assert not (tmp_path / "out").exists()
    assert not list(tmp_path.glob(".registry-stage-*"))


def test_publisher_mapping_and_identity_are_maintainer_owned(tmp_path):
    root, publishers = inputs(tmp_path)
    publishers["publishers"] = {}
    with pytest.raises(ValueError, match="publisher"):
        build_registry(root, publishers, "https://registry.example.com/", tmp_path / "out", sequence=1)
    publishers["publishers"] = {"../escape": "publisher"}
    with pytest.raises(ValueError, match="identity"):
        build_registry(root, publishers, "https://registry.example.com/", tmp_path / "out", sequence=1)


def test_signing_cli_does_not_print_secret_and_requires_protected_environment(tmp_path):
    root, publishers = inputs(tmp_path)
    build_registry(root, publishers, "https://registry.example.com/", tmp_path / "out", sequence=1)
    command = [sys.executable, "-m", "anipresence_sdk.registry", "sign", str(tmp_path / "out/payload.json"),
               "--key-id", "maintainer-key", "--output", str(tmp_path / "signed.json")]
    env = dict(os.environ)
    env.pop("ANIPRESENCE_REGISTRY_SIGNING_KEY", None)
    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 1 and not (tmp_path / "signed.json").exists()
    key = Ed25519PrivateKey.generate()
    secret = base64.b64encode(key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())).decode()
    result = subprocess.run(command, env=dict(env, ANIPRESENCE_REGISTRY_SIGNING_KEY=secret),
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and json.loads(result.stdout)["signed"]
    assert secret not in result.stdout+result.stderr+(tmp_path / "signed.json").read_text()


def test_scaffold_separates_pr_data_validation_from_protected_signing():
    root = Path(__file__).parents[1] / "community/anipresence-extensions/.github/workflows"
    validate = (root / "validate.yml").read_text()
    signing = (root / "sign.yml").read_text()
    assert "secrets." not in validate and "pull_request_target" not in validate
    assert "contents: read" in validate and "-I -m anipresence_sdk.registry" in validate
    assert "pull_request:" not in signing and "environment: extension-signing" in signing
    assert "merge-base --is-ancestor" in signing and "download-artifact" not in signing
    assert "secrets.ANIPRESENCE_REGISTRY_SIGNING_KEY" in signing
    import re
    for source in (validate, signing):
        for reference in re.findall(r"uses: ([^\s]+)", source):
            assert re.search(r"@[a-f0-9]{40}$", reference)
