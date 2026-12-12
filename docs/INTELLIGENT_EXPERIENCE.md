# AniPresence 3.5 — implementation and acceptance ledger

Status: **3.5.1 installer built and verified**, including the popup/account/airing
follow-up. Extension version remains **1.9.0**. The requested default workflow is
now validation, installer build/verification, commit and annotated release tag.
Publication remains manual.

## 3.5.1 installer acceptance

- `installer/AniPresence-Setup-3.5.1.exe`: **44,497,264 bytes**.
  SHA256: `f572ef77699edcfa5739d9c9b1fe6aa066660beedf7b8cd2ec6398f564623a70`.
- Built with `scripts/build.ps1`; `installer/update.json` version, URL and hash
  match the new artifact. Release tag: `v3.5.1`.
- **232/232** archive entries passed integrity checks. The extracted installer
  passed **55 required-module** checks, removed-module exclusion, exact extension
  comparisons and runtime-data exclusion.
- Extracted executable SHA256:
  `da7c763b10294c791ed07c20350e15dcc269d862f51a3386c7734aefe47d7980`.
- V3 Reading, V2 Library and V1 Reading launch and orderly shutdown passed with
  exit code 0 and no logged errors.
- Verification report:
  `%LOCALAPPDATA%\Temp\opencode\anipresence-351-installer\verification\verification.json`.
- The 3.5.0 installer/build records below are historical.

## Sidebar and account revision; Guides removal

- Removed Guide Studio and its navigation, Home section, palette results and
  queue continuations. `ui/guides.py` and the guide editing/progress service were
  removed. `core/migrations/legacy_guides.py` only validates archived backup records.
- Existing guide documents/revisions remain preserved; additive backup/restore
  still round-trips them. Saved Home profiles filter the retired section, and
  stale Guides tab/sidebar preferences safely fall back to available pages.
  Home now has **15 sections**.
- New `ui/sidebar.py` draws reference-style icon tiles, expanded labels and the
  account button with explicit geometry. Compact avatars/icons are centered;
  expanded titles/subtitles elide within separate rectangles.
- Settings and Activity log remain visible and fixed at the bottom regardless
  of custom main-page order/hiding. Old default orders adopt the new grouped
  arrangement. Both V2/V3 share the same geometry and styling.
- The account flyout shows active selection, circular avatars, accurate
  Connected/Public/Local state, add/connect and account settings. It is
  screen-clamped, scrollable and keyboard-accessible. Avatar metadata uses one
  shared bounded worker; image loading reuses the existing cache/download path.
- Core regression after removal: **467 passed in 60.57s**. Follow-up
  backup/archival-schema/workspace/organization/experience checks: **30 passed**.
  Full isolated UI regression: **58/58 passed**.
  Sidebar geometry/account keyboard checks pass across 600/800/1200px windows
  and Dark/Light/OLED themes; screenshots were reviewed.

### Rebuilt installer for this revision

- `installer/AniPresence-Setup-3.5.0.exe`: **44,492,180 bytes**.
  SHA-256:
  `35703a7e6d17c2d0a340d3faaa6087b9281b079899f2ebd348de0e214a648400`.
- Bundle executable SHA-256:
  `979e68e6a6d4d77859f5068da9cd8b57690114b0af10a04be52e1da52015be07`.
- **232/232** installer archive entries pass integrity checks. Both bundle and
  extracted installer pass **54 required-module** checks, exact extension-source
  comparison and runtime-data exclusion. The removed Guides modules are absent;
  the sidebar and archived-data validator are present.
- Extracted **V3 Reading / V2 Library / V1 Reading** startup/shutdown pass with
  exit code 0 and no logged errors. Visible startup: **9.43 / 6.03 / 5.72 seconds**.
  Report: `C:\Users\tnahe\AppData\Local\Temp\opencode\anipresence-350-sidebar\verification\verification.json`.
- `installer/update.json` matches this installer; the earlier packaging hashes
  below are retained solely as historical evidence.
