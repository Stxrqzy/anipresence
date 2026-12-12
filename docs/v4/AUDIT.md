# 4.0.0 Community Update — pre-change audit

Historical inventory only. For the current site list and 4.0.1 verification
results, see [Supported sites](../SUPPORTED_SITES.md).

Baseline: `b6eee4aed7aa2f5b7bf9ed2c7ee302aad89af29f` (`v3.6.2`).
This document records source inspection, not live website certification.

## Repository coverage

The tracked-file inventory and Python module/import/symbol scan cover `main.py`,
all of `src`, tests, scripts, browser extension, Companion, Vencord, assets,
documentation and packaging. Generated `build`, `dist`, caches, `node_modules`,
local configuration values and `.dev.vars` are not application source.
No GitHub Actions workflows exist at this baseline.

### Ownership and reuse

| Boundary | Existing implementation | 4.0 consequence |
|---|---|---|
| Orchestration | `core/controller.py`, `worker.py`, `ui/bridge.py` | Keep one detection/tracking pipeline; preserve account generations |
| Detection | `browser/detectors.py`, `cdp.py`, `sites.py` | See exact inventory below; trusted adapters must remain desktop-owned |
| Browser transport | `browser/extension.py`, `browser-extension/{background,content}.js` | Reuse authenticated reports and document-bound commands |
| Credentials | `credentials.py`, `config.py` | DPAPI envelopes stay untouched by extension and reading migrations |
| Privacy | `core/privacy.py`, `spoilers.py`, `ui/spoilers.py` | Reuse epoch tickets, per-capability persistence gates and presentation policy |
| Durable state | `core/private_store.py`, `anime_sync.py`, `library_editor.py` | Account-hashed documents; SQLite schema 4; separate anime sync table |
| History | `recent.py`, `watchlog.py`, `activity_stats.py`, `history.py` | Preserve JSON history; historical position estimates are not watched intervals |
| Anime metadata | `anime/anilist.py`, `details.py`, `tmdb.py`, `tmdb_arcs.py` | Preserve identity and conservative TMDB-only story-arc mapping |
| Background metadata | `core/artwork.py`, `arcs.py`, `ui/tasks.py`, `image_cache.py` | Reuse shared caches, bounded latest-work scheduling and image decoding |
| Library/workspace | `organization.py`, `collections.py`, `workspace.py`, `palette.py` | Remove cross-media branches without discarding anime organization |
| Existing anime experiences | `airing.py`, `anime/taste.py`, `anime/franchise.py`, `anime/music.py`, `journal.py` | Expand existing experiences; do not create parallel implementations |
| UI shells | `ui/app.py`, `cinema.py`, `modern.py`, `sidebar.py`, `v3_*` | Stable page indices currently include Reading at 7; explicit migration required |
| Customization | `theme*`, `fonts.py`, `experience.py`, `touch.py`, `controller_navigation.py` | Preserve V1/V2/V3, artwork, fonts, touch, XInput, TV and account layouts |
| Companion | `companion/src/worker.js`, `public/{app,anilist}.js`, `src/ui/companion.py` | Already queries anime only; no reading endpoints found |
| Packaging | `AniPresence.spec`, `.iss`, `scripts/build.ps1`, `check_package.py` | Current checks require reading modules; update checks with architectural removal |

## Complete detector inventory

Order is executable order in `DetectorRegistry.__init__`. Host patterns below
are exact baseline regex strings, **not** finite lists of live/verified domains.
Patterns lacking a terminal anchor can match unintended suffixes; do not silently
claim these are safe exact-domain permissions for downloaded extensions.

