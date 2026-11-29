# AniPresence 3.4.0

## Delivered

- **Reading:** account-scoped library, AniList import, explicit integer/status
  sync with durable conflict-aware retries, decimal/special chapter labels,
  private notes, queues, destinations, foreground measurement and opt-in presence.
  Full-library filtering precedes pagination; completion and rereads are explicit.
- **Details:** paginated people/credits, exact AnimeThemes edition mappings,
  spoiler controls, private journals/bookmarks, cross-media franchise navigation,
  and private cited classification/adaptation spans.
- **Guides:** mixed-media local Guide Studio, ranges, optional sections,
  reordering, progress overrides, revision restore, forks and validated JSON sharing.
- **Browser:** authenticated document-bound overlays, cross-frame playback,
  bookmarks, details, theme/position/site preferences, validated AniSkip intervals
  and opt-in automatic skipping with title exclusions.
- **Insights:** combined anime/reading activity, measured/estimated provenance,
  ranges, day/source and title drilldowns, genre allocation, transparent Wrapped,
  JSON/CSV and independent HD/4K Wrapped/chart image exports.
- **Discovery:** visible deterministic search interpretation, separate account-
  scoped anime/reading taste, editable genre preferences, reversible feedback and
  queue pickers with known anime runtime budgets.
- **Experience:** V3 dashboard section customization and Continue Reading,
  portable themes, sidebar mode/order/visibility, settings search, command palette,
  resource profiles, TV controls and opt-in Windows XInput navigation.
- **Sites:** strict shared support for the explicitly supplied anipm.pk, ani.nz,
  ani.vg and ani.pm domains, cross-domain corrections and explicit destination changes.

## Upgrade and compatibility

Existing configuration, anime history, watch logs, theme/font choices, account
tokens and V1/V2/V3 layouts are preserved. New private data uses additive
`private.sqlite3`, schema v2; back up app data with AniPresence closed. There are
no new runtime dependencies: SQLite and XInput access use Python's standard
library. Private notes/evidence/guides/reading measurement are local, while only
explicitly selected AniList progress/status fields sync.

Reload the **1.8.0** browser extension and existing tabs. Reading measurement,
reading presence, overlays, AniSkip and automatic skipping are opt-in. The existing
cloud companion deployment remains 3.1.1; this release does not deploy cloud changes.

## Remaining requirements and limits

The complete requested expansion is **not finished**. Public guide accounts,
publishing/search/moderation, automatic classification/adaptation datasets, reading
release schedules, broader reader adapters/page restoration, richer Wrapped
templates and arbitrary custom widgets remain unavailable. Source claims are
user-cited rather than automatically verified. AniList offers no atomic remote
compare-and-set, so an edit during the network mutation remains a provider limit.

Chrome and Edge pass local-media cross-origin playback, seek and document-
fullscreen checks. Actual third-party player behavior, native-video fullscreen
overlays and physical XInput hardware remain unverified.

See [the engineering ledger](EXPANSION.md) for architecture, tests, provider
investigation and release evidence; see [the user guide](EXPANSION_USER_GUIDE.md)
for controls and workflows.

## Local release evidence

- Broad regression: 417 passed; subsequent numeric-reader/controller checks:
  51 passed; private-store/migration checks: 5 passed (overlapping counts).
- Isolated full-window regressions: 49/49 passed. Companion: 10 passed.
- Chrome and Edge real-extension fixtures passed, including foreground reading.
- Installer archive integrity and extracted V1/V2/V3 startup/shutdown passed.
- Installer: `installer/AniPresence-Setup-3.4.0.exe` (44,294,792 bytes).
- SHA-256: `1837ad75e0e87c32134c3f43f49790cda162d04e4c76a9164852ace33af28180`.

GitHub push and installer publication remain manual.