- Local release tracking: `v3.5.0`. Commit/tag are authorized by the follow-up
  request; pushing, publication and deployment remain separate manual actions.

The phase-by-phase history below records the original implementation. References
to delivered Guides integration in that history are superseded by its removal above.

## Architecture audit

Reviewed the 3.4 engineering ledger and user guide, repository module inventory,
desktop controller/configuration, SQLite persistence, reading sync, AniList
mutations, account switching, library/delegate rendering, V3 Home, task workers,
palette, themes/experience controls, journal, guides, insights, recommendation
ranking, extension frame/authentication boundary, companion worker and build
manifest. Existing test modules provide the regression baseline.

Reuse map:

| Requirement | Existing implementation / integration point |
| --- | --- |
| Organization | `playback.py`, reading library, guide reconciliation, taste ranking; queue picker is not a persistent Smart Queue |
| Collections/editor | Library filters/poster delegates/status edits; no dynamic collection model or bulk editor |
| Home | Four reorderable/hideable sections; global configuration, not account layouts |
| Decision maker | Interpreted search, bounded catalogue cache, deterministic taste explanations |
| Mini companion | Shared controller payload/signals; no second engine needed |
| Spoilers | Detail episode controls, journal flag, presence renderer; policy is fragmented |
| Bookmarks | One timestamp per journal unit and authenticated overlay action; needs independent scene records |
| Rewind | Provenance-aware combined analytics, HD/4K exports; reuse calculations |
| Notifications | Account-scoped airing reminders plus activity log; extend existing scheduler |
| Palette | Local media search, bounded/debounced requests and navigation commands |
| Sync | Reading already has transactional outbox/leases; anime retries are session-only |
| Credentials | Desktop stores tokens in JSON; cloud uses its own encrypted store |
| Backup | Guide/theme portability exists; comprehensive user-data backup is absent |

Constraints: exact reading labels, unknown metadata, manual completion, private
accounts, document-bound browser controls, existing history JSON, V1/V2/V3 and
theme compatibility remain invariants. Reading release schedules lack a provider.
AniList does not expose atomic conditional mutations; preflight checks reduce but
cannot eliminate a change occurring between the read and write.

## Phase gates

1. **Foundation — logic/persistence gate passed:** credential protection/migration, durable anime sync,
   versioned additive migrations, shared presentation helpers, regressions.
2. **Intelligent organization — logic/UI gate passed:** queue, collections, backlog, decision
   maker, bulk library editor and integration acceptance.
3. **Personalization — logic/UI gate passed:** account dashboards, palette, notifications and
   navigation.
4. **Watching/reading — logic/UI gate passed:** mini companion, centralized spoiler policy and
   independent scene bookmarks.
5. **Insights/polish — local release gate passed:** recap presentation, backup/restore, profiling,
   visual acceptance, documentation and packaging.

Each phase must pass its meaningful logic/persistence checks before the next.
UI presence alone is not acceptance. Remaining requirements are not delivered.

## Evidence

- Baseline broad regression: **419 passed in 50.87s**.
- Foundation focused regression: **119 passed in 11.42s** (credentials, outbox,
  migrations, configuration, AniList, controller, accounts and reading).
- Real Windows current-user DPAPI round-trip and legacy plaintext migration pass.
  Encryption/write failure retains the original; locked envelopes cannot silently
  fall back to plaintext or be overwritten. Config replacement is atomic.
- Anime sync uses schema-v3 account-owned durable intent, coalescing, revisions,
  persistent exponential backoff, shared reading/anime sync leases, owner checks,
  remote preflight reconciliation and bounded/paced worker execution. Reading's
  existing outbox is retained. Conflicts pause for review; retry does not force them.
- Two isolated UI checks passed: pending sync/account boundary and existing reading
  round-trip/account boundary.
