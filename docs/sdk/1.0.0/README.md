# AniPresence Plugin SDK 1.0.0

**Local SDK:** SDK/CLI, account-scoped desktop activation, browser
snapshot collection, the Extensions page and local Developer Studio are connected.
Official detectors use the same desktop extension manager. Authorized element
picking, snapshot fixtures and local submission handoffs are connected and tested
with deterministic browser doubles. Website compatibility needs live verification.
There is no published SDK package, registry or GitHub Pages site to download.

## Desktop workflow in 4.0.1

Open **Extensions → Developer**. Select **Create Extension** for a starter or
**Import** for a folder or `.apext`. Import validates the manifest, rules and
fixtures, stores a disabled account-local snapshot and keeps the project files
on disk. Review the domains and capabilities before enabling development mode
in Studio and enabling the extension in Installed. The Developer list tracks
imported snapshots, not arbitrary folders on your computer.

Use the row menu to validate a folder, run fixtures or reload its changes.
Permission expansions require explicit re-import and review. Failed validation
leaves the working snapshot in place. **Logs** shows session operations.
**Test Detection** evaluates a current Bridge report without tracking, network
requests or player commands. Use Studio's live inspection for captured fixtures.

Include `icon.png` (PNG, up to 512 × 512) and `CHANGELOG.md`. Use a square icon,
center the mark with clear padding and use artwork you can distribute. AniPresence
reads these locally from the imported or verified package, never a remote URL.
Changing bytes changes the package SHA-256; publish a new version for revisions.

## Install locally

From the AniPresence checkout:

```powershell
python -m pip install .
anipresence-ext --version
```

The source equivalent is `python -m anipresence_sdk`. The SDK package contains
only `anipresence_sdk`, its schemas and its CLI, not desktop account data.

## Create, validate, test and package

```powershell
anipresence-ext init my-extension --template html5 --id my-anime-site --domain anime.example.com --json
anipresence-ext validate my-extension --json
anipresence-ext test my-extension --json
anipresence-ext inspect my-extension --json
anipresence-ext dev my-extension --watch --json
anipresence-ext build my-extension --output my-extension.apext --json
anipresence-ext package my-extension --output my-extension.apext --json
```

`build` and `package` are deterministic packaging aliases. Both require at least
one fixture, all passing. `dev` emits changed, validated snapshots once per
second with `--watch`; without it, it validates/tests one snapshot. It does not
enable an extension in the desktop application. Stop watching with Ctrl+C.
Exit codes: 0 success, 1 validation/fixture failure, 2 CLI usage, 130 interrupted.

Templates:

| Name | Behavior |
|---|---|
| `minimal` | Explicit title/episode from document title |
| `html5` | Heading and data-attribute metadata; HTML5 player selection |
| `url` | Path captures, slug transformation and decimal episode label |
| `spa` | Live selected episode before query fallback; stale title fixture |
| `advanced` | Structured metadata, settings, AniList ID, embedded player |

Every generated template includes manifest, rules, PNG icon, README, MIT license,
changelog and positive/negative synthetic fixtures. `tests/test_plugin_sdk.py`
automatically tests and packages all five. Example domains are placeholders,
not supported/live-certified websites.

## Manifest and permissions

Machine-readable schemas:

- `anipresence_sdk/schemas/manifest.schema.json`
- `anipresence_sdk/schemas/rules.schema.json`

The manifest declares SDK schema, ID/version, descriptive author metadata,
compatibility, exact domains, capabilities and settings. An author's name in a
manifest does not establish publisher ownership or verification.

All extensions require `anime.detect`. Optional capabilities:

- `document.read`: allowlisted CSS metadata extraction.
- `metadata.read`: explicit paths into public structured metadata.
- `player.read`: bounded player snapshots, with explicit embedded-player domains.

Domains are exact lowercase DNS names: aliases/subdomains must be listed
individually. Wildcards, IP literals, local domains and credentials are rejected.
HTTP(S) page contexts are accepted; homepage and signed package download URLs
require HTTPS. Runtime evaluates snapshots only and performs no network I/O.

There is no script entry point, dynamic import, `eval`, application credential
access, filesystem capability, shell, arbitrary fetch, DRM bypass or access
control bypass.

## Extraction

