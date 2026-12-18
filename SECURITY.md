# Security policy

Use the latest stable [desktop release](https://github.com/Stxrqzy/anipresence/releases/latest)
and its matching Bridge. Security fixes target the current release line.

## Reporting

Check the [repository Security tab](https://github.com/Stxrqzy/anipresence/security)
for a private reporting option. If none is available, open a minimal issue
requesting a private contact channel. Include only the affected component
and version. **Do not publish reproduction details, secrets, raw logs, database
files, pairing settings or private browsing data.** Share a sanitized reproduction,
impact and relevant hashes with maintainers privately.

For a suspicious extension, disable it in **Extensions → Installed** and retain
the ID, version and package SHA-256. Use the same private process for security
concerns. For ordinary detection failures use the [community issue forms](https://github.com/Stxrqzy/anipresence-extensions/issues/new/choose).

## Trust boundaries

- Desktop releases and community extensions are separate. Check the installer
  SHA-256 against the release. The registry signature covers catalogue data,
  not the Windows executable or browser packages.
- An `anipresence://install/` link identifies an item by kind and ID. Confirm
  the destination profile and permissions in the desktop app. The native client
  resolves trusted data independently of the website. User-created designs
  imported locally have a separate identity from signed community packages.
- A GitHub gist proves control of a community account. Create a proof only
  for a challenge you started on the [Marketplace](https://anipresence-marketplace.tnahexy.workers.dev/).
  Never put a GitHub token in a gist or send a proof requested by another person.
- The desktop pins public Ed25519 trust independently of downloads. It checks
  signed metadata, freshness, rollback protection, exact package location,
  size, hash, identity, compatibility and revocations. Added permissions need
  digest-specific approval. Cached expired listings cannot authorize installs.
- Local development imports are account-specific and start disabled. A
  manifest's author field does not establish publisher identity. Inspect
  domains and capabilities before enabling an extension.
- Keep credentials and production signing material out of checkout files,
  fixtures, pull requests and build logs. Signing and publication are separate
  maintainer operations. See the [registry runbook](docs/community/SETUP.md).
- Windows DPAPI protects stored credentials for the current user. It does not
  protect data from other programs running as that user. Protect the profile
  directory and Bridge `settings.json`. Revoke exposed account access promptly.