- First broad foundation run: 434 passed, one localhost unauthorized-request test
  encountered Windows connection reset 10053. Targeted extension/foundation rerun:
  **29 passed in 6.14s**. Full rerun: **435 passed in 49.38s**. No product fix
  inferred from one reset. Final atomic config follow-up: **31 passed in 2.30s**.
- Companion regression: **10 passed**. Foundation phase's logic/persistence gate
  passed; final release still requires broader visual/package acceptance.
- Existing 3.4 acceptance evidence remains in `EXPANSION.md`; it is not evidence
  for new 3.5 behavior.

## Migration/compatibility notes

- SQLite schema v3 adds `anime_sync`; schema-v1/v2 documents, reading sessions,
  leases and reading outbox remain intact. Existing history JSON is retained.
- Windows configuration now contains a user-bound DPAPI envelope. In-memory
  settings APIs retain their existing shape; tokens are excluded from dataclass
  representations and registered secrets are redacted from technical/activity logs.
- Older desktop builds cannot read this new credential envelope or schema v3.
  Do not describe this as downgrade-compatible. A locked configuration must be
  opened by its original Windows profile; startup explains this and retains data.
- Non-Windows platforms retain existing credential storage until a native secure
  backend is implemented. Extension worker provisioning still requires its existing
  local bridge-token file; it is excluded from packaging.

## Organization implementation

- Shared UI-independent playback reconciliation now lives in `core/playback.py`;
  `ui/playback.py` retains compatible imports.
- `organization.py` combines library, history, reading queue flags, private guides,
  explicit reading completions and local controls. Manual/automatic modes, pin,
  priority, snooze, removal, queue-only completion, ordering and session budgets
  persist per account. Decimal/special chapter successors are not invented.
- `collections.py` validates nested all/any/exclusion rules, manual membership,
  metadata predicates, sort order and appearance preferences. Membership evaluates
  against fresh local snapshots. The rule editor and workspace use existing artwork
  caching and bounded latest-task workers.
- Decision controls extend the existing smart-search dialog and taste engine:
  mood, familiarity, library/catalogue scope, time budgets, exact interpreted
  filters, surprise selection, explanations and queue actions.
- The advanced editor uses one virtual Qt model for five views, multiselection,
  saved filters, local tags/favorites/priorities, collection assignment, and durable
  status/score/removal batches. Local undo is transactional and revision-checked.
  Remote undo is another preflight-checked mutation. Removal requires confirmation
  and has no automatic undo. Missing remote revisions require a refresh first.
- Explicit library batches share SQLite outbox/leases with reading, using a
  separate identity prefix. Conflicts are blocked; retries are paced, durable,
  account-bound and independently reviewable/cancellable.
- New focused organization/editor and existing reading/store/taste checks:
  **32 passed in 3.48s** (before the later 10,000-title undo test).
- Organization UI smoke passes queue loading, collection rule editing, all five
  editor views, multiselection and the decision picker.
- Broad organization regression: **449 passed in 75.93s**. Follow-up core
  organization/editor/reading/franchise/style checks: **44 passed in 8.39s**.
  The 10,000-title local batch and atomic Undo are included.
- Small-window visual checks found a 617px minimum-width editor toolbar and
  unreadable light-theme table headings. Toolbars were regrouped and shared
  theme controls extended to workspace dialogs. Repeated 600px Dark/Light/OLED
  checks and the organization interaction smoke both pass.
- Saved franchise routes now retain bounded display references for queue
  continuations. Older unresolved order IDs stop continuation inference rather
  than fabricating titles; opening and saving a route refreshes its references.
- Collection membership refreshes when the active library loads and every 30
  seconds while its workspace is visible. Hidden workspaces do not scan or fetch.
- Recommendation performance probe, 2,000 synthetic candidates, three runs:
  original median **951.89 ms**; updated median **63.24 ms**. Returned top 40 IDs
  were identical. Change stops diversity selection after the 40 returned results
  instead of sorting unused remaining candidates. This is local benchmark evidence,
   not a general startup/network performance claim.

## Personalization implementation

