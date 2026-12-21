# Changelog

## 4.4.6

- Matched episode titles, summaries, dates and stills to the selected anime
  season or part, including releases that span several TMDB seasons.
- Used season posters and release-specific banners for sequels. When TMDB
  combines releases under one poster, AniPresence falls back to the selected
  anime's own cover. Old matches refresh automatically.
- Filtered out unverified streaming lists that repeated Season 1 on sequels.

## 4.4.5

- Restored the original AniList banner for **Bleach (2004)**. With TMDB
  covers selected, Bleach now uses the Season 1 poster. Existing cached
  matches recover automatically. Thousand-Year Blood War keeps its own art.

## 4.4.4

- Restored the 2004 **Bleach** logo, including for cached TMDB matches.
  Thousand-Year Blood War and custom banner logos keep their own artwork.
- Added MyAnimeList posters with AniList fallback. TMDB still supplies
  title logos, backdrops and episode images.
- Added profile-specific MyAnimeList login, a searchable list editor and
  optional automatic episode updates after 90% measured playback.

## 4.4.3

- Fixed missing title logos and repeated series banners on episode cards
  after cache cleanup. AniPresence now downloads missing artwork as you browse
  and reuses the episode names, dates and image links it already has.
- Kept failed downloads eligible for retry after five minutes. Poster grids
  only request posters, and episode lists load stills as you scroll.

## 4.4.2

- The Overview banner now prefers anime logos for playback and featured
  titles. Choose a local logo per anime and account, use TMDB, or keep text.
- Moved Settings to the first item in **⋮** in both navigation layouts.
  The menu uses the active theme, opens and closes with a short animation,
  and supports keyboard navigation. **Ctrl+6** still opens Settings.
- Centered Library and Browse posters, including short search results.

## 4.4.1

- Added a local day/night schedule, live accent previews, text scaling from
  90% to 120%, and corner radius and panel opacity sliders. Display overrides
  leave each profile's saved themes intact.
- Added animated GIF and WebP wallpapers. Motion stops in the background.
  Portable themes include a still frame.
- Shortened the startup transition, reused banner artwork while resizing,
  and improved wheel reversal, trackpad scrolling and library filtering.
  Added loading placeholders to Library and anime details.
- Reduced image memory after minimizing, reused cover accent samples and
  added automatic cleanup of older downloaded covers.

## 4.4.0

- Added a local episode finish time, speed-aware countdown, seekable timeline
  and Bridge playback controls to the dashboard. Added saved-position resume
  and a next-episode prompt for supported links.
- Added animated banner tabs, artwork colors, per-anime backgrounds, banner
  appearance settings and adjustable animation speed.
- Search now highlights matches, previews anime on hover and suggests recent
  searches and trending anime. Manual AniList refresh shows completion.
- Deferred Statistics and Activity log setup, reduced poster repainting and
  cached catalogue metadata and library filter text. Numbered AniList streams
  can supply missing episode names.

## 4.3.1

- Fixed white fringes on the dashboard banner. The playing slide shows the
  episode name, a progress bar and elapsed and total time when available.
- Moved AniList refresh to one spinning header button in both navigation layouts.
  History also refreshes activity, and Statistics syncs list progress.
- Added opening and closing animations to search. Both search and refresh
  respect reduced motion and the low performance profile.
- Shortened startup and reduced repeated work during search and playback.

## 4.3.0

- Type directly in the top bar for instant local results and AniList search.
  Standard buttons, fields and dropdowns now follow Browse across the desktop.
- Overview adds a featured carousel, horizontal shelves, personalized picks
  and drag-and-drop widget editing. Existing account layouts are preserved.
- Hover over a poster or press **P** for a synopsis, rating, genres, trailer
  and quick actions. Loading placeholders, navigation icons and anime sections
  respect reduced motion settings.
- Anime pages have larger banners, embedded trailers and **50 episodes per
  group**. Story arcs, their metadata requests and related settings are retired.
- Customize glass opacity, blur, rounded corners, accent color and wallpaper.
  Portable theme exports include the selected images and effects.
- Notifications now include episode countdowns, premiere alerts and weekly watch
  reports based on measured playback. Choose categories and quiet hours.
- Remap in-app shortcuts, control a compatible browser player from the floating
  mini-player and preview Discord presence edits with sample or current playback.

## 4.2.5

- **Overview → Edit widgets** previews changes to the current account’s
  dashboard. Add, hide, move, pin and resize widgets, then save or cancel.
- Settings keeps search and category filters visible while you scroll.
  Press **Ctrl+F** to search and **Enter** to jump to the next match.
