import base64
import copy
import hashlib
import io
import json
import stat
import subprocess
import sys
import zipfile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from anipresence_sdk.packages import build, extract_verified, read_package
from anipresence_sdk.runtime import Runtime, collect_fixture
from anipresence_sdk.templates import TEMPLATES, create, template
from anipresence_sdk.testing import run
from anipresence_sdk.trust import authorize_package, verify
from anipresence_sdk.validation import ValidationError, canonical, compatible, permission_changes, read_json, validate


def source(name="minimal"):
    files = template(name)
    return read_json(files["manifest.json"]), read_json(files["rules.json"])


@pytest.mark.parametrize("name", TEMPLATES)
def test_all_templates_validate_extract_and_package_deterministically(name, tmp_path):
    files = template(name)
    assert run(files)["passed"]
    assert build(files) == build(copy.deepcopy(files))
    package = read_package(build(files))
    assert package["files"] == files
    folder = extract_verified(package, tmp_path)
    assert (folder / "manifest.json").read_bytes() == files["manifest.json"]
    assert run(package["files"])["count"] == 2


def test_decimal_special_episode_and_ordered_spa_fallbacks():
    manifest, rules = source("spa")
    runtime = Runtime(manifest, rules)
    url = "https://anime.example.com/watch/one?ep=99"
    context = collect_fixture(runtime, url, '<title>Stale Episode 98</title><h1>Current Anime</h1>'
                              '<div data-episode-number="OVA 2" aria-current="true"></div>')
    assert runtime.evaluate(context)["episode"] == "OVA 2"
    context["selectors"].pop('[data-episode-number][aria-current="true"]')
    assert runtime.evaluate(context)["episode"] == "99"
    context["url"] += "&ep=100"
    assert "episode" not in runtime.evaluate(context)


def test_metadata_permissions_scope_embedded_and_multiple_players():
    manifest, rules = source("advanced")
    runtime = Runtime(manifest, rules)
    context = {"url": "https://anime.example.com/watch/1?anilist=12", "metadata": {
        "partOfSeries": {"name": "One"}, "episodeNumber": "1.50"},
        "players": [
            {"frame_url": "https://evil.example.com/embed", "position": 1, "duration": 9000, "paused": False},
            {"frame_url": "https://player.example.com/embed", "position": 60, "duration": 1500, "paused": True},
            {"frame_url": "https://player.example.com/embed", "position": 10, "duration": 1000, "paused": False, "id": "main"}]}
    result = runtime.evaluate(context)
    assert result["anilist_id"] == 12 and result["episode"] == "1.50"
    assert result["player"]["id"] == "main"
    assert "?" not in result["source_url"]
    for url in ("https://anime.example.com.evil.com/watch/1", "https://anime.example.com@evil.com/watch/1",
                "file:///watch/1", "http://127.0.0.1/watch/1", "https://anime.example.com:2222/watch/1"):
        assert runtime.evaluate(dict(context, url=url)) is None
    manifest["permissions"]["capabilities"].remove("metadata.read")
    with pytest.raises(ValidationError, match="metadata.read"):
        validate(manifest, rules)


@pytest.mark.parametrize("update", [
    {"script": "import os"},
    {"permissions": {"domains": ["*.example.com"], "capabilities": ["anime.detect"]}},
    {"permissions": {"domains": ["localhost"], "capabilities": ["anime.detect"]}},
    {"permissions": {"domains": ["127.0.0.1"], "capabilities": ["anime.detect"]}},
    {"permissions": {"domains": ["anime.example.com"], "capabilities": ["shell"]}},
    {"homepage": "https://user:secret@example.com"},
    {"rules": "../rules.json"},
    {"id": "../../escape"},
])
def test_manifest_security_rejects_unrestricted_capabilities_and_paths(update):
    manifest, rules = source()
    manifest.update(update)
    with pytest.raises(ValidationError):
        validate(manifest, rules)


