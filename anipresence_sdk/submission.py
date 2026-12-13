"""Prepare a local review handoff; no repository access, signing or publication."""
import hashlib
import os
import shutil
import tempfile
from pathlib import Path

from .community import CONTRIBUTE, REGISTRY
from .packages import build, validate_files
from .testing import run
from .validation import ValidationError, canonical


def prepare(files, output):
    manifest, _ = validate_files(files)
    tests = run(files)
    if not tests["passed"]:
        raise ValidationError("All fixtures must pass before preparing a submission")
    raw = build(files)
    output = Path(output).resolve()
    if output.exists():
        raise ValidationError("Choose a new submission directory")
    report = {
        "schema": 1, "id": manifest["id"], "version": manifest["version"],
        "author": manifest["author"], "publisher_verification": "unverified author declaration",
        "compatibility": manifest["compatibility"], "permissions": manifest["permissions"],
        "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "fixtures": tests["count"],
        "evidence": "Local deterministic fixture checks; live browser certification is separate",
        "published": False}
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".submission-", dir=output.parent))
    try:
        # Copy only package-allowlisted source paths, never editor files or secrets.
        for name, content in files.items():
            target = staging / "source" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        (staging / "extension.apext").write_bytes(raw)
        (staging / "submission.json").write_bytes(canonical(report)+b"\n")
        (staging / "SUBMISSION.md").write_text(f"""# Extension review handoff

Extension: `{manifest['id']}` · version `{manifest['version']}`
Package SHA-256: `{report['sha256']}`

## Review locally

1. Review `source/manifest.json`: supply your author identity, license, compatibility
   and only the exact domains/capabilities the extension needs.
2. Review every fixture for private text, paths and personal information.
   Captured fixtures have URL queries/fragments removed; they still require review.
3. Describe your changes and live-browser checks in `source/CHANGELOG.md` and
   `source/README.md`. Distinguish live evidence from synthetic fixture results.
4. Repeat validation with the registry's pinned SDK:

   ```powershell
   anipresence-ext validate source
   anipresence-ext test source
   anipresence-ext package source --output checked.apext
   ```

## Request community review

Read the [submission guide]({CONTRIBUTE}). Fork the [community registry]({REGISTRY}),
copy the contents of `source/` into `extensions/{manifest['id']}/`, and include
the ID-to-publisher mapping in `publishers.json`. [Open a pull request]({REGISTRY}/compare)
from your fork. Include the package digest, test results,
permission rationale, supported URLs and any known limitations. If updating a
published extension, choose a new version; published version digests are immutable.

Untrusted pull-request checks have no release keys. Maintainers separately review
publisher ownership, rebuild an approved immutable main revision in the protected
workflow and sign/publish artifacts. This handoff grants no verification status.

No remote, pull request, signature, upload or release was created by this tool.
""", encoding="utf-8")
        os.rename(staging, output)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return dict(report, directory=str(output))
