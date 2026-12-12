# Community infrastructure setup

Target names requested for deployment:

- `Stxrqzy/anipresence-extensions` — registry and review repository.
- `Stxrqzy/anipresence-extension-template` — starter repository.
- Versioned searchable SDK documentation on GitHub Pages.

**None of these resources has been created or deployed by this work.**
No remote 4.0 catalogue or publisher-verification service is configured.

## Template repository scaffold

Generate both requested repository directories, five examples and local docs:

```powershell
python scripts/scaffold_community.py --output path/to/new-community-directory
```

This creates `anipresence-extensions`, `anipresence-extension-template` and
`sdk-docs` locally. It does not initialize remotes, push commits or deploy Pages.

Run the local SDK's `init` command with any of its five template choices.
In addition to package files, it writes:

- `.github/workflows/validate.yml`
- `.github/pull_request_template.md`
- `CONTRIBUTING.md`
- `SECURITY.md`

Copy the generated directory into the desired template repository and enable
GitHub's template-repository setting. Set repository variable
`ANIPRESENCE_SDK_REF` to a reviewed, immutable **40-character commit SHA** in
`Stxrqzy/anipresence` that actually contains the SDK. Do not use `main` or a
contributor-supplied ref. The workflow deliberately fails until this is configured.
Replace the source repository if the SDK is maintained elsewhere.

Workflow action references are pinned to exact commits resolved from the official
action repositories on 2026-12-05. Before production use, review those commits and
lock dependency resolution to the organization's supply-chain policy. Configure
private vulnerability reporting and a verified maintenance/security contact.

PR checks run with read-only contents permission, no persisted checkout
credentials and no signing credentials. They install only the separately pinned
SDK and validate declarative files; they never run contributor scripts.

## Registry and signing boundary

The local verifier's exact signed payload is documented in
`anipresence_sdk/trust.py`. It contains schema, monotonic sequence, issuance,
expiry, channel, exact package records and revocations. Each record binds
ID/version, SHA-256, byte length, public HTTPS URL and maintainer-verified
publisher identity.

Implemented locally:

- `python -m anipresence_sdk.registry build|sign`: deterministic artifact rebuild,
  fixture checks, publisher mapping and separate Ed25519 signing.
- `community/anipresence-extensions/`: ready-to-copy registry repository scaffold.
  PR checks have no signing secrets. Signing rebuilds data from an approved
  immutable main revision in a separately protected environment, using a
  separately pinned SDK; PR artifacts are never reused.
- Desktop persistent sequence/equivocation checks, immutable version digests,
  sticky revocations, bounded cache, receipts, permission-review tokens,
  cancellation, update-all, rollback and deferred activation.

Still required: create/configure the repositories and environments, independently
provision keys, select public artifact hosting and deploy it. The Extensions page
and opt-in scheduler read `assets/integrations/trust.json`, which initially
contains no sources. See the scaffold README for the exact variables, secret
and publication order. No resource has been deployed.

Keys must not be stored in package manifests or committed to the repository.
Publishing a signed catalogue does not make its key trusted by existing clients.
The desktop must receive public trust roots through a separately trusted channel.

## Documentation

Local versioned SDK documentation: `docs/sdk/1.0.0/README.md`.
Machine-readable schemas ship with the SDK package.

Build the local, versioned searchable site:

```powershell
python scripts/build_sdk_docs.py --output path/to/new-site-directory
```

The generated `1.0.0/` contains the reference and schemas. Search is browser-local
and does not make network queries. The builder requires a new directory to avoid
overwriting existing site versions. A manual Pages build/deploy scaffold is at
`community/docs-pages.yml`; copy it into the main repository's `.github/workflows`
only after configuring Pages and its protected environment.

The generated site was exercised in Chromium locally: topic filtering, no-match
state and schema downloads worked, without console errors. There is no live
documentation URL to advertise yet.