@pytest.mark.parametrize("extractor", [
    {"source": "eval", "value": "alert(1)"},
    {"source": "selector", "key": 'input[type="password"]'},
    {"source": "selector", "key": "h1:has(script)"},
    {"source": "selector", "key": "[data-access-token]"},
    {"source": "metadata", "key": "__proto__.token"},
    {"source": "title", "key": "unused"},
    {"source": "query"},
    {"source": "title", "transforms": [{"op": "regex", "pattern": r"(?R)"}]},
    {"source": "title", "transforms": [{"op": "regex", "pattern": r"(x{4096}){4096}"}]},
    {"source": "title", "transforms": [{"op": "regex", "pattern": r"(a)", "group": 2}]},
])
def test_rules_reject_unsafe_or_ambiguous_extraction(extractor):
    manifest, rules = source("advanced")
    manifest["permissions"]["capabilities"].append("document.read")
    rules["title"] = [extractor]
    with pytest.raises(ValidationError):
        validate(manifest, rules)


def test_regex_deadline_blocks_catastrophic_backtracking():
    manifest, rules = source()
    rules["title"] = [{"source": "title", "transforms": [{"op": "regex", "pattern": "(a+)+$"}]}]
    runtime = Runtime(manifest, rules)
    with pytest.raises(ValidationError, match="time budget"):
        runtime.evaluate({"url": "https://anime.example.com/watch/1", "title": "a"*4000+"!"})


def test_fixture_export_filters_form_contents_and_undeclared_metadata():
    manifest, rules = source("advanced")
    manifest["permissions"]["capabilities"].append("document.read")
    rules["title"].insert(0, {"source": "selector", "key": "main"})
    runtime = Runtime(manifest, rules)
    context = collect_fixture(runtime, "https://anime.example.com/watch/1", """<main>
      <form>Private credential <input value="secret"></form><h1>Public anime</h1></main>
      <script type="application/ld+json">{"partOfSeries":{"name":"Series"},"token":"private-token"}</script>""")
    raw = json.dumps(context)
    assert "private-token" not in raw and "Private credential" not in raw and "secret" not in raw
    assert context["metadata"] == {"partOfSeries": {"name": "Series"}}


def malicious_archive(name, raw=b"x", mode=stat.S_IFREG | 0o644):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for filename, value in template("minimal").items():
            archive.writestr(filename, value)
        info = zipfile.ZipInfo(name)
        info.external_attr = mode << 16
        info.create_system = 3
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, raw)
    return output.getvalue()


@pytest.mark.parametrize("name", ["../escape", "/absolute", "C:/outside", "fixtures\\escape.json",
                                 "manifest.json:stream", "main.py", "MANIFEST.JSON", "fixtures/../../escape.json"])
def test_archive_paths_and_code_are_rejected(name):
    with pytest.raises(ValidationError):
        read_package(malicious_archive(name))


def test_archive_symlink_bomb_duplicate_and_digest_checks():
    with pytest.raises(ValidationError, match="Unsafe"):
        read_package(malicious_archive("fixtures/link.json", b"manifest.json", stat.S_IFLNK | 0o777))
    with pytest.raises(ValidationError, match="expansion"):
        read_package(malicious_archive("fixtures/bomb.json", b" "*500000))
    with pytest.warns(UserWarning, match="Duplicate"):
        duplicate = malicious_archive("manifest.json", b"{}")
    with pytest.raises(ValidationError, match="duplicate"):
        read_package(duplicate)
    with pytest.raises(ValidationError, match="SHA-256"):
        read_package(build(template("minimal")), "0"*64)


def signed_registry(package, *, sequence=1, issued=1000, expires=2000, revocations=None):
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    manifest = package["manifest"]
    payload = {"schema": 1, "sequence": sequence, "issued": issued, "expires": expires, "channel": "stable",
               "packages": [{"id": manifest["id"], "version": manifest["version"],
                             "sha256": package["sha256"], "size": package["size"],
                             "url": "https://registry.example.com/example.apext", "publisher": "example-publisher"}],
               "revocations": revocations or []}
    envelope = {"key_id": "test-key", "payload": payload,
                "signature": base64.b64encode(key.sign(canonical(payload))).decode()}
    return envelope, {"test-key": public}


