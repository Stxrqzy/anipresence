"""Local-only repository scaffolds. These do not create or publish resources."""
from .community import CONTRIBUTE, DOCS, REGISTRY

VALIDATION_WORKFLOW = """name: Validate declarative extension
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  validate:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          persist-credentials: false
          path: extension
      - name: Require a maintainer-pinned SDK commit
        env:
          SDK_REF: ${{ vars.ANIPRESENCE_SDK_REF }}
        run: |
          [[ "$SDK_REF" =~ ^[0-9a-f]{40}$ ]] || { echo "Set ANIPRESENCE_SDK_REF to the reviewed SDK commit"; exit 1; }
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          repository: Stxrqzy/anipresence
          ref: ${{ vars.ANIPRESENCE_SDK_REF }}
          persist-credentials: false
          path: sdk-source
      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5
        with:
          python-version: '3.12'
      - name: Install only the trusted SDK
        run: python -m pip install ./sdk-source
      - name: Validate data without running contributor code
        run: |
          anipresence-ext validate extension --json
          anipresence-ext test extension --json
          anipresence-ext package extension --output extension.apext --json
"""

CONTRIBUTING = f"""# Contributing an extension

[SDK reference]({DOCS}) · [Registry]({REGISTRY}) · [Submission guide]({CONTRIBUTE})

Use Extensions for installable integrations and AniPresence Plugin SDK for the
framework. Keep fixtures synthetic or explicitly sanitized. Do not submit
cookies, bridge tokens, account credentials, private pages or copyrighted media.

1. Choose an unoccupied extension ID and a publisher identity you can prove you own.
2. Declare exact required page/embedded domains and minimum capabilities.
3. Explain aliases, extraction order, SPA behavior, player choice and limitations.
4. Include successful, no-match, unrelated-domain and relevant navigation fixtures.
5. Run validate/test/package with the reviewed SDK version and attach JSON results.
6. Explain every added permission and domain in a version's changelog.

Maintainers verify publisher ownership outside self-declared manifest strings.
Review compares package bytes/digest, permissions, compatibility, fixture scope,
license, source attribution and maintenance contact. Live-site results must be
labelled separately from deterministic tests. Download/rating metrics are never
invented.

An abandoned extension remains attributed to its original author. Ownership
transfer requires documented maintainer review and consent where available;
do not silently replace packages under someone else's identity. A malicious or
compromised version is revoked by ID/version (or ID/*) in a newer signed registry.
Revocation also blocks rollback to affected versions.

The generated PR workflow has read-only permissions, no signing secrets and no
pull_request_target trigger. It never executes scripts from the extension.
Signing/publishing must run separately from a reviewed protected branch in a
protected environment, with maintainer approval and an independently pinned key.
"""

SECURITY = """# Security reporting

Do not post credentials or exploitable private data in a public issue. Repository
maintainers must configure GitHub private vulnerability reporting and publish a
verified security contact before opening community submissions.

Pause a suspected extension locally. Maintainers investigate the exact package
digest, issue signed revocations where needed and preserve an audit trail.
Signing keys are provisioned separately; package authors cannot grant themselves
official/verified status or replace the desktop trust root.
"""

PULL_REQUEST = """## Extension identity and publisher ownership

## Site domains and requested capabilities

## Changes and compatibility

## Fixture command output

## Live verification performed (or explicitly not performed)

## Permission/domain additions

## Maintenance and license
"""


def repository_files():
    return {".github/workflows/validate.yml": VALIDATION_WORKFLOW.encode(),
            ".github/pull_request_template.md": PULL_REQUEST.encode(),
            "CONTRIBUTING.md": CONTRIBUTING.encode(), "SECURITY.md": SECURITY.encode()}