- Account-keyed Home layouts migrate the previous global order to the initially
  active account. Sixteen registered sections support visibility/order/pinning,
  five presets and display preferences. Local modules share `core/workspace.py`;
  hidden Home modules suppress storage/catalogue submissions. Recommendations
  use the existing catalogue cache and bounded workers with generation guards.
- Upcoming Chapters explicitly reports the absence of a reliable release provider.
  Reading labels and explicit completion evidence survive the shared snapshot;
  older reading records missing `media_type` are typed at the snapshot boundary.
- The account inbox persists deduplicated notifications, read/dismiss/snooze
  state, category preferences and optional quiet-hour desktop delivery. It consumes
  the existing airing timer, durable sync errors, ended queue snoozes, update and
  connection events, and recorded prior-month activity. It creates no second
  schedule fetcher. Existing airing opt-in controls update inbox delivery.
- Command Palette searches local reading, queue, collections, guides and journal
  references alongside anime/history, with `@scope` filters, settings commands,
  account-specific recent commands and existing debounced catalogue fallback.
  Private note bodies are excluded from search previews. Selected collection and
  guide results open their specific workspace. Default navigation is grouped into
  Explore, Library, Activity and App while retaining custom order and hiding.
- Core regression: **458 passed in 72.32s**. Four focused isolated workspace,
  notification/command and airing checks passed. All-module Home smoke also passed
  with 600px Dark/Light/OLED geometry checks.
- Full isolated UI run: **53/54 passed**. The failing regression exposed a stale
  hidden Home activation payload after playback cleared; refresh now updates that
  lightweight payload before the hidden-work guard. Targeted recheck passed, as
  did all-module Home, guide editing and organization checks (**4/4**).
- Phase 4/5 results follow below; their features were not counted toward this gate.

## Watching/reading implementation

- Floating mini companion shares the controller, images and account generation.
  Its display timer stops when hidden; geometry is clamped to available screens.
  It supports pinning, title/queue access, scene capture, tracking pause and
  acknowledged extension-player play/pause.
- Independent scene records retain multiple moments per unit, exact chapter/volume
  labels, page labels, timestamps, notes, tags, source URLs and spoiler flags.
  Existing journal timestamps are copied once per account without deleting or
  changing journals. Capture is available from details, mini, palette, browser
  overlay and configurable **Ctrl+Alt+M**.
- Timestamp restoration is explicit and requires the exact active media, episode,
  source URL and fresh top/player document. Commands expire, are claimed once,
  and report actual player acknowledgement. Older extensions expose no capability;
  other players and arbitrary reader-page restoration remain unsupported.
- Central Off/Standard/Strict policy uses account settings and confirmed progress.
  It covers episode detail/history/continue previews, journal/bookmark notes,
  live/public presence and reading-note reveal. Strict public presence suppresses
  episode/progress/artwork even with custom templates. Reveals remain view-local.
- Broad regression: **464 passed in 59.82s**. Phase 4 focused checks: **59 passed
  in 9.12s** before the final controller command test. Six isolated checks pass
  mini/bookmarks/account boundaries, spoilers, history/continue and all Home modules.
  Real extension-worker routing tests pass normal, stale-document and rejected
  desktop action paths.

## Insights, portability and release acceptance

- Six-chapter cinematic Rewind reuses the existing cross-media analytics model.
  Media/range controls, keyboard navigation, motion preferences and direct HD/4K
  slide exports retain measured/estimated/undated provenance. Sparse ranges state
  that data is missing; there are no inferred completions or invented awards.
- Versioned backups use a bounded ZIP/JSON format and credential-free preference
  allowlist. They include account workspace documents, guides/evidence, saved
  filters/taste, bookmarks/journals, reading sessions and recognized history files.
  Restore inserts missing identities and preserves existing records/files.
  Archive/schema/owner/record validation precedes writes. Tested write failures
  roll back inserted SQLite records and newly created history files.
- Restore does not replay outboxes or Undo jobs. It does not include external
  font/theme-image assets, caches or credentials; portable theme export remains
  available separately. This is additive data recovery, not full-profile cloning.