Each output field has an ordered list of fallback extractors. Supported fields
are `title`, `episode`, `episode_title`, `anilist_id`; `confidence` is mandatory.
Sources: `title`, `url`, `path`, `query`, `selector`, `metadata`, `constant`,
`setting`.

Selectors use a bounded CSS subset: tags, IDs, classes, attribute equality,
descendants, children and comma alternatives. No pseudo functions, scripts,
iframes or form controls. Attribute reads are limited to the schema allowlist.
The offline fixture collector removes script/style/form contents before text
extraction and retains only declared structured metadata fields.

Metadata paths support up to eight explicit object/list-index segments, e.g.
`partOfSeries.name` or `0.episodeNumber`. Prototype-related paths are forbidden.
Offline HTML fixtures use the first `application/ld+json` block.

Transforms: `trim`, `collapse_space`, `lower`, `upper`, `slug`, `strip_prefix`,
`strip_suffix`, `regex`, `replace`, `number`. Regex extraction supports numbered
and named groups. Replacement strings are literal. Recursive/fuzzy patterns and
large/counted nested repetition are rejected; matching has a 5 ms per-operation
deadline and a 50 ms total evaluation budget. A failed deadline blocks the
evaluation rather than continuing with a potentially misleading fallback.

`when` conditions support `contains`, `starts_with`, `equals`, `matches` and
`negate`. Conditions are combined with AND.

Decimal and special episode labels remain strings (`"12.50"`, `"OVA 2"`).
They must not be truncated into integer AniList progress. Results carry the
extension ID/version, confidence and a source URL without query/fragment.
Playback position, duration and speed are independent from the episode label.

Multiple players are bounded to 16 candidates. Only top/explicit embedded domains
qualify. Playing candidates precede paused ones, then longest duration. Snapshot
collection and freshness/document binding must be enforced by the desktop/browser
bridge; this SDK does not authenticate raw page contexts.

## Resource bounds

| Resource | Limit |
|---|---|
| Manifest/rules JSON | 128 KB each |
| Input page context / fixture HTML | 512 KB |
| Text per extractor | 4,096 characters |
| Field fallbacks / transforms | 12 / 8 |
| CSS selections / matches | 200 characters / 8 matches |
| Package compressed / expanded | 4 MB / 8 MB |
| Package entries / per-file bytes | 128 / 512 KB |
| Registry | 2 MB, 2,000 package versions |
| PNG icon | 512 × 512 pixels |

Archive paths are an allowlist. Absolute paths, traversal, backslashes, Windows
alternate streams, duplicate/case-colliding paths, links, encryption, unsupported
compression and excessive expansion are rejected before extraction. Extraction
uses a new staging directory. The manager must commit activation only after
compatibility/trust/review checks.

## Signing boundary

`anipresence_sdk.trust.verify` verifies Ed25519 envelopes against public keys
provided **independently** by the application. Registry/package metadata cannot
install a new trusted key. Signed payloads bind ID/version, exact ZIP SHA-256,
byte count, URL and publisher identity. Expiry, monotonic sequence and revocations
are checked. The caller must persist its highest accepted sequence and enforce
channel/source policy.

An expired cached catalogue may be read for display, but cannot authorize a new
install/update. Already installed known-good packages require separately
persisted trust receipts and revocation checks in the manager.

`permission_changes` exposes added page domains, embedded domains and capabilities
for an explicit update review. SDK validation alone does not grant consent.

## Integration APIs

- `validation.validate(manifest, rules)` → isolated validated copies.
- `runtime.Runtime(...).collection_plan()` → allowlisted browser instructions.
- `runtime.Runtime(...).evaluate(context)` → result or no match.
- `runtime.collect_fixture(...)` → offline extracted fixture context.
- `snapshots.snapshot(runtime, context)` → declared values with query-free URLs.
- `snapshots.fixture(runtime, context)` → portable schema-2 snapshot fixture.
- `testing.run(files)` → machine-readable fixture results.
- `submission.prepare(files, new_directory)` → local review handoff, without upload.
- `packages.read_package(raw, digest)` → validated in-memory package.
- `packages.extract_verified(package, parent)` → staging path.
- `trust.verify(envelope, independently_trusted_keys, ...)` → verified catalogue.

## Desktop lifecycle

`src/core/integrations.py` owns installed versions, enable/disable, settings,
priorities, exact-host preferences and development mode per account. Official
adapters are preinstalled once; disabling or uninstalling an adapter removes it
from actual detection. Compiled-in adapters require desktop updates.