- The current anime’s banner or cover provides a soft background in dark
  and light modes. Turn off artwork, glass or motion independently.
- Browse and Library now use the same poster sizes, hover animations and
  frosted status buttons. The sort filter matches the other controls.
- Page titles use compact, muted lettering. The top bar has more space
  before the wordmark, a centered Settings gear and a single accent line
  for the selected page.

## 4.2.4

- Discord reconnects after a restart, including while idle. Click the status
  indicator for repair, retry timing, and separate Discord and Vencord results.
- Switch between **Sidebar** and **Top bar** in **Settings → Experience**.
  The top bar removes page banners and includes animated navigation, search,
  connection status, notifications and account switching.
- Browse now puts search, filters and poster cards first. Open **Advanced**
  for discovery modes, personalized recommendations and more filters.
- Frosted dropdowns follow the light and dark themes. Library groups
  **Next airing** and **Refresh** together, and **Refresh AniList** sits
  alongside the Watch history heading.

## 4.2.3

- The browser indicator now shows which browser is reporting playback.
  Click it for connection status, detection details and **Repair connection**.
- Bridge 2.2.3 retries after interruptions. The desktop checks the pairing
  file and retries blocked ports automatically, preserving the pairing token.
  Chrome, Edge, Firefox, Brave and Opera use separate tab IDs.
- Remote debugging is now opt-in under **Settings → Detection & Discord**.
  If you rely on debugging, enable the fallback there after upgrading.