- Full core suite: **468 passed in 63.43s**. Full isolated UI suite: **57/57 passed**.
  Companion suite: **10/10 passed**. Backup/Rewind follow-up: **4 passed in 2.32s**.
- Post-version-bump extension/controller/backup regression: **44 passed in 6.89s**;
  real extension-worker routing/stale-document checks passed. Two isolated
  Rewind/backup/mini/bookmark/spoiler checks passed after the final visual changes.
  Narrow-window Rewind screenshots were reviewed in light/dark themes.
- Real Chrome and Edge isolated-profile/local-media checks passed authenticated
  overlay commands, cross-origin pause/skip, measured foreground reading,
  document fullscreen, desktop timestamp restoration and desktop play/pause.
  This is not broad third-party streaming-site compatibility acceptance.
- `scripts/measure_workspace.py`, 10,000 synthetic titles, three timed builds:
  **741.79 ms median** shared workspace build; **35.84 MB** peak traced allocation
  for a separate build; **40.59 ms** palette workspace assembly; **44.45 ms** empty
  backup create/read round trip. These are machine-local measurements, not total
  process-memory or production-library guarantees.
- Pre-version-bump PyInstaller bundle passed 54 required-module/source-exclusion
  checks and V3/V2/V1 launch/shutdown with disposable profiles. Visible-window
  startup: **11.04 / 5.72 / 6.02 seconds**, all exit code 0. Final installer
  verification is recorded below.

## Earlier 3.5.0 packaging evidence (superseded by sidebar revision)

- Built with `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build.ps1`:
  Python **3.14.6**, PyInstaller **6.21.0**, Inno Setup **6.7.3**.
- Installer: `installer/AniPresence-Setup-3.5.0.exe`, **44,497,273 bytes**.
  SHA-256:
  `cff4c26ca40b5a2f036bf63dba281e83d8d4417b69dd28a6b1f5ba47f1f05373`.
- Bundle: `dist/AniPresence`. Executable SHA-256:
  `b9c8e6ad2fe2616824cbe808613fc8e61218c1020fcf9e4373b4b20c6b1d8713`.
  Bundle and extracted installer pass all **54 required frozen-module** checks,
  frozen version checks and exact extension-source comparisons.
- **232/232** unpacker entries passed integrity verification. Extracted metadata
  confirms **3.5.0**, the existing AppId, per-user installation directory and
  lowest privileges. Both extension copies contain **1.9.0**. Runtime config,
  bridge credentials, private databases and companion secrets are excluded.
- `installer/update.json` matches the installer version, intended release URL
  and SHA-256. The URL is prepared metadata, not a published release.
- Extracted installer V3 Reading / V2 Guides / V1 Reading startup and orderly
  shutdown passed with disposable profiles, no logged errors and exit code **0**.
  Visible-window times: **12.40 / 5.63 / 5.02 seconds**, respectively. These are
  individual machine-local startup samples, not a comparative benchmark.
- Verification report:
  `C:\Users\tnahe\AppData\Local\Temp\opencode\anipresence-350-final\verification\verification.json`.
  Startup ran only from the disposable extracted copy; the deliverable bundle
  stays free of test-provisioned extension settings.
- Final extension version-consistency regression caught a stale content-script
  diagnostic version. It was corrected, the focused regression passed, and the
  installer was rebuilt before these final byte checks.
- At this earlier packaging gate, all work remained uncommitted. The subsequent
  sidebar request authorizes the local commit/tag; publication remains manual.

## 3.5.1 popup/account/airing follow-up

- Shared branded modal surfaces with static blurred backdrops; redesigned inbox,
  checkable/reorderable dashboard sections and scoped Command Palette.
- Account flyout entry/exit transitions and an indeterminate workspace preparation
  screen. Reduced motion and the low-resource profile disable animation.
- AniList application client secret persists in current-user DPAPI credentials,
  survives account switches/disconnects, and is excluded from backups and redacted.