Development imports run package validation and fixtures, then remain disabled
until account-specific development mode and the extension are explicitly enabled.
They cannot replace bundled or registry-owned identities. Imported versions must
meet app/browser compatibility. Templates target desktop 4.0.0 and Bridge 2.0.0.

`src/core/extension_registry.py` persists signed catalogues, highest sequences,
immutable version digests, sticky revocations, verified artifacts and installation
receipts. The cache is bounded to 128 MB/500 artifacts; installed current/rollback
versions and deferred artifacts are pinned. Downloads use provisioned public
HTTPS domains, public-address TLS sockets and no redirects/proxies/cookies.
Expired catalogues cannot authorize installs; verified installed receipts support
offline operation and rollback unless a version or signing root is revoked.

New permissions require approval bound to the exact package SHA-256. Deferred
updates revalidate the account-local approval, base version, compatibility,
settings and current trust before activation when the controller has no playback
session. Portable backups cannot authorize activation. Cancellation/failure
preserves the installed version. Update-all
preserves concurrent disable/uninstall actions through revision checks.

The browser collector receives plans through the existing authenticated bridge,
binds collected fields to a plan digest, merges only fresh same-plan players and
keeps selector/metadata collection on declared top-page domains. Synthetic browser
tests are not Firefox or live-website certification.

## Developer Studio live inspection

1. Open the project in Developer Studio. Import it disabled, turn on Development
   mode for the account, then explicitly enable the extension in Installed.
2. Under **Live inspection**, find matching tabs and choose one. The active
   package's plan must exactly match the opened project's manifest/rules.
3. **Capture snapshot** shows a fixture containing only declared title, selector,
   structured metadata and player values. Queries/fragments are removed from
   source/player URLs. Review the text, URL paths, settings and expected output;
   automatic redaction cannot identify every piece of personal page content.
4. **Save fixture** runs the shared SDK checks before writing your selected file.
   Captures use `{schema: 2, context, settings, expected}`; the CLI also continues
   to accept schema-1 offline HTML fixtures. Query-dependent rules may need a
   separate synthetic fixture because captured queries are deliberately omitted.
5. **Pick an element** requires `document.read` and temporarily arms the selected
   top-level tab. Click a public element or press Escape to cancel. Input/form,
   script and editable content is excluded. Review the selector and match count,
   choose an output field, then apply it to the JSON editor and rerun fixtures.

Picking has a 60-second single-use authorization, plus a browser lease renewed
only by the authenticated desktop response (at most 10 seconds). Account/privacy,
plan/scope and document/URL changes invalidate requests. No picker request is
created by ordinary detection, and page events must be trusted user gestures.

Hot reload is a separate opt-in for the already imported folder. Failed fixtures,
added permissions, incompatibility and invalid settings keep the installed
snapshot. Rollback swaps the last two validated local snapshots and their settings,
including same-version edits; it does not overwrite the author's source files.

**Prepare submission** writes a new local directory containing allowlisted
`source/`, `extension.apext`, `submission.json` and `SUBMISSION.md`. The guide
explains permissions, sanitized fixtures, versioning and the reviewed PR process.
It does not create remotes, verify an author, sign packages or publish anything.

## Maintainer registry commands

```powershell
python -m anipresence_sdk.registry build extensions --publishers publishers.json --revocations revocations.json --base-url https://your-registry.example.com/packages/ --sequence 1 --output artifacts
python -m anipresence_sdk.registry sign artifacts/payload.json --key-id your-key-id --output artifacts/stable.json
```

The builder reads extension directories as data, runs fixtures, emits deterministic
packages and an unsigned payload. The signer requires the base64 Ed25519 seed in
the protected `ANIPRESENCE_REGISTRY_SIGNING_KEY` environment variable; it does not
print the seed or publish anything. Never set signing secrets in PR workflows.

Local registry workflows and setup instructions:
`community/anipresence-extensions/`. Desktop roots remain empty until provisioned
independently. Opt-in automatic checks run in one cancellable desktop worker.
Local Studio shares validation/fixture/packaging code with the CLI; hot reload
requires an explicitly imported project and retains the previous active rules
on validation failure or added permissions. Deployment, live verification and
release gates remain tracked in
`docs/v4/STATUS.md`.
