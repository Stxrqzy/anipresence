"""Maintainer tooling: rebuild reviewed data, then sign in a separate environment.

No contributor Python, JavaScript, workflow or build scripts are executed.
This module does not upload artifacts, create repositories or provision keys.
"""
import argparse
import base64
import hashlib
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .packages import atomic_write, build, read_folder, read_package
from .testing import run
from .trust import ID, MAX_REGISTRY, _https, verify
from .validation import ValidationError, canonical, read_json


def build_registry(root, publishers, base_url, output, *, sequence, channel="stable",
                   issued=None, expires=None, revocations=None):
    root, output = Path(root).resolve(), Path(output).resolve()
    issued = int(time.time()) if issued is None else issued
    expires = issued+30*86400 if expires is None else expires
    _https(base_url)
    if not base_url.endswith("/"):
        raise ValidationError("Artifact base URL must end in /")
    if (not isinstance(publishers, dict) or set(publishers) != {"schema", "publishers"}
            or publishers["schema"] != 1 or not isinstance(publishers["publishers"], dict)
            or len(publishers["publishers"]) > 2000):
        raise ValidationError("Invalid maintainer publisher mapping")
    if not root.is_dir() or root.is_symlink() or output.exists() or root == output or root in output.parents:
        raise ValidationError("Use a real input directory and a new output outside it")
    for identity, publisher in publishers["publishers"].items():
        if (not isinstance(identity, str) or not ID.fullmatch(identity)
                or not isinstance(publisher, str) or not ID.fullmatch(publisher)):
            raise ValidationError("Invalid extension/publisher identity")
    entries = sorted(entry for entry in root.iterdir() if entry.name != ".gitkeep")
    if len(entries) > 2000:
        raise ValidationError("Registry contains too many extensions")
    if {entry.name for entry in entries} != set(publishers["publishers"]):
        raise ValidationError("Every extension needs an explicit maintainer publisher mapping")
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".registry-stage-", dir=output.parent))
    records, evidence = [], []
    try:
        for entry in entries:
            if entry.is_symlink() or not entry.is_dir():
                raise ValidationError("Registry entries must be unlinked extension directories")
            files = read_folder(entry)
            tests = run(files)
            if not tests["passed"]:
                raise ValidationError("Passing fixtures required for "+entry.name)
            raw = build(files)
            package = read_package(raw)
            manifest = package["manifest"]
            if entry.name != manifest["id"]:
                raise ValidationError("Directory and manifest identity disagree")
            filename = manifest["id"]+"-"+manifest["version"]+".apext"
            atomic_write(stage / filename, raw)
            records.append({"id": manifest["id"], "version": manifest["version"],
                            "sha256": package["sha256"], "size": package["size"], "url": base_url+filename,
                            "publisher": publishers["publishers"][manifest["id"]]})
            evidence.append({"id": manifest["id"], "sha256": package["sha256"],
                             "fixtures": tests["count"], "verification": "deterministic; live site not certified"})
        payload = {"schema": 1, "sequence": sequence, "issued": issued, "expires": expires,
                   "channel": channel, "packages": records, "revocations": revocations or []}
        # Verify the complete contract before exposing output. This ephemeral key
        # is discarded; the unsigned payload confers no client trust.
        sign_payload(payload, "build-validation", Ed25519PrivateKey.generate(), now=issued)
        atomic_write(stage / "payload.json", canonical(payload)+b"\n")
        atomic_write(stage / "evidence.json", canonical({"packages": evidence})+b"\n")
        os.rename(stage, output)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {"directory": str(output), "packages": len(records), "channel": channel, "sequence": sequence,
            "signed": False, "published": False}


def sign_payload(payload, key_id, key, *, now=None):
    if not isinstance(key_id, str) or not ID.fullmatch(key_id):
        raise ValidationError("Invalid signing key identity")
    envelope = {"key_id": key_id, "payload": payload,
                "signature": base64.b64encode(key.sign(canonical(payload))).decode("ascii")}
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    verify(envelope, {key_id: public}, now=now)
    return envelope


def main(argv=None):
    parser = argparse.ArgumentParser(description="AniPresence signed-registry maintainer tools")
    sub = parser.add_subparsers(dest="command", required=True)
    builder = sub.add_parser("build")
    builder.add_argument("directory", type=Path)
    builder.add_argument("--publishers", type=Path, required=True)
    builder.add_argument("--base-url", required=True)
    builder.add_argument("--sequence", type=int, required=True)
    builder.add_argument("--channel", choices=("stable", "preview"), default="stable")
    builder.add_argument("--issued", type=int)
    builder.add_argument("--expires", type=int)
    builder.add_argument("--revocations", type=Path)
    builder.add_argument("--output", type=Path, required=True)
    signer = sub.add_parser("sign")
    signer.add_argument("payload", type=Path)
    signer.add_argument("--key-id", required=True)
    signer.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            result = build_registry(args.directory, read_json(args.publishers.read_bytes()), args.base_url,
                                    args.output, sequence=args.sequence, channel=args.channel, issued=args.issued,
                                    expires=args.expires, revocations=read_json(args.revocations.read_bytes()) if args.revocations else [])
        else:
            encoded = os.environ.pop("ANIPRESENCE_REGISTRY_SIGNING_KEY", "")
            try:
                key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(encoded, validate=True))
            except (ValueError, TypeError) as exc:
                raise ValidationError("Provide a 32-byte base64 Ed25519 seed through the protected signing environment") from exc
            payload = read_json(args.payload.read_bytes(), MAX_REGISTRY)
            envelope = sign_payload(payload, args.key_id, key)
            raw = canonical(envelope)+b"\n"
            atomic_write(args.output, raw)
            result = {"path": str(args.output.resolve()), "sha256": hashlib.sha256(raw).hexdigest(),
                      "key_id": args.key_id, "signed": True, "published": False}
        print(canonical(result).decode())
        return 0
    except (OSError, ValueError) as exc:
        print(canonical({"error": str(exc)[:500]}).decode())
        return 1


if __name__ == "__main__":
    sys.exit(main())