- Next airing uses poster cards, local broadcast times and timestamp-derived
  countdowns; its repaint timer stops while hidden.
- Episode Evidence / Adaptation Map is removed. `core/migrations/legacy_evidence.py` validates
  archived records for additive backups without exposing editing services.
- Validation: 61/61 isolated window checks passed. Subsequent keyboard/reorder
  and low-profile checks passed. A follow-up native Qt access violation did not
  reproduce in three isolated reruns. Screenshot review covered dark/light/OLED
  dialogs at 820px and 560px plus Next airing.
- Latest non-window suite: 466 passed and one Windows socket-abort failure in the
  existing extension ping test; that test passed on isolated rerun. Credential
  persistence, DPAPI, diagnostic redaction and archived backup checks passed.
- Fresh PyInstaller bundle: 55 required modules, removed-module exclusion,
  runtime-data exclusion and clean V1/V2/V3 startup/shutdown passed. Verification:
  `%LOCALAPPDATA%\Temp\opencode\anipresence-popup-build\verification\verification.json`.
  Bundle executable SHA256:
  `1d73411be296198ee7edd1dd24c0f173572848076812c3de20dea0e09c9438e6`.
- Initial source/bundle acceptance was recorded under `v3.5.0-ui.1`.
  The subsequent `v3.5.1` installer acceptance above supersedes that bundle-only
  packaging status.

## Remaining boundaries

- Reliable chapter-release schedules, arbitrary reader-page restoration, broader
  third-party-player acceptance and physical XInput hardware acceptance remain
  unavailable/unverified.
- Public guide/community infrastructure is outside the current scope following
  removal of Guides. Reviewed automatic classification/adaptation datasets remain
  an earlier expansion gap. Episode Evidence / Adaptation Map is now removed;
  archived evidence remains backup-compatible. Saved franchise watch orders
  remain available.
- Existing individual detail-page episode/status edits retain their immediate
  write/error workflow. Automatic anime progress and explicit bulk edits are the
  new durable queues; do not describe every editing path as offline-capable.
- AniList still lacks atomic conditional mutations. Remote preflight reduces,
  but cannot eliminate, the read/write race. Desktop player confirmation likewise
  validates the active account/documents before dispatch; already-dispatched
  browser actions cannot be recalled.
- Rewind uses recorded activity, not an inferred complete watch/read history.
  Six chapters share one landscape visual system; no video export is implemented.

## Significant modules

Paths below are relative to `src/`; corresponding UI modules retain the existing
controller/worker integration rather than introducing another application state.

| Area | Main modules |
| --- | --- |
| Credentials/configuration | `credentials.py`, `config.py`, `logger.py` |
| Persistence and synchronization | `core/private_store.py`, `core/anime_sync.py`, `core/library_editor.py`, `core/controller.py` |
| Organization | `core/organization.py`, `core/collections.py`, `core/decision.py`, `core/playback.py`, `anime/taste.py` |
| Home and palette | `core/dashboard.py`, `core/workspace.py`, `core/palette.py`, `ui/home_sections.py`, `ui/cinema.py`, `ui/quick_search.py` |
| Notifications | `core/notifications.py`, `ui/notification_service.py`, `ui/notifications.py` |
| Companion/bookmarks/spoilers | `ui/mini_companion.py`, `core/bookmarks.py`, `core/spoilers.py`, `core/player_commands.py`, `core/presence.py` |
| Sidebar/account switcher | `ui/sidebar.py`, `ui/experience.py`, `ui/app.py`, `ui/v3_widgets.py` |
| Rewind and portability | `core/rewind.py`, `ui/rewind.py`, `core/backup.py`, `ui/backup.py` |

Browser actions integrate with `browser-extension/background.js` and `content.js`.
Release checks live in `scripts/check_ui.py`, `scripts/check_browser_overlay.py`,
`scripts/check_package.py` and `scripts/measure_workspace.py`.