| Priority | Adapter / display family | Actual host matcher | Extraction and special behavior |
|---|---|---|---|
| 0 | `CrunchyrollDetector` / Crunchyroll | `(?:^|\.)crunchyroll\.com$` | Recursive `__NEXT_DATA__` episode/series fields; document-title fallback. Structured blob currently CDP-only, capped at 3 MB |
| 1 | `HidiveDetector` / HIDIVE | `(?:^|\.)hidive\.com$` | `/stream/<title>/<season>/<integer>` then page title |
| 2 | `NetflixDetector` / Netflix | `(?:^|\.)netflix\.com$` | Watch/Watching/pipe title; episode only if explicit. No DRM bypass |
| 3 | `HuluDetector` / Hulu | `(?:^|\.)hulu\.com$` | Watch…Streaming/Online or pipe title; explicit episode only |
| 4 | `GoGoAnimeDetector` / GoGoAnime | `(?:^|\.)(?:gogoanime|gogo-stream|gogoplay)\w*\.` | `/<slug>-episode-N`, then page title; arbitrary mirror suffix |
| 5 | `AniWave9AnimeDetector` / AniWave, 9anime | `(?:^|\.)(?:aniwave|9anime)\w*\.` | Integer `ep` query precedes title episode; `/watch/` slug fallback strips long site token; distinct 9anime display label |
| 6 | `HiAnimeDetector` / HiAnime, AniWatch, Zoro | `(?:^|\.)(?:hianime|aniwatch|zoro)\w*\.` | Integer `ep`, title, then watch slug; AniWatch displays HiAnime; Zoro displays Zoro |
| 7 | `AnimePaheDetector` / AnimePahe | `(?:^|\.)animepahe\.(?:ru|com|net|org)` | `/an/` and `/a/` slug with optional integer episode; title fallback |
| 8 | `MiruroDetector` / Miruro | `(?:^|\.)miruro\.\w+` | AniList ID from `/watch/<id>/<slug>`, `/info/<id>/<slug>` or `/info?id=`; integer `ep`; title fallback |
| 9 | `AniPmDetector` / ani.pm | Exact `anipm.pk`, `ani.nz`, `ani.vg`, `ani.pm`, `www.ani.pm` | HTTP(S), no credentials, port 80/443 only. `/anime/` and `/ani/`; path episode > live DOM ordinal > title; opaque `ep` is never an ordinal; `/ani/` exposes AniList ID; matching live episode title only |
| 10 | `BilibiliDetector` / Bilibili | `(?:^|\.)bilibili\.(?:tv|com)` | Generic explicit page title/episode |
| 11.0 | Generic / Prime Video | `(?:^|\.)primevideo\.com$` | Page title then final path slug |
| 11.1 | Generic / Disney+ | `(?:^|\.)disneyplus\.com$` | Same |
| 11.2 | Generic / WcoFun | `(?:^|\.)wco(?:stream|fun)?\.` | `wco`, `wcostream`, `wcofun` families; same |
| 11.3 | Generic / WatchCartoonOnline | `(?:^|\.)watchcartoononline` | Prefix match; same |
| 11.4 | Generic / KissAnime | `(?:^|\.)kissanime\w*\.` | Mirror-prefix match; same |
| 11.5 | Generic / AnimeTwist | `(?:^|\.)animetwist\w*\.` | Same |
| 11.6 | Generic / AnimeDao | `(?:^|\.)animedao\w*\.` | Same |
| 11.7 | Generic / AnimeKisa | `(?:^|\.)animekisa\w*\.` | Same |
| 11.8 | Generic / GoGoAnime | `(?:^|\.)gogoanime\w*\.` | Redundant fallback retained after bespoke adapter |
| 11.9 | Generic / KickAssAnime | `(?:^|\.)kaa\w*\.` | Prefix family, not a hardcoded `kickassanime` domain |
| 12 | `CustomSiteDetector` | Configured host, escaped with `(?:^|\.)…$` | User name/domain; generic title/slug; after all built-ins |
| 13 | Installed RetroCrush 1.0.0/1.1.0 | Exact `www.retrocrush.tv`; 1.1 adds `retrocrush.tv` | HTTPS 443; `/watch/`; `" | "` title delimiter; explicit episode required; only if installed/enabled |

`AniPmPkDetector` is a compatibility subclass name, **not** another registered
detector. There are 11 bespoke adapters, 10 generic entries (including the
duplicate GoGoAnime fallback), one dynamic custom-site adapter and one anime
package family. `webtoon-associated-reader` is a reading package to archive.

### Cross-cutting detection semantics

- Navigation suppression happens before extraction. A matching navigation page
  returns `None` immediately, rather than trying lower-priority packages.
  AniPM overrides navigation checks to require an episode route/query.
- The first successful matching detector wins; exceptions permit later fallbacks.
- CDP merges the first child iframe video when the parent lacks a video.
  Browser reports retain top-frame metadata and merge video from a reporting
  frame; video expires at 15 seconds, tabs at 45 seconds, bounded to 256 tabs.
- First `<video>` is selected per frame. Multiple-player selection is not
  implemented. SPA metadata is sampled every three seconds and on player events.
- Tab priority is video +10, playing +5, ended −6, loaded +2, visible +4,
  focused +3, with current-host stickiness on ties.
- Manual corrections run after detection. AniPM aliases share correction keys;
  a changed episode clears a mismatched episode title.
- `custom_sites`, `overrides`, integration `enabled` and integration `settings`
  are persistent. No separate built-in disabled-site preference exists in
  baseline source. Overlay exclusions disable overlays, **not** detection.
- No VLC/MPV/MPC/Windows media/Plex/Jellyfin/Stremio detector exists at baseline.

## Reading-removal dependency and data inventory

Dedicated modules: `anime/reading.py`, `browser/readers.py`,
`core/{reading,reading_session,reading_tracker}.py`, `ui/reading.py`.

Shared dependencies (must be converted, not simply deleted):

- `core/media.py`: `MediaKind.MANGA`, `ReadingPosition`; anime journal/bookmark
  validation also uses the reading-named position type.
