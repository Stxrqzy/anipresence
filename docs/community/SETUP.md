# Community Marketplace and publishing

| Resource | Purpose |
|---|---|
| [AniPresence](https://github.com/Stxrqzy/anipresence) | Desktop releases, SDK source, bundled adapters and public trust roots |
| [Community registry](https://github.com/Stxrqzy/anipresence-extensions) | Review, publisher mappings, signing, revocations and GitHub Pages publication |
| [Developer template](https://github.com/Stxrqzy/anipresence-extension-template) | Starter project with synthetic fixtures |
| [SDK 1.0.0](https://stxrqzy.github.io/anipresence/1.0.0/) | Searchable API reference and JSON schemas |
| [Stable registry](https://stxrqzy.github.io/anipresence-extensions/stable.json) | Signed, machine-readable catalogue |

## Browse and install

Choose **Open Marketplace** under Extensions or browse the
[public website](https://anipresence-marketplace.tnahexy.workers.dev/).
Filter by **Community**, open the listing and select **Install in AniPresence**.
Official adapters and development projects are separate. Use **Updates → stable** for the production channel.
There is no provisioned preview source.

The desktop fetches and verifies the package before showing its install prompt.
Review the exact domains, capabilities, compatibility and version before
installation. Expanded permissions need new approval. Automatic checks are
opt-in and can defer activation during playback. If offline, retry later;
the last successful timestamp is not advanced by failures. An expired index
is display-only. Installed versions still need valid local receipts and must
not be revoked.

[Request a site](https://github.com/Stxrqzy/anipresence-extensions/issues/new?template=extension-request.yml)
or [report a broken community extension](https://github.com/Stxrqzy/anipresence-extensions/issues/new?template=broken-extension.yml).
For bundled adapters use the [desktop issue tracker](https://github.com/Stxrqzy/anipresence/issues).

## Submit a project

For non-detector content, see [creating a package](../v4/CREATIVE.md) and
[catalogue deployment](../../marketplace/README.md). The separate
`creative-stable.json` feed uses the same public key with its own sequence.

1. Create a project in Studio, use the template above or install the SDK from
   the main checkout with `python -m pip install .`. Use `anipresence-ext resources`
   for public links. Keep generated example domains only in synthetic tests.
2. Declare minimum permissions. Include original or redistributable artwork,
   a license, a changelog and sanitized fixtures. Record live results separately.
3. Run `anipresence-ext validate my-site` and `anipresence-ext test my-site`.
   Use Studio's **Prepare submission** or
   `anipresence-ext prepare my-site --output review-folder`. Review all exported
   source files. Nothing is uploaded.
4. Follow the [registry guidelines](https://github.com/Stxrqzy/anipresence-extensions/blob/main/CONTRIBUTING.md).
   Fork the registry, place the **contents** of `source/` in
   `extensions/<manifest-id>/`, and include the `publishers.json` mapping.
   [Open a PR](https://github.com/Stxrqzy/anipresence-extensions/compare) with
   the version, digest, fixture output, permission rationale and limitations.
   Maintainers verify ownership independently of author text.

**Reproducing published extension bytes:** use the registry workflow's Python
3.12 environment on Ubuntu and a clean checkout with Git line-ending conversion
disabled (`git -c core.autocrlf=false clone …`). The archive includes source
bytes verbatim. Line-ending conversion and switching from zlib to zlib-ng
can both change the digest. On a mismatch, compare the source files and build
environment before proceeding. Never overwrite an existing package version.

## Trust and renewal

The desktop ships [trust.json](../../assets/integrations/trust.json) as data in
both source and frozen builds. `community-stable` pins Ed25519 key ID
`anipresence-registry-v1` independently of the catalogue. Only the exact signed
`<id>-<version>.apext` URL below is accepted for an official package:

```text
https://stxrqzy.github.io/anipresence-extensions/packages/<id>-<version>.apext
```

The directory is not a browsable index. With no packages it may return 404.
Clients read `stable.json`, never the directory. HTTPS redirects are not
followed. Signatures, channel, sequence, expiry, revocations, immutable versions,
size, digest and package identity are checked. Package data cannot add trust.

**Renew every 30 days, even without package changes.** This is a manually
approved operation. Before `expires` (Unix seconds, UTC), review the current
registry commit, last published sequence, mappings and revocations. Dispatch
the registry's protected `sign.yml` on the reviewed main revision for stable
with a strictly higher sequence. Approve the run and inspect its results.
Dispatch `publish.yml` with the successful signing run ID, matching channel
and sequence. Verify the Pages deployment and run `python scripts/check_marketplace.py`
from the desktop checkout. This uses HTTPS and a disposable ledger; it checks
repeat refresh, the signed validity interval, rollback and tampering without
installing packages. Do not reset the counter or change published version bytes.
Preserve historical artifacts and revoke compromised versions in a newer index.

## SDK documentation

Edit [the reference](../sdk/1.0.0/README.md) and build it locally with
`python scripts/build_sdk_docs.py --output site` into a new directory.
Dispatch [SDK documentation Pages](https://github.com/Stxrqzy/anipresence/actions/workflows/sdk-pages.yml)
on `main` to publish. This workflow is independent of registry renewal.
`scripts/scaffold_community.py --output new-folder` generates **local examples**
and offline docs only. Do not overwrite the live repositories with scaffolds.
