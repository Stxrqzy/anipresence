# Major expansion: engineering and acceptance ledger

This ledger distinguishes delivered 3.4.0 features from the remaining expansion
requirements. Existing 3.3.1 functionality is the compatibility baseline.
The release does not imply completion of the entire requested expansion.

## Repository review (3.3.1 baseline)

- Desktop: Python/PySide6; three layouts share one `MainWindow`, a worker-thread
  controller, Qt signals and dictionaries representing AniList anime. V3 inherits
  the common details behavior. Keep this application and its visual language.
- Detection: ordered site adapters; extension reports are preferred over CDP.
  Browser iframe merging currently retains old video values across navigation.
  The new anipm.pk class in upstream 3.3.1 duplicates the ani.pm parser and is
  unregistered. Consolidate it, retaining its improved branding parser.
- Storage: JSON configuration, per-account recent files, watch logs and feed
  snapshots. Reconciliation deliberately separates measured and imported time.
  Never rewrite these files as a prerequisite for reading support.
- New persisted entities need transactional updates, durable pending operations,
  stable typed identities and account ownership. Use Python's built-in SQLite for
  additive private journals, reading records, guide revisions and sync queues.
  Existing anime progress continues through its tested store/reconciliation.
- Networking: requests/AniList GraphQL, optional TMDB; `LatestTask` provides one
  running/one pending interactive job. Reuse it and the decoded-image cache.
  Details currently start one thread per navigation; switch to bounded tasks.
  Several existing stats methods still aggregate on the UI thread; new analytics
  must use immutable snapshots and background work.
- Discovery: bounded AniList catalogue cache and small genre-weighted ranker.
  Extend typed filters and explicit feedback rather than add paid AI dependency.
- Appearance: atmospheric artwork and custom image imports; no portable theme
  archive validation yet. MainWindow navigation has positional index assumptions.
  Keep existing indices stable and introduce named command/navigation adapters.
- Extension: MV3, storage/alarms, all-frame content reader and localhost token.
  Commands require a separate validated protocol, per-tab session identity,
  generation/account checks and deduplication. Tokens stay in the worker.
- Cloud: Workers/D1 encrypted token vault, paired-device sessions, leases and
  revision-checked preferences. AniList traffic is client-direct because Workers
  egress is blocked. Public guide moderation is not deployed; local, portable
  guides are the first supported sharing mechanism.
- Packaging: PyInstaller + Inno Setup; bundled extension/assets; preserve
  existing update feed and manual publication workflow.
- Verification: pytest plus isolated full-window Qt processes; Node tests for
  companion/extension; live-provider probes and responsive offscreen screenshots.

## Dependency sequence and coverage

| Phase | Specification areas | Status |
| --- | --- | --- |
| 1 Foundation | 0, 59–64: models, additive persistence, host registry | Implemented; focused checks passed |
| 2 Unified tracking | 43–53: reading library/details/detection/sync/presence | Core flows, explicit completion/rereads and serialized sync implemented; broad reader coverage remains |
| 3 Details and sources | 1–8, 37–42: episodes, people, music, journal, spoilers, continuation | Credits, journal, music, spoiler controls, AniSkip and cited local evidence implemented; automatic classification/adaptation datasets absent |
| 4 Guides | 54–58: local studio, revisions, progress, portable sharing | Local studio implemented and window-tested; public publishing unavailable |
| 5 Browser | 30–36: authenticated anime/reading overlays and controls | Implemented; real Chrome/Edge local-media cross-origin/fullscreen checks passed; third-party player acceptance pending |
| 6 Analytics | 9–12: measured/imported analytics, Wrapped and exports | Combined explorer, ranges, source chart, transparent Wrapped and JSON/CSV/PNG implemented |
| 7 Discovery | 13–18: profiles, ranking, feedback, search and pickers | Separate reading signals, visible deterministic search, reversible feedback and queue picker implemented |
| 8 Experience | 19–29: dashboard, themes, navigation, accessibility, TV | Dashboard sections, theme sharing, sidebar customization, settings/command search, resource profiles and opt-in Windows XInput/TV controls implemented |
| 9 Integration | 65–69: performance, security, QA, docs and packaging | Local regression, browser, visual, migration and package checks passed; publication manual; remaining feature/acceptance gaps listed below |

