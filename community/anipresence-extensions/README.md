# AniPresence Extensions — local registry scaffold

Use the [official registry](https://github.com/Stxrqzy/anipresence-extensions)
for submissions and the [SDK reference](https://stxrqzy.github.io/anipresence/1.0.0/)
for development. The [stable catalogue](https://stxrqzy.github.io/anipresence-extensions/stable.json)
is live on Pages and requires manually approved renewal every 30 days.
This folder is an example for independent registries, not a deployment mirror.

## Contributions

Place each declarative extension in `extensions/<manifest-id>/`, with its
manifest, rules, icon, license, documentation, changelog and sanitized fixtures.
Use `anipresence-ext init` to generate a complete starter. Add an ID-to-publisher
mapping to `publishers.json`; a maintainer must independently verify ownership
before accepting that mapping. Manifest author text is not verification.

PR checks use a separately pinned SDK, never scripts from contributions. The
builder reconstructs every artifact and runs its fixtures. A successful check
establishes deterministic behavior, not live website availability or legal access.

## Protected signing setup for a separate registry

1. Create the target repository and protected `main` branch with required reviews.
2. Set `ANIPRESENCE_SDK_REF` to a reviewed 40-character commit containing the SDK.
3. Create environment `extension-signing` with required maintainer reviewers,
   restricted deployment branches and no self-approval.
4. Provision an Ed25519 signing key independently. Store its base64 32-byte seed
   only in that environment's `ANIPRESENCE_REGISTRY_SIGNING_KEY` secret.
5. Set `ANIPRESENCE_REGISTRY_KEY_ID` and `ANIPRESENCE_PACKAGE_BASE_URL` (public
   HTTPS directory ending in `/`) as protected environment variables.
6. Dispatch `sign.yml` from main with an approved immutable main commit, a new
   increasing sequence and the intended channel. Inspect the resulting artifacts.
7. Publish package bytes at their exact signed URLs, then atomically replace the
   channel catalogue. This local scaffold includes artifact upload only; the
   official repository has its own protected Pages publishing workflow.
8. Provision the corresponding **public** key and exact source/download domains
   in the desktop distribution's `assets/integrations/trust.json`. Signing a
   catalogue cannot provision its own client trust.

Action commits are pinned. Dependency resolution still needs the release
organization's reviewed lockfile/mirror policy before production use.

## Updates and incidents

Never replace a published ID/version with different bytes. Increase the package
version and record added permissions in its changelog. Preserve old published
artifacts for rollback. Add `{id, version, reason}` to `revocations.json`, using
`"*"` to revoke an entire extension, then issue a higher-sequence signed catalogue.
Clients retain observed revocations offline; removing a record does not undo one.

Retain registry sequence history separately from workflow artifacts. A restored
or re-created repository must not restart its sequence counter. Key rotation
requires an independently trusted desktop distribution; retained old receipts
need their original public key until those versions are retired.

Enable private vulnerability reporting and publish a verified security contact
before accepting public contributions. Do not attach credentials to reports.