- Controller owns the private DB path through `reading_tracker.path`; many
  unrelated anime services/UI depend on it. Introduce an independent store path
  before deleting the tracker.
- Controller capture, overlay, bookmarks, presence, account switching, privacy
  transitions, shutdown and synchronization contain reading branches.
- Browser content captures scrolling/interaction data on all pages; background
  merges it. Remove the reading protocol and collection, not just its rendering.
- `private_store.py`: `reading_sessions`, reading sync acknowledgements,
  session methods, reading privacy check. `outbox` is shared with anime bulk
  edits and must not be dropped.
- Mixed documents: `reading`, `journal`, `bookmarks`, `collections`, `queue`,
  `queue_controls`, `library_meta`, `library_edits`, `library_undo_parts`,
  `library_filters`, `workspace`, `franchise_routes`, `notifications`, `taste`,
  `integrations`, legacy `guides`, `guides_revisions`, `guide_progress`, `evidence`.
- Reading-only identity forms include `anilist:MANGA:<id>[:unit]` and
  `library:anilist:MANGA:<id>`. UUID-keyed bookmarks/notifications require body
  inspection. Mixed manual collections/routes/guides/undo batches need selective
  transformations with complete original rows archived.
- Reading preferences include the measurement/presence flags, Reading page
  selection/order, dashboard reading/chapters sections, reading-focused presets,
  queue time estimates, search scope/filter and account taste documents.
- `backup.py` schema 1 serializes reading sessions and validates mixed-media
  documents. Old backup import must archive reading records rather than revive
  them in the active schema.
- Analytics/rewind, organization/decision, palette/smart search, library editing,
  franchise relations, notifications, bookmarks, journal, mini companion,
  dashboard/Home, settings/navigation and details all contain reading branches.
- Legacy evidence/guide validators are currently included in backups and frozen
  modules. Retain recovery outside the active anime model.
- Watchlog/recent JSON, anime sync, accounts, DPAPI credentials, custom themes,
  artwork/font settings and anime-only documents must retain their semantics.
- Never execute pending reading or reading bulk-delete jobs during migration.
  No remote AniList delete/update is part of reading removal.

### Companion findings

Cloud storage contains accounts, encrypted token envelopes, sessions, pairings
and account sync leases. The worker and direct clients request `type:ANIME`.
There are no reading-specific routes or tables to delete. `cleanEntry` currently
accepts a numeric ID without verifying an explicit media type: tighten this
boundary for future continuity payloads. Current continuity is whole-library
snapshots, not watched intervals/device event merging.

## Gaps against the requested SDK and Marketplace

The baseline integration schema permits only two narrow declarative rule types.
It has canonical SHA-256 pins in a shipped registry, account-owned install state,
rollback and two-second runtime reload. It has no independent signed remote
registry, public SDK, selectors, bounded regex engine, package archives, registry
key rotation, permission review, dev imports, CLI or Developer Studio.
Built-ins currently bypass this manager entirely.

The current Marketplace is a modal list with permanent details below it, not
the requested Cinema page. It exposes reading integrations and has no four-tab
layout. Publisher verification/download/rating statistics are not available.

Watch time accumulates position deltas up to 20 seconds, with completion inferred
at 90% position. It does not distinguish elapsed time, speed-adjusted content
coverage, unique intervals, devices or independent viewing cycles.

## Baseline validation

- Fresh core/UI/Companion suites started before application edits; see
  `STATUS.md` for completed results.
- `scripts/measure_workspace.py`: synthetic 10,000 anime titles; median workspace
  746.38 ms, traced peak 36.13 MiB, palette 592.24 ms, empty backup round trip
  47.38 ms. Local observations, not cross-machine performance guarantees.
- Existing verified 3.6.2 installer startup: Cinema 16.61 s, modern 6.86 s,
  classic 6.76 s; all orderly shutdown exit 0 (historical baseline evidence).

## Planned architecture and release gates

1. Isolated, versioned legacy archive with transactional mixed-record transforms;
   recover into a new destination, never silently overwrite live data. Migration
   must finish before any account worker or remote sync starts.
2. One extension manager for official trusted adapters, declarative packages and
   explicit development packages. Only compiled-in identifiers can select a
   trusted adapter; downloaded packages cannot supply code or host regexes.
3. Versioned declarative schemas/runtime, independently pinned signing keys,
   content-addressed verified packages, staged atomic activation, reviewable
   permissions, rollback/revocation, indexed runtime snapshots.
4. Reuse account-aware dialogs/tasks, artwork header/chrome and privacy gates
   for Marketplace and Developer Studio. Studio and CLI share SDK validation.
5. Unified playback events and interval ledger feed existing history, details,
   statistics and continuity; keep imported/historical estimates labelled.
6. Release 4.0.0 only after the requirement matrix, migrations, deterministic
   security tests, UI variants, package contents and installer startup pass.
   External deployment and live provider coverage require separate evidence.