Each phase must include meaningful tests before advancing. Release version and
installer are updated after integration verification, not while unfinished
features are being built.

## Source investigation (2026-11-28)

- AniList: existing complementary-client integration, GraphQL metadata/user
  lists. [Terms](https://docs.anilist.co/guide/terms-of-use) prohibit competing
  non-complementary tracker services, hoarding and using the API for arbitrary
  storage. Keep private notes/local extensions local, bounded on-demand queries,
  attribution, and no redistribution of a bulk catalogue. Commercial usage
  beyond their stated threshold requires a license; public product positioning
  and any expanded use must remain within these terms.
- AniList relations identify source works, **not** adaptation chapter coverage.
  Exact mappings require separately cited evidence. Unknown is a valid result.
- AnimeThemes: official GraphQL documentation, terms and live schema verified.
  `filterAnimeByExternalSite(site: ANILIST, id: ...)` resolves explicit mappings;
  selected editions are revalidated against `resourcesV2`. Metadata and exact
  provider-supplied links only; audio/video files are not downloaded or bundled.
  The software MIT license does not license music recordings. Published rate
  policy is 90 requests/minute; client serializes requests, spaces request starts
  by at least one second, caches for 24 hours, and honors bounded Retry-After.
  Live Naruto query returned one exact edition and 25 themes. REST endpoint was
  unavailable during review; current GraphQL endpoint worked.
- AniSkip: official `aniskip/aniskip-api` repository and OpenAPI specification
  verified. V2 reads use MAL ID, episode and duration; returned intervals include
  duration and type. Repository code is MIT licensed. On-demand client now uses
  AniList's explicit MAL link and accepts durations within two seconds, limited
  to 300 seconds / 40% of an episode. Automatic skipping defaults off.
- MusicBrainz: official rate policy requires identifying User-Agent and no more
  than one request/second. No speculative music-service matches.
- Supplied site roots: anipm.pk, ani.nz and ani.vg each returned matching public
  catalogue markup with `/anime/<slug>-<id>-<token>` links. ani.pm returned a
  migration notice linking to anipm.pk. Independently fetched episode 1 of
  `/anime/one-piece-1642-swxkzd/episode-1` on all four domains: the first three
  return episode title/runtime/synopsis/next-episode markup, while ani.pm links
  to the same full path on anipm.pk. Live playback/fullscreen remains unverified.
  Never auto-discover other replacement domains.

## Implemented changes and boundaries

- Shared explicit domain registry (`sites.json`, generated JS, Python loader),
  one registered family parser, strict host boundaries, retained original URLs,
  cross-domain manual correction lookup and explicit destination switching.
  Build checks generated JS against the registry.
- New `MediaKey`, lossless `ReadingPosition`, source/skip validation primitives,
  provider contract and SQLite schema v2. SQLite is a Python standard-library
  dependency; no third-party dependency was added. New `private.sqlite3` is
  additive, per-record account-scoped, revision checked and rejects future
  schemas. Existing configuration/history/watchlog files retain their formats.
  Schema v2 additively creates expiring per-account sync leases. The same account
  cannot be uploaded concurrently by manual and periodic workers. Acknowledgement
  and returned server baseline are transactional; in-flight edits survive and a
  newer pending edit is rebased only on the acknowledged predecessor snapshot.
- Reading navigation works through V1/V2/V3. Public catalogue and account library
  pages use background tasks; private lists authenticate the selected account.
  Details, chapter/volume labels, notes, statuses, queues and reader destinations
  persist locally. Integer progress/status sync is opt-in with a durable outbox,
  bounded retry batches and external-change checks. Decimal/special labels stay
  local. AniList has no atomic compare-and-swap mutation: preflight conflict
  checks cannot eliminate a server-side change made during the request itself.
- Opt-in reading measurement recognizes explicitly saved reader URLs and
  associated `/chapter-N` / `/chapter/N` routes; it does not claim universal
  automatic reader support. Only focused, visible, recently interacted-with
  samples count. Duplicate browser heartbeats, idle gaps and instant-scroll
  completion are rejected. Completion is a suggestion requiring user confirmation.
  Explicit chapter completion is deduplicated by exact media/chapter/volume;
  deliberate rereads are separate, retry-idempotent records with zero invented
  duration. Tracking and analytics traverse all saved entries in bounded batches,
   rather than silently ignoring entries after the first 500.
   No reading duration is invented from imported chapter progress.
   Local search/status/adult filters run across the complete library before
   pagination. Saved reader routes are indexed per immutable library snapshot,
   avoiding a full-library scan for every browser report.
- Opt-in reading presence uses configured Discord/Vencord delivery, privacy and
  adult-content controls. It has no fabricated time remaining. Browser-extension
  version is 1.8.0. New measurement needs reloading the extension and reader tabs.
- AniList characters, voice actors with language filters, staff and external
  credit links are paginated. Details queries now use a bounded latest-task
  worker. Related source/adaptation works route to reading details.
- Private journal supports whole-title or episode/chapter notes, tags, ratings,
  spoiler flags and timestamp bookmarks; notes stay out of companion sync.
  Cross-media franchise is opt-in and labels AniList relation-derived ordering.
  Spoiler protection separately controls synopses, unwatched episode names,
  images and descriptions, with an explicit reveal control. Flagged journal
  text is concealed until revealed when protection is enabled.
- Details offer AnimeThemes edition selection, opening/ending metadata, credits,
  provider episode ranges, attribution and provider-supplied listening links.
  The private evidence notebook records cited classifications and exact
  adaptation spans. Decimal/special chapter labels remain lossless, conflicts
  remain separate, and missing mappings never become guessed continuation advice.
- Local Guide Studio supports mixed-media ranges, optional sections, reordering,
  guide-only done/skip/undone overrides, account-scoped progress reconciliation,
  revision snapshots, forks, source attribution and bounded JSON import/export.
  Imported guides become independent local forks. Skipping a guide entry never
  marks an episode watched or changes AniList cumulative progress.
  Guide revisions and progress overrides save in one SQLite transaction.
- Extension sender frame IDs now determine top-frame ownership. Navigation
  clears old video snapshots; video reports and tab storage are bounded.
  Bridge tokens are no longer written to logs.
- Optional overlays use closed Shadow DOM and per-account/media/episode/document
  sessions. Commands have bounded queues, expiry, idempotent receipts and checked
  acknowledgements. Only the worker holds bridge credentials. Same-URL reloads
  invalidate old player state. Playback commands revalidate the top document
  before reaching the bound video frame; skips are also duration/position checked
  in the player. Bookmarks stay in the private journal. Per-site hiding, left/right
  positioning and light/dark themes persist; auto-skipping has per-title exclusions.
- Activity Explorer supports Anime/Reading/Combined, preset/custom date ranges,
  measured/estimated/undated provenance, source chart selection, searchable and
  paginated title drilldowns, apportioned genre totals, explicit chapter/reread
  counts and explainable Wrapped labels. JSON/CSV and Wrapped/chart PNG exports
  run in a worker; PNG rendering uses independent HD/4K canvases. Imported progress
  never becomes measured reading time; undated estimates only appear in All time.
- Smart search exposes deterministic interpretation (genre/exclusions, status,
  year, score, length, format, origin, remaining title text). Ranking operates
  within fetched pages, not a fictitious global catalogue ranking. Reading feedback
  is separate from anime and account-scoped. Favorite/avoided genres are editable
  independently for anime and reading. Queue pickers use current/planned
  entries; anime time budgets require a known movie/episode duration.
- V3 dashboard sections can be hidden/reordered/reset, including Continue Reading.
  Portable themes contain bounded validated raster images and metadata, not local
  source paths, executable styles or credentials. Sidebar responsive/icon/label
  modes/order/visibility, label-based settings search, `>` command-palette actions, decoded-cache
  budgets and low-resource effects controls are available. TV mode enlarges
  controls and focus outlines. Opt-in Windows XInput uses built-in `ctypes`,
  directional dead zones, focus movement and non-repeating accept/cancel buttons.
  Input stops when AniPresence loses focus and waits for release on reconnect.

## Outstanding acceptance work

The following are still pending, not delivered features:

- Broader reader-site adapters and reader-layout coverage. Saved URL associations
  and chapter-path recognition are supported; general automatic manga matching,
  page-index restoration and universal reader completion detection are not.
- Reading schedules require a real provider; none is currently integrated.
- Automatic episode-classification and adaptation datasets are absent. User-cited
  local spans are supported, but no reviewed mapping corpus, continuity-sensitive
  continuation engine or claim of automatically determined canon/filler is made.
- Public guide publishing, accounts/moderation/search infrastructure and community
  functionality. No fake public guides or publishing controls are present.
- Third-party player compatibility, overlay accessibility, automatic skipping with
  actual supplied-site media and reconnect acceptance remain pending. Real Chrome
  and Edge local-media checks cover authenticated bookmarks, cross-origin pause,
  validated seek and document fullscreen. Native video fullscreen can prevent
  drawing DOM controls over the video.
- Wrapped currently has one landscape design; richer templates, further chart
  types and collection/taste dimensions remain incomplete. Remote list import is
  user-paginated.
- Physical XInput hardware acceptance, arbitrary custom dashboard widgets and
  additional user artwork-picker workflows remain incomplete. Existing
  theme/presence artwork controls continue to work.

## Architecture and file map

| Area | Main files |
| --- | --- |
| Typed identity and private persistence | `src/core/media.py`, `private_store.py`, `reading.py`, `reading_session.py`, `reading_tracker.py` |
| Reading catalogue and recognition | `src/anime/reading.py`, `src/browser/readers.py`, `src/ui/reading.py` |
| Shared site family | `browser-extension/sites.json`, `site-registry.js`, `src/browser/sites.py`, `detectors.py`, `src/core/streaming.py`, `scripts/sync_sites.py` |
| Details, sources and spoilers | `src/anime/people.py`, `music.py`, `skip.py`, `details.py`, `franchise.py`; `src/core/evidence.py`, `journal.py`; matching `src/ui/` panels |
| Local guides | `src/core/guides.py`, `src/ui/guides.py` |
| Browser command boundary | `src/core/overlay.py`, `controller.py`, `src/browser/extension.py`, `browser-extension/background.js`, `content.js` |
| Insights and exports | `src/core/insights.py`, `src/ui/insights.py` |
| Explainable discovery | `src/anime/smart_search.py`, `taste.py`, `browse.py`, `src/ui/smart_search.py`, `discover.py` |
| Experience and integration | `src/ui/dashboard.py`, `experience.py`, `controller_navigation.py`, `theme_portable.py`, `app.py`, `cinema.py`, `quick_search.py`, `image_cache.py`, `src/config.py` |
| Build and acceptance tooling | `AniPresence.spec`, `AniPresence.iss`, `scripts/build.ps1`, `check_ui.py`, `check_browser_overlay.py`, `check_package.py`, `tests/` |

All new network queries and aggregate/export work use workers. Interactive panels
use bounded latest-result tasks and account/generation rejection; existing image
workers retain cache budgets. Reader samples are processed in the controller worker.
SQLite connections are short-lived and per-operation. Existing JSON history is
read alongside, rather than migrated into, the new database.

`src/anime/providers.py` defines a source capability typing contract; concrete
music/skip/people clients implement their own provider-specific validation and
cache rules. This source-only contract is not a runtime plugin loader.

There are **no new runtime packages**. SQLite and XInput use Python's standard
library; PySide6, requests and existing browser/presence dependencies remain.
PyInstaller and Inno Setup remain build tools. The optional external Inno unpacker
used for installer inspection is a verification tool, not a bundled dependency.

## Release evidence

- Focused domain/detection/extension/destination run: **88 passed**.
- Foundation/reading/session checks: **8 passed** initially; subsequent focused
  reading/controller/diagnostic run: **76 passed**.
- Guide/import/revision, journal, details/franchise and JS reader run: **14 passed**.
- Broad suite excluding isolated full-window cases: **387 passed**.
- New isolated reading UI save/reload/account-boundary test: **passed**.
- Live AniList catalogue: ten Yotsuba search results, with unknown totals retained
  as unknown. Live Naruto credits: 25 character rows plus `hasNextPage=true`.
- These run counts overlap and must not be summed as distinct tests.
- Broad regression before final tracker review (2026-11-29): **406 passed in 45.18s**.
- Isolated full-window run: **49/49 passed**, including responsive/spoiler,
  dashboard/insights/commands, sidebar/resource/controller checks.
  Final rerun also passed all 49: the harness time limit ended the first invocation
  after 30 passes; the remaining 19 ran successfully in a second invocation.
- Follow-up reading/guide/music/evidence/overlay/taste/analytics checks: **25 passed**.
- Live interpreted catalogue queries returned 40 anime and 40 reading results, with
  reading identities retained as MANGA.
- Dark/Light/OLED screenshot review at 600px and 1500px exposed a reading-page
  minimum-width overflow. Controls were shortened/reflowed and browser preferences
  grouped in a collapsible section; repeated geometry checks passed for all six cases.
  Screenshots are development artifacts in the approved OpenCode temporary folder.
- Real-browser local-media smoke checks passed in Chrome and Edge. The fixture
  copies the extension without real credentials, uses a temporary profile and a
  randomly authenticated bridge, and tests actual DOM clicks/player state.
  Chrome requires CDP `Extensions.loadUnpacked`; combining it with the legacy
  `--disable-extensions-except` flag prevented the test extension from starting.
  This was a harness conflict, not a product extension failure.
- Reader account/idle/reload/duplicate-report and indexed route checks, together
  with sync/private-store regressions: **26 passed in 3.59s**.
- Follow-up real-extension sample compatibility and controller checks:
  **51 passed in 7.49s**. Numeric `Date.now()` sample IDs are preserved; malformed
  document IDs and non-finite interaction ages are rejected. Both Chrome and Edge
  live fixtures also verify foreground reading is persisted with exact `12.50`
  chapter identity.
- SQLite schema-v1 upgrade preserves private records, pending sync and reading
  sessions while adding schema-v2 leases: **5 private-store tests passed**.
- Final broad regression: **417 passed in 40.72s**. Companion Node suite:
  **10 passed**. These counts overlap the focused runs above.
- Local performance probe: 10,000 saved reader associations built the route index
  in **61.25 ms**; 10,000 subsequent lookups averaged **10.38 μs** each. This is
  a development-machine observation, not a cross-device performance guarantee.

## Current release state

Desktop version is **3.4.0**, extension **1.8.0**. Local packaging verification
passed; release tracking uses local tag `v3.4.0`. GitHub push and installer
publication remain manual. No cloud deployment was performed.
The outstanding expansion requirements above remain explicitly incomplete.

### Installer evidence

- `installer/AniPresence-Setup-3.4.0.exe`: **44,294,792 bytes**.
- SHA-256: `1837ad75e0e87c32134c3f43f49790cda162d04e4c76a9164852ace33af28180`.
- Built with Python 3.14.6, PyInstaller 6.21.0 and Inno Setup 6.7.3.
- All **232 unpacker entries** passed archive-integrity verification. Extracted
  installer metadata confirms version 3.4.0, the existing AppId and per-user path.
  `installer/update.json` matches the version, release URL and installer hash.
- All **30 required frozen expansion/SQLite modules** are present. Both extension
  copies match source, including the generated registry. Runtime config,
  bridge credentials, private databases and companion secrets are absent.
- Extracted executable startup/shutdown passed for **V3 Reading, V2 Guides and
  V1 Reading**, with exit code 0 and no logged errors. Observed visible-window
  startup was **13.63 / 6.35 / 4.79 seconds**, respectively, on this machine.
  These include executable/Qt startup and are not page-navigation timings.
- Verification extracts the installer and runs the extracted executable with
  disposable app data; it does not exercise Windows installation registration or
  uninstall/upgrade dialogs.

### Reproducing acceptance

```powershell
python -m pytest tests --ignore=tests/test_ui_effects.py -q
python scripts/check_ui.py
node --test --test-reporter=spec companion/test/*.test.js
python scripts/sync_sites.py --check
powershell -ExecutionPolicy Bypass -File scripts/build.ps1
```

Run the companion suite from `companion/` using `node --test` if its test-file
layout changes. For real-browser checks:

```powershell
python scripts/check_browser_overlay.py --browser "C:\Program Files\Google\Chrome\Application\chrome.exe" --output "<temporary-output>"
python scripts/check_browser_overlay.py --browser "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --output "<temporary-output>"
python scripts/check_package.py --directory "<extracted-installer>\{app}" --output "<empty-temporary-output>"
```

The optional external unpacker was `innounp` 2.71.4 from
`jrathlev/InnoUnpacker-Windows-GUI`, with archive SHA-256
`078ddb005aa17e669f0b5545980bff92200f7401418174172dca0d75f9e5d8f0`.
Use `innounp -t -b` for integrity and `innounp -x -b -a -d<output>` for extraction.
Publication is manual: push `main` and `v3.4.0`, then publish the installer and
matching `update.json` to the releases repository.