- Updated Overview, compact window controls, first-run setup, the Bridge
  popup and Connection settings. Reload Bridge and refresh playback tabs
  after upgrading. See [Browser playback](docs/v4/GUIDE.md#browser-playback).

## 4.2.2

- Recover automatically when Windows reserves the saved Bridge port or
  another application is using it. AniPresence saves the working port and
  updates the installed extension's pairing file.
- Bridge 2.2.2 checks the connection even when only a new tab is open. The
  desktop shows when Bridge is connected and waiting for a video. Idle
  checks send no page data and do not advance playback.
- Reload Bridge and refresh watching tabs after upgrading. For separately
  paired copies, see [Browser playback](docs/v4/GUIDE.md#browser-playback).

## [4.2.1](docs/RELEASE_4.2.1.md)

- Open anime details for a full-width banner, library status menu, episode
  check marks, upcoming air times and portrait galleries for cast and crew.
- Search previous AI Assistant chats and browse recommendations in the conversation.
- Run automatic episode checks from Extensions → Health. Unsupported sites
  are skipped. Uninstalling a local detector also removes its Developer
  snapshot without deleting the original project folder.
- Retire Journal, Smart Episode Timeline, spoiler controls, Franchise and
  scene bookmarks. Existing records remain in the profile. Playback handoff
  moves to Cloud Companion settings. Reload Bridge 2.2.1 and refresh open tabs.

## [4.2.0 — The Ecosystem Update](docs/RELEASE_4.2.0.md)

- Search the public Marketplace for detectors, themes, Discord presence presets
  and dashboard layouts. Review permissions and the active profile on Windows.
  Community extensions still require a valid signed catalogue and package digest.
- Manage extensions in Installed, Updates, Health and Developer. Diagnose
  extraction failures, export a sanitized report or build a declarative detector
  from an authorized browser inspection with Bridge 2.2.0.
- Fix intermittent Windows connection resets on Bridge ping and rejected POST
  requests so clients can read the response status.
- Save, export and import creative packages. Preview or edit a design before
  applying it to an account.
- Ask AI Assistant to compare anime, explain recommendations or plan a session.
  Use local data, AniList or optional Gemini. History is local to each profile.
- Standardize on Cinema. Convert eligible Custom Detection Sites into local
  extensions and retain the source list in the private recovery archive.

## [4.1.3 — Darker desktop theme](docs/RELEASE_4.1.3.md)

- Reduce the accent tint of Dark backgrounds, cards and controls.

## [4.1.2 — Multi-account desktop pairing](docs/RELEASE_4.1.2.md)

- Pair multiple desktop profiles in one Companion browser and switch libraries.

## [4.1.1 — Companion sign-in](docs/RELEASE_4.1.1.md)

- Update Companion sign-in handling and hosting instructions.

## [4.1.0 — The Connected Experience Update](docs/RELEASE_4.1.0.md)

- Taste DNA 2.0 adds configurable local ranking, personalized Discovery
  sections, richer feedback and optional Gemini reranking with protected
  per-profile keys and automatic local fallback.
- Left-click the Windows tray icon for playback, status, account switching and
  quick actions. Right-click keeps the native menu.
- Bridge 2.1.0 and CDP share a Netflix watch-page reader. Hold uncertain
  matches for correction and separate coverage by watch identity.
- Cloud Companion 2.0 adds hosted AniList OAuth, multi-account sessions and
  direct list editing. Existing pairing remains available. Hosts must apply D1
  migration 0005 and configure OAuth before enabling direct sign-in.

## [4.0.2 — Community Marketplace](docs/RELEASE_4.0.2.md)

- Connect Extensions to the official signed stable registry. Distinguish an
  empty catalogue from an unchecked, expired, unavailable or offline source.
  Refresh directly in Discover. Keep the 17 bundled adapters and local projects
  separate from downloads.
- Restrict stable package URLs to the official Pages directory and exact
  ID/version filename in addition to signature, domain and digest checks.
- Add community and help menus, online SDK links, template and submission
  instructions, `anipresence-ext resources` and `anipresence-ext prepare`.
- Publish Windows releases on the public main repository again. Migrate the
  former default update URL while retaining custom URLs and check preferences.
- Add current screenshots, a live Marketplace smoke check, and packaged trust
  and updater migration verification.

## 4.0.1 — Extensions

- Replace the Marketplace dialog with a native, account-scoped page. Each tab
  remembers its query, filters, ordering, selection and scroll position.
  Add local artwork, integrated details, session diagnostics and Test Detection.
- Save update preferences automatically. Show signed update progress,
  permission review, playback queues and rollback. Import, validate and reload
  SDK projects from Developer; include the SDK manual offline.
- Reduce the default inventory from 22 to 17. Retire five closed services by
  exact 4.0.0 descriptor hash. Keep modified records and prior uninstall choices.
- Fix title, season and episode matching, navigation previews, host boundaries,
  AnimePahe and WCO redirects. Bridge 2.0.1 and CDP read the selected episode on
  WatchCartoonOnline. Reload Bridge and refresh tabs after upgrading.
  See the [site audit](docs/SUPPORTED_SITES.md) for evidence and limitations.

## 4.0.0 — The Community Update

- Make the desktop, browser protocol and Companion anime-only. Archive old
  reading records, mixed originals, pending jobs and preferences before startup.
  Schema-2 portable backups retain separate recovery data. See [recovery and
  downgrade instructions](docs/v4/MIGRATION.md) before opening an older profile.
- Preinstall 21 official native adapters and the bundled RetroCrush Extension.
  Manage priorities, preferred hosts, settings, versions and conflicts from
  Discover, Installed, Updates and Developer.
- Add signed catalogue verification, offline installed versions, revocations,
  rollback, permission review, optional stable/preview update checks, playback
  deferral and Notification Center events. Public registry roots are unconfigured.
- Add Developer Studio and AniPresence Plugin SDK 1.0.0: five starters, constrained
  extraction, browser inspection, fixture tests, local reload, reproducible
  packages, a CLI and review handoffs. Include local repository and docs scaffolds.
- Add Bridge 2.0 popup, Chromium side panel and Firefox sidebar builds, exact
  player targeting and optional mpv/VLC playback detection.
- Track measured intervals independently of elapsed time and position. Automatic
  progress requires 90% coverage and 90% position. Separate special labels and
  rewatch cycles from numbered first-watch progress.
- Add private episode/arc feedback, Anime Universe, Taste DNA, Radar, optional
  achievements, soundtrack collections and explicit seven-day position handoffs.
  Companion hosts need migration `0004_continuity.sql` and the updated Worker.
- Reduce repeated catalogue work and workspace construction cost. Harden Qt
  task delivery, list cleanup and deferred pagination during navigation and close.

See the [4.0 guide](docs/v4/GUIDE.md) and [verification ledger](docs/v4/STATUS.md).

## 3.6.2 — TMDB story arcs and compact episode cards

- Replace bundled wiki arc mappings and the correction editor with TMDB Story Arc
  Episode Groups. Preserve source names, order, IDs and nonconsecutive membership;
  compare competing collections and leave ambiguous episodes unassigned.
- Share one asynchronous, persistent service for episode grouping, current/adjacent
  arcs, membership-based progress, completion and optional Rich Presence variables.
- Add configurable airing/completed/negative cache lifetimes, request deduplication,
  bounded exponential retries, Retry-After handling and stale-cache fallback.
- Apply spoiler controls to arc names, descriptions, actual artwork source episodes,
  episode children, tooltips and presence. Existing presets are preserved.
- Fix cinematic episode-card stretching and the narrow episode-range selector.
- Verify live type-5 retrieval and entry mapping for all nine requested anime;
  see [coverage, architecture and verification](docs/V3_6_2.md).

## 3.6.1 — Restore details loading from saved libraries

- Fix cinematic details stopping at “Loading anime details…” when saved AniList
  library tags contain objects rather than plain names. This previously prevented
  the details request, episode list and bundled arc lookup from starting.
- Accept both saved tag objects and fetched names, ignore empty tag values, and
  show the anime's release status rather than its personal library status.
- Keep ongoing shows' known episodes available using cached/fetched airing
  information, current episode and progress when no final total exists. Bundled
  arc coverage supplements that evidence without truncating later episodes;
  uncovered episodes remain unclassified.
- Add regression coverage for the reported Hunter × Hunter / One Piece saved-entry
  format, both details implementations, offline fallback and repeated rendering.

See [3.6.1 verification](docs/V3_6_1.md).

## 3.6.0 — Privacy, organization & touch

- Shared arc/saga navigator for V1/V2/V3 with inclusive, discontinuous episode
  ranges, watched counts, current-arc expansion, cached TMDB previews, spoiler
  shielding, remembered account view preferences and local JSON corrections.
  Licensed offline coverage: One Piece through episode 1155, original Bleach,
  and Hunter × Hunter (2011). Missing coverage stays unclassified.
- Account-owned Integration Marketplace with exact-hash reviewed packages,
  compatibility/revocation checks, transactional lifecycle actions and
  constrained anime-title / associated-reading rules. Two integrations ship
  offline; catalogue changes arrive with application releases.
- Account-scoped Incognito policies and expiration; capture boundaries,
  stale-work epochs, outbound guards, independent history/statistics flags,
  notification/log suppression and a non-media restart boundary marker.
- Native Qt touch scrolling, 44px minimum controls/list rows, long-press context
  menus, automatic modality switching and duplicate-click suppression.
- Reference-style Activity Explorer with four metrics, navigation rail, three
  source-separated chart modes, compact navigation, bounded day/title batches,
  search, JSON/CSV/HD/4K exports and cinematic Rewind.
- Additive SQLite schema 4 preserves existing reading sessions and supports
  independent history/statistics visibility. Backups include new preferences,
  arc corrections and reviewed integration state.
- No new runtime dependencies; bundled browser extension remains 1.9.0.

See [v3.6 acceptance and limitations](docs/V3_6.md).

## 3.5.1 — Workspace UI polish

- Reference-style Notifications, Customize Dashboard and Command Palette with
  branded rounded surfaces, blurred backdrops and keyboard controls.
- Animated account flyout and branded account-switch workspace loading screen,
  respecting reduced motion and the low-resource profile.
- Save the AniList client secret using protected credential storage and reuse it
  across account sign-ins; exclude it from backups and redact it from diagnostics.
- Poster-based Next airing cards with local broadcast times and live countdowns.
- Removed Episode Evidence / Adaptation Map; existing records remain archived
  and supported by additive backups.

## 3.5.0 — The Intelligent Experience

- Reference-style compact/expanded sidebar, centered avatars and properly laid-out
  labels; Settings and Activity log remain fixed above the account button.
- Redesigned keyboard-accessible account flyout with avatars, active selection,
  accurate connection status and add/connect/settings actions.
- Removed Guide Studio, its Home section, search results and queue suggestions.
  Existing guide records remain archived and included in additive data backups.

- Shared anime/reading Smart Queue, session budgets, Smart Collections, backlog
  controls and explainable deterministic decisions.
- Five-view advanced library editor, saved filters, bulk local/remote operations
  and conflict-aware Undo.
- Account Home layouts, presets and lazy modules; durable Notification Center;
  expanded scoped Command Palette and grouped navigation.
- Floating mini companion, account Spoiler Shield, independent private bookmarks
  and acknowledged, document-bound extension player actions.
- Bundled browser extension 1.9.0; reload the extension and existing tabs to
  enable the new player capabilities.
- Source-labelled cinematic Rewind with HD/4K exports; credential-free versioned
  backups and additive restore.
- Windows DPAPI credentials, atomic config saves, secret redaction, SQLite-v3
  durable anime progress and shared paced bulk synchronization.
- Fixed legacy reading records lacking a media-type field; exact decimal/special
  labels remain intact. Improved recommendation ranking work for large candidates.

See the [user guide](docs/INTELLIGENT_EXPERIENCE_USER_GUIDE.md) and
[acceptance ledger](docs/INTELLIGENT_EXPERIENCE.md) for evidence, migrations,
boundaries and packaging status. Publication is manual.

## 3.4.0

Reading tracking, private Guide Studio/journals, cross-media insights, browser
overlay, episode evidence and experience controls. See
[3.4 release notes](docs/EXPANSION.md).