def test_registry_requires_independent_key_and_binds_exact_package_bytes():
    package = read_package(build(template("minimal")))
    envelope, keys = signed_registry(package)
    verified = verify(envelope, keys, now=1500)
    assert authorize_package(verified, package)["publisher"] == "example-publisher"
    with pytest.raises(ValidationError, match="independently trusted"):
        verify(envelope, {}, now=1500)
    altered = copy.deepcopy(envelope)
    altered["payload"]["packages"][0]["url"] = "https://attacker.example.com/payload.apext"
    with pytest.raises(ValidationError, match="signature"):
        verify(altered, keys, now=1500)
    package["sha256"] = "0"*64
    with pytest.raises(ValidationError, match="signed registry"):
        authorize_package(verified, package)


def test_registry_expiry_rollback_and_revocation_also_block_old_packages():
    package = read_package(build(template("minimal")))
    envelope, keys = signed_registry(package)
    with pytest.raises(ValidationError, match="rollback"):
        verify(envelope, keys, now=1500, minimum_sequence=2)
    with pytest.raises(ValidationError, match="expired"):
        verify(envelope, keys, now=2000)
    cached = verify(envelope, keys, now=2000, allow_expired=True)
    with pytest.raises(ValidationError, match="Expired offline"):
        authorize_package(cached, package)
    envelope, keys = signed_registry(package, revocations=[
        {"id": package["manifest"]["id"], "version": "*", "reason": "Synthetic security test"}])
    with pytest.raises(ValidationError, match="revoked"):
        authorize_package(verify(envelope, keys, now=1500), package)


def test_settings_types_permissions_and_compatibility():
    manifest, rules = source("advanced")
    changed = copy.deepcopy(manifest)
    changed["permissions"]["domains"].append("new.example.com")
    assert permission_changes(manifest, changed)["domains"] == ["new.example.com"]
    assert compatible(manifest, "4.0.0", "2.0.0")
    assert not compatible(manifest, "3.6.2", "2.0.0")
    assert not compatible(manifest, "4.0.0", "1.9.0")
    with pytest.raises(ValidationError, match="setting"):
        Runtime(manifest, rules, {"undeclared": "value"})
    with pytest.raises(ValidationError, match="setting"):
        Runtime(manifest, rules, {"title_suffix": 20})


def test_duplicate_json_and_oversized_context_fail_closed():
    with pytest.raises(ValidationError, match="Duplicate"):
        read_json(b'{"schema":1,"schema":2}')
    runtime = Runtime(*source())
    with pytest.raises(ValidationError, match="oversized"):
        runtime.evaluate({"url": "https://anime.example.com/watch/1", "title": "x"*600000})


def test_cli_machine_results_and_failed_fixture_ci_exit_code(tmp_path):
    folder = tmp_path / "extension"
    create(folder)
    workflow = (folder / ".github/workflows/validate.yml").read_text()
    assert "pull_request_target" not in workflow and "secrets." not in workflow
    assert "contents: read" in workflow and "ANIPRESENCE_SDK_REF" in workflow
    result = subprocess.run([sys.executable, "-m", "anipresence_sdk", "test", str(folder), "--json"],
                            capture_output=True, text=True)
    assert result.returncode == 0 and json.loads(result.stdout)["passed"]
    fixture = folder / "fixtures/example.json"
    body = read_json(fixture.read_bytes())
    body["expected"]["title"] = "Incorrect"
    fixture.write_bytes(canonical(body))
    result = subprocess.run([sys.executable, "-m", "anipresence_sdk", "test", str(folder), "--json"],
                            capture_output=True, text=True)
    assert result.returncode == 1 and not json.loads(result.stdout)["passed"]
    output = tmp_path / "extension.apext"
    result = subprocess.run([sys.executable, "-m", "anipresence_sdk", "build", str(folder),
                             "--output", str(output), "--json"], capture_output=True, text=True)
    assert result.returncode == 1 and not output.exists()
