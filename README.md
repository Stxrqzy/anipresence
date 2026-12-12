# AniPresence

AniPresence tracks anime playback in your browser, mpv or VLC on Windows.
Keep a private episode timeline, sync progress with AniList and optionally show
what you're watching on Discord. Browser tracking uses the HTML5 player through
AniPresence Bridge or Chromium's DevTools Protocol.

---

## Features

### Version 4.0.1 · Extensions

- **Extensions** opens a full page from the sidebar, Classic tabs or `Ctrl+K` → `> extensions`.
  Discover adapters, manage Installed versions by account, review Updates and
  build local projects in Developer Studio with the [Plugin SDK](docs/sdk/1.0.0/README.md).
  Use **Test Detection** on an open Bridge video to check extraction without
  starting a tracking session. Enabled means selected, not verified working.
- **17 bundled Extensions** include 16 native adapters (one for custom sites)
  and RetroCrush. See [supported sites and verification limits](docs/SUPPORTED_SITES.md).
- **Smart Episode Timeline** shows measured viewing, gaps, bookmarks and
  available skip intervals. Start a separate rewatch, rate an episode or TMDB
  arc, or share a position through a compatible paired Companion.
- **Anime Universe** connects titles in your library. Explore Taste DNA,
  AniList Radar, optional achievements and saved AnimeThemes tracks.
- **Bridge 2.0.1** adds selected-episode detection on WatchCartoonOnline. Reload the browser
  extension and refresh existing tabs after upgrading.

**Before upgrading:** close AniPresence and copy `%APPDATA%\AniPresence`.
4.0 is anime-only. On first launch it moves legacy reading data into a separate
local archive without editing AniList reading lists. Keep the `legacy` folder
with the profile. 3.x cannot open the upgraded database.

[4.0 user guide](docs/v4/GUIDE.md) · [Recovery](docs/v4/MIGRATION.md) ·
[Validation and limitations](docs/v4/STATUS.md) · [Community setup](docs/community/SETUP.md).
The local build includes official Extensions and local development tools.
The public registry, add-on signing and hosted Companion upgrade require deployment.

## Earlier releases

### Version 3.6.2 · TMDB story arcs

- **Story arcs** use TMDB type-5 Episode Groups, with explicit episode membership,
  conservative AniList-entry mapping, grouped/list navigation and account-aware progress.
- Future arc names, episode stills and descriptions respect Spoiler Shield.
  Optional Rich Presence placeholders never change existing presets.
- Shared asynchronous TMDB caching supports configurable expiry, retry/backoff and
  offline results. Missing or uncertain coverage keeps the ordinary episode list.
- Cinematic episode cards stay compact with loaded metadata.

See the [architecture, live anime coverage and release report](docs/V3_6_2.md).

### Version 3.6 · Privacy, organization & touch

- **Extensions Marketplace** in Settings → Experience and Command Palette:
  reviewed declarative detectors with install, update, rollback, enable/disable,
  reinstall, reset and uninstall.
- **Incognito** from the header, tray, mini companion, Command Palette or
  configurable `Ctrl+Alt+I`: independent sharing/recording controls and expiration.
- **Touch Automatic / Always / Never**: native kinetic scrolling, larger targets,
  long-press menus and preserved mouse/keyboard interaction.
- **Activity Explorer**: reference-style modal, source-separated charts,
  responsive navigation, bounded history lists and all existing exports/Rewind.

Read the [3.6 guide and acceptance report](docs/V3_6.md) for coverage, privacy
semantics, migrations, measured performance and remaining hardware/live-service
checks. The [integration developer guide](docs/INTEGRATIONS.md) documents the
constrained package format and review process.

### Version 3.5 · The Intelligent Experience

Smart Queue and session budgets, Smart Collections, backlog decisions, a five-view
bulk library editor, account Home layouts, Notification Center and scoped Command
Palette extend the watching workflow. A floating mini companion,
account Spoiler Shield, independent scene bookmarks, cinematic Rewind and
credential-free backup/restore complete the workspace.

The redesigned sidebar has centered compact icons, grouped expanded labels and
bottom-pinned Settings/Activity log controls. The account flyout shows avatars,
connection states and account actions. Guide Studio has been removed in 3.5;
previous guide records remain preserved as archived data.

Windows credentials use current-user DPAPI. Automatic anime progress and explicit
bulk edits use durable account-bound synchronization with conflict review.

See the [3.5 user guide](docs/INTELLIGENT_EXPERIENCE_USER_GUIDE.md),
[changelog](CHANGELOG.md) and [acceptance ledger](docs/INTELLIGENT_EXPERIENCE.md)
for shortcuts, migrations, measurements, known boundaries and packaging status.
Publication remains manual.

### Version 3.4 · Reading, guides & experience expansion

Version 3.4 introduced reading tracking, local Guide Studio (removed in 3.5), private journals,
credits/music, authenticated browser overlays, combined insights, explainable
search and experience customization. GitHub publication is a separate manual step.
Read the [user guide](docs/EXPANSION_USER_GUIDE.md) and
[implementation/acceptance ledger](docs/EXPANSION.md) for usage, tests, provider
boundaries and outstanding work.

### Version 3.3 · Episode reminders & detection diagnostics

**Library → Next airing** shows upcoming episodes from the active account's
Watching list, with local broadcast times and live countdowns. Choose the next
24 hours, seven days, or all scheduled episodes; open an entry to see its details.
Schedules refresh every 15 minutes while the app runs, with a manual refresh and
cached/error states when AniList is unavailable. Unannounced dates appear once
AniList publishes them; broadcast times can differ from streaming availability.

Desktop reminders are **off by default**. Enable them in Next airing and choose
at airing time, 15 minutes before, or one hour before. Preferences and delivered
episode records are account-scoped and survive restarts. AniPresence must be
running (including in the tray), and OS notifications must be available. Recently
missed airings have a ten-minute grace period; schedules older than two hours
must refresh before sending reminders.

**Settings → Detection diagnostics**, also accessible through **Detection &
Discord → Open detection diagnostics…**, shows the detection source, selected
player, detected title/episode, AniList match confidence, last poll, and separate
Discord RPC/Vencord delivery states. Actionable explanations distinguish paused
detection, missing browser/video, unsupported pages, lookup failures, and hidden
presence. The panel reads live state without issuing extra network probes.
Extension reports are labelled “Extension browser” because the bridge does not
identify which installed browser submitted them.

### Version 3.2 · Franchise navigator & presence studio

Open an anime's details and select **Franchise** to explore its relationship map,
release order, and AniList-derived story order. Completed titles are highlighted.
Use **My watch order** to drag or move titles into your own curated route and save
it per account. Large franchises load in bounded batches with **Load more**.
Alternate versions, side stories and compilations remain labelled; AniList's
prequel/sequel order is a guide, not an official viewing recommendation.

**Settings → Detection & Discord → Open presence designer…** previews the same payload
renderer used by Discord and Vencord. Customize watching, paused, rewatching and
spoiler-free layouts, text placeholders, timers and buttons. Choose library
titles for per-anime public HTTPS artwork overrides. **Apply design** saves the
draft for the next playback update; closing without applying leaves settings
unchanged. Existing visibility controls still apply.

Library filters now have full-height rounded tabs, status icons, count badges,
theme-aware selected/hover states and keyboard focus.

Local recent history is now account-scoped, including continue-watching inputs.
Switching profiles flushes pending watch time to its owner and resets playback
samples; stale background results cannot record against the new account.
On upgrade, legacy entries are assigned only when exactly one account's local
episode log identifies the owner. Unassigned/ambiguous entries stay under
**Default**. The original `recent.json` is retained. Default-profile recordings
are no longer moved into the next account automatically.

### Version 3.1.1 · Atmospheric themes & connection fix

The eight themes now use matching landscape banners and portrait sidebar art,
with quiet tinted surfaces and readable navigation. **Settings → Appearance &
fonts → Atmospheric artwork → Customize…** lets you name, preview, save, edit,
duplicate and delete custom themes with your own accent, top banner and sidebar.
Imported images are copied into app data and stay available after the originals
are moved. Theme artwork stays in place during playback.

Cloud companion Connect now validates AniList directly from the desktop.
Paired browsers also contact AniList directly, avoiding AniList's block on
Cloudflare server requests. Cloudflare continues to provide encrypted credential
storage, single-use pairing, account-isolated preferences and sync leases.
Custom desktop theme images remain local.

### Version 3.1 · Discover & cloud companion

Version **3.1.0** adds seasonal browsing, local-time weekly airing schedules,
studio and genre collections, and a trailer-enabled Discover spotlight.
**For you** now learns from AniList ratings, dropped titles, favorite/avoided
genres and **More like this / Not interested** feedback, with explanations for
each recommendation. Preferences are scoped to the active account.

The optional **Cloudflare Workers + D1 companion** brings your library, episode
progress, airing calendar and preferences to a responsive web/mobile app. Pair
through **Settings → Cloud companion · Phone & web**; the desktop can then be
offline. The hosted companion is at
[anipresence-companion.tnahexy.workers.dev](https://anipresence-companion.tnahexy.workers.dev).
You can also deploy to your own free-tier Cloudflare account using the
[companion setup guide](companion/README.md).

The activity log has a compact event timeline, daily summary, pause/resume,
search and date/type filters, event details, CSV export and a separate technical
log viewer. Header/content alignment and rounded details panels improve page
spacing across layouts.

### Version 3.0 interface

Version 3.0.12 unifies the **V2/V3 illustrated sidebar**, including its logo,
navigation styling and account controls. Sidebar transitions respect the motion
setting. Consistent page gutters, rounded controls, visible dropdown arrows and
keyboard focus outlines improve spacing and usability across layouts.

Episode artwork has a clickable **watched/unwatched control**. Changes are saved
to the connected AniList account, with **Undo** after confirmation. AniList uses
cumulative progress: marking episode 6 watched marks through 6; marking it
unwatched moves progress back to at most 5. Undo restores the previous list state
and refuses to overwrite a newer external progress change. Manual corrections
preserve measured watch-time history.

Quick search now displays **poster artwork** with cached asynchronous loading.
Browse loads additional pages as you scroll, shows artwork placeholders while
loading, and displays a **Retry** button only when a request fails.

Version 3.0.11 restores **V2's illustrated top bar in V3**, including the selected
scenery and current anime artwork. The **Sidebar** button or **Ctrl+B** hides and
restores the sidebar; the preference persists across restarts.

**Ctrl+K** opens quick search from any page. Library/history matches appear
immediately, including alternate titles; AniList catalogue results follow after
a short typing delay. Use arrow keys and Enter to open details, or Esc to close.
V3 Browse adds **Trending / Airing now / Upcoming / For you**. For you uses up to
four watching/completed AniList titles as recommendation seeds, explains each
suggestion, and excludes anime already on your list.

Watched episode artwork now has a **corner checkmark** matching the completed
badge style. Catalogue/recommendation queries have a bounded ten-minute cache;
rapid searches retain only the latest pending request. V3 defers hidden library
grids and legacy history/statistics lists, batches image repaints, and prioritizes
visible episode artwork.

Version 3.0.10 adds a **sidebar to V3**, with an icon-only rail on narrow windows
and the account menu at the bottom. Artwork has loading placeholders and short
reveals that respect the animation setting. Missing episode stills fall back to
clearly labelled series artwork.

**Continue Watching** now suggests the next unwatched episode after recorded
completion, retains partial replays, and shows resume percentages or a caught-up
state. Episode tiles show watched/resume badges using saved playback and AniList
progress. Details add an **airing countdown**, local airing time, a **Trailer**
action when AniList supplies one, and labelled prequel/sequel ordering.
On narrow windows, anime information can be expanded inline. Related and
recommended posters scroll with the detail page.

**Watch time → All time** includes reconciled list progress and measured playback.
Its chart uses dated activity only, with monthly buckets for long histories;
the heatmap shows the latest year. Measured, estimated and undated totals are
identified separately. Dated ranges show comparison with the previous equal
period, and charts include legends and hover values.

Version 3.0.9 introduces **V3 · Cinema**, a new full-width interface with compact
horizontal navigation, cinematic artwork, larger rounded poster grids, landscape
Continue Watching cards and grouped, searchable watch history.
**Settings → Appearance & fonts** now has a live interface dropdown:
**V1 · Original**, **V2 · Current**, and **V3 · Cinema**. New installations default
to V3; upgrades retain their existing layout preference.

V3 details include a poster/facts rail, episode tiles and episode-number jump,
**Episodes / Related / More like this** tabs, a library-status menu, link sharing
and an AniList shortcut. Recommendations, tags and facts come from AniList;
configured TMDB credentials supply episode artwork and title logos.
The new **Watch time** dashboard offers 30/90/365-day ranges, a large daily
episode/hour chart (weekly hours for the yearly range), an activity heatmap,
weekday activity, library rings and most-watched titles. Range totals use dated,
reconciled activity; completion metrics use measured local playback.

Version 3.0.8 adds **in-app anime details**. Open an anime from Browse, Library,
History, Statistics or Continue Watching to see its backdrop, poster, synopsis,
metadata, episode cards and related anime. Back returns to your previous page.
**Watch / Continue** explicitly opens the streaming destination chosen in Settings.
Episode cards load in groups of 12, including for long-running series.

With a TMDB credential configured under **Settings → Artwork & metadata**, title
logos and episode images/descriptions are downloaded and cached. English logos
are preferred, then language-neutral/Japanese logos; missing logos fall back to
the anime title. **Settings → Appearance & fonts → Use the TMDB anime logo**
also enables logos on Overview. AniList provides the synopsis and related titles.

The sidebar account button now opens a small account flyout. Switch saved
profiles, see which are connected, or **Add / connect account** using browser
login. Each connected account retains its own token, and switching to a public
profile clears the active authentication slot. Disconnect only removes the
selected login. The account button remains available in the narrow sidebar.

Dark and OLED now use neutral surfaces, borders and text without the old violet
glass glow or full-window artwork tint. Accent controls, branding and the
intentional banner artwork retain their colors.

Version 3.0.7 adds **Browse** between Overview and History: a responsive poster
catalogue with AniList search, trending/popular/rating sorting, genre, tag,
studio, year, season, format, release status, origin and minimum-score filters.
Results load in pages, with retry and stale-search protection. Poster badges
share the authenticated Library status menu. AniList does not provide dubbed
audio availability; Origin filters the anime's country of production.

**Settings → Streaming destination** chooses ani.pm (default), Crunchyroll,
Netflix, or a custom HTTP(S) search URL containing `{query}`. Watch actions open
a title search there; a saved episode on the selected domain resumes directly.
History merges matching local/feed episodes, retaining local timing and URLs.
The all-time unique-episode metric includes Watching/Completed list progress
without counting matching playback/feed episodes twice. Date ranges use dated
events only.

**OLED** adds true-black app surfaces. Named accent presets have distinct
illustrated header/sidebar scenery; Midnight Violet keeps its original landscape.
During playback, both banners use the anime's artwork. Status badges use new
rounded-line icons on translucent frosted backgrounds. Statistics has a taller
activity graph and a multi-row title list.

Settings is organised into collapsible sections. **Appearance & fonts** supports
installed fonts and imported `.ttf`/`.otf` files, copied into the app-data folder
so they survive upgrades. The arbitrary-site PWA section, Watch anything, and
manual Launch Chrome button have been removed.

Version 3.0.6 improves **navigation and scrolling** with cached poster cards and
background image decoding, cached History/Statistics data, and lightweight tab
feedback instead of full-page snapshot animations. Artwork arrivals repaint
visible images rather than rebuilding every page. Wheel scrolling is animated,
side scrollbars are hidden, and scrolling over Settings dropdowns or number
fields scrolls the page without editing their values. Open dropdown menus still
scroll normally.

**History** fetches all available AniList feed pages, removing the previous
six-month/1,000-activity limits. The first refresh backfills older activity;
subsequent refreshes merge new entries into the saved full history. Long lists
render in batches as you scroll, with a **Load older entries** button and search
across the whole loaded feed. Separate rewatch events retain their feed dates.
Completion, planning, pause and drop events appear
without invented episode numbers or watch times. High-DPI episode images are
decoded at their display resolution and painted without low-resolution previews.

Click a **Library poster's status badge** (or right-click the poster / press Space)
to choose Watching, Rewatching, Plan to watch, Completed, On hold, Dropped, or
Remove from library. Connect the matching AniList account in Settings to edit.
Changes preserve progress and update the cards/counts after AniList confirms;
failed requests retain the existing status. Removing a list entry keeps recorded
local viewing history.

Version 3.0.5 rebuilds **Library** as a responsive poster grid with status/count
pills, watched progress, status badges, search, genre/year/score/status filters,
and five sort orders: Recently added, Title A–Z, Highest score, Newest year and
Most episodes. Calendar is available from **More → Calendar**; Classic keeps its
list layout. Visible posters load first, with bounded image downloads.

**Settings → TMDB Artwork & Episode Names → Cover source** selects TMDB posters
(with AniList fallback) or AniList posters. Episode names and stills still use
TMDB with either choice. Original-resolution TMDB images and AniList extra-large
covers improve artwork quality, and the main cover fills its rounded frame.
English titles take priority when available. Startup now loads cached account
avatars immediately. Consecutive History episodes sort **descending** within
each day (10 above 9). TMDB lookups now handle both absolute and season-local
episode numbering, alternative titles, and same-name TV/movie matches.

Version 3.0.4 redesigns **Continue Watching** with responsive artwork cards,
episode names, measured progress, remaining time and keyboard-accessible resume
buttons. **Settings → TMDB Artwork & Episode Names** accepts your TMDB API key
or API Read Access Token. With a credential, TMDB posters are preferred across
the app and Rich Presence; episode stills lead the Continue Watching cards.
Unmatched anime, missing images and API failures keep AniList artwork. Metadata
and validated images are cached locally, with lookups off the UI thread.
AniList remains responsible for anime identification and list synchronization.
History includes episode names from the player or TMDB and sorts consecutive
entries for the same anime numerically within each day. The opening screen now
shows just the Orbit wordmark and loading bar.

TMDB matches use titles/aliases and release years; ambiguous remakes or season
matches retain the fallback instead of guessing. Missing playback timing is
shown as unrecorded. This product uses the TMDB API but is not endorsed or
certified by TMDB.

Version 3.0.3 brings **AniList feed episodes into Watch History** in both layouts,
with refresh on page entry and every five minutes while History or Statistics is
visible. Feed rows show list-update dates; local playback timing and watch links
take priority. Matching AniList IDs and normalized title aliases merge duplicate
anime/episode rows, including capitalization differences, without double-counting
imported totals. Clearing or removing feed history persists per account. The
bottom-left profile button now shows the active account's circular AniList avatar.

Version 3.0.2 adds **Refresh AniList** on Statistics and refreshes activity on
opening that page and every five minutes while it is visible. Up to 1,000 feed
entries from the past 183 days are cached per account; failed refreshes keep the
last snapshot. The top-left Orbit wordmark follows the selected accent and light/
dark theme. Windows shortcuts and taskbar use a stable app identity and a dedicated
Orbit icon file; the installer refreshes matching pinned shortcut icons.

Version 3.0.1 aligns the sidebar with the page banners, uses consistent page
gutters, and keeps the Overview preview compact. The Orbit wordmark appears in
the sidebar and opening screens; the transparent purple A-and-swoosh brands the
Windows app, taskbar, tray, and installer.

The Modern interface follows the six page references: violet glass surfaces,
an illustrated header (using the playing anime's AniList banner when available),
a branded sidebar and account shortcut, animated switches, richer library rows
with episode progress and scores, and reorganized Settings cards.

- **History:** search and filter by anime, status and date; group entries by day.
  Up to 1,000 local episodes are retained, alongside available AniList feed episodes.
  Timing is recorded for new playback;
  older entries without timing are not marked completed or given invented progress.
- **Statistics:** weekly/monthly charts, genre share, top anime and date ranges
  combine measured playback with AniList feed estimates. Feed dates are list-update
  dates, and grouped episodes share that date. Estimates use the anime's episode
  duration (24 minutes if unavailable). Known local episodes replace feed estimates;
  overlapping ranges are deduplicated. Legacy logs without episode IDs use a
  conservative same-title/day overlap deduction. Reconciled list totals contribute
  to All time without being added again; undated completion/planning events never
  invent daily playback. All-time episode counts include Watching/Completed list
  progress plus unique recorded episodes beyond it. Rewatches are not counted
  twice. **View all titles** opens detailed lists.
- **Activity log:** persistent local events, text/type/date filters, event details,
  pagination and CSV export. Clear removes the saved activity journal too.
- **Classic** remains available through Settings → Appearance.

- **Real player-state detection** — reads the live `<video>` element with CDP.
  Can also read video state from an iframe's own DevTools target.
- **Supported sites** — see the [adapter and domain matrix](docs/SUPPORTED_SITES.md)
  for metadata sources, legacy status, regional and playback limitations.
- **ani.pm episodes** — reads the active episode from the player heading or
  selected playlist entry, including opaque `?ep=` links and episode switches
  without a page reload. Named episodes show their title beside the episode number
  in Discord, including while paused. After upgrading, reload AniPresence Bridge in your
  browser's extensions page and refresh the ani.pm tab to load the updated reader.
- **AniList identification** — fuzzy matching with multi-term search fallback
  and a disk cache (default 7-day TTL) to avoid hammering the API.
- **Two-way AniList sync** — pulls your AniList list into the Library and Stats
  (the token makes this work for private profiles too) and pushes episode
  progress after 90% measured coverage and 90% playback position; progress is never lowered automatically.
- **Account indicator** — the active AniList account shows its profile picture
  in the sidebar and next to the account selector, so you know whose feed/stats
  you're looking at.
- **Rich Presence** — AniList cover art (highest-resolution variant) as the large
  image, `Watching: <Title>`, `Episode N of M · Next: Ep N+1 · Fri` (episode
  totals + the next airing date, shown when you're caught up), a native playback
  progress bar (hidden while paused, restored at the playhead on resume), and two buttons (*Watch Anime*,
  *Open AniList*).
- **Vencord bridge** — optional broadcast through a Vencord userplugin
  (`vencord-plugin\anipresence\`) so friends see your presence even with an
  unverified Application ID; pick `Vencord bridge` or `Both` under Broadcast.
- **Multiple browsers** — Chrome, Brave, Edge and Opera are supported for
  detection and as PWA launchers (any Chromium that exposes the debug port).
- **Modern chrome** — borderless window with macOS-style traffic-light controls
  (close-to-tray, minimize, maximize), native edge-resize and a themed title
  bar; the app ships with its own logo as the window and tray icon.
- **Auto behaviour** — hides the presence when nothing is playing, shows a
  paused state when paused, auto-launches Chrome with the debugging flag.
- **Desktop UI** — dark PySide6 window with live status, cover art, progress
  bar, controls, recently-watched history and a log panel.
- **Three interface versions** — switch instantly under **Settings → Appearance
  & fonts** between V1's original tabs, V2's sidebar and V3's cinematic pages.
  All layouts support dark/light/OLED themes and AniList browser login.
- **Glass & motion** — translucent panels, soft accent lighting and fine edge
  highlights in both layouts. Navigation uses a lightweight accent-line transition, and
  playback progress eases between updates. Both effects can be disabled in
  **Settings → Appearance**.
- **Refined lists & statistics** — consistent page margins, responsive summary
  cards, a readable activity chart, and two-line anime rows. Selection uses a
  single background highlight; arrow keys and Enter still work. Statistics can
  search all recorded titles and imported lists, and list refreshes preserve the
  selected title and scroll position.
- **New app identity** — a cyan/violet A-and-play symbol with a presence dot,
  shared by the app, tray, splash screen and Windows installer.
- **Continue watching** — a *Next episode* button opens the next episode of the
  current show, and *Copy URL* grabs the page link.
- **Watch stats** — playback time is tracked per title and shown in a stats
  dialog; covers are cached on disk so they load instantly on repeat visits, and
  recently-watched history shows each show's poster thumbnail.
- **Idle presence** — optionally show a "Browsing anime" presence instead of
  clearing it when nothing is playing.
- **Windows 11 Mica** — frosted-glass backdrop (Mica on Windows 11, acrylic on
  Windows 10) with translucent panels and a theme-matched title bar; presence is
  cleared on quit so nothing lingers in Discord.
- **Cinematic backdrop** — dims the current cover art behind the whole window
  for a movie-theatre look (toggle under Controls). Rendered from the largest
  cover variant at display resolution, so it stays crisp on HiDPI screens.
  Pairs with Mica for a frosted-glass key-art glow.
- **Auto accent** — samples a vibrant accent color from the current cover art and
  re-tints the buttons, spinner and tray icon per show. Turn it off under
  Controls (or pick a manual accent) to pin a fixed color.
- **Accent presets** — a curated palette (Spring Bloom, Summer Sunset, Autumn
  Ember, Winter Frost, Cherry Blossom, Midnight Violet, Ocean Depths, Forest
  Dew) is available in Settings → Appearance (the header in Classic); pick a
  preset or "Custom color…" for any color.
- **Continue watching** — the dashboard shows a strip of titles you've watched
  before with a one-click *Resume Ep N* jump straight back to the last spot
  (covers and tooltips included; the current show is hidden from the strip).
- **Rich Presence preview** — a live mockup of your Discord activity card
  (details, state, elapsed clock, buttons) updates under the dashboard as you
  watch.
- **Adaptive tray icon** — the tray logo grows a progress ring around the cover
  while something plays, and the tooltip shows title · episode · elapsed.
- **Global hotkeys** — `Ctrl+Alt+A` toggles the window, `Ctrl+Alt+P` pauses/
  resumes detection, `Ctrl+Alt+X` clears the presence, `Ctrl+Alt+N` opens the
  next episode, and `Ctrl+Alt+M` captures a scene bookmark. All five are **reassignable** from the Settings tab (click a
  shortcut, press the new combination; Esc cancels; Reset restores the defaults).
- **Settings tab** — a dedicated page for global-hotkey assignment, the Discord
  application ID, broadcast method, browser selection and poll interval, plus
  the less-common knobs: minimum match score, AniList cache lifetime, the Chrome
  debugging port, and the paused / no-video presence behaviours.
- **Fresh look** — a remodeled dark/light interface: rounded card system,
  accent-pill tabs, gradient progress, refined chips and buttons.

---

## Architecture

```
main.py                          entry point (arg parsing, Qt bootstrap)
src/
  config.py                      typed JSON config (app data folder)
  logger.py                      console + rotating file logging
  browser/
    cdp.py                       Chrome DevTools Protocol client (tabs + iframe
                                 targets, Runtime.evaluate over WebSocket)
    detectors.py                 per-site extractors + DetectorRegistry
                                 (add a site by subclassing BaseDetector)
  anime/
    titles.py                    slug/title/episode parsing utilities
    anilist.py                   AniList GraphQL client
    matcher.py                   rapidfuzz title matching
    cache.py                     disk cache of AniList results (TTL)
  discord/
    rpc.py                       pypresence wrapper (connect/update/clear)
  core/
    controller.py                orchestrator (poll loop, session tracking,
                                 presence throttling)
    worker.py                    runs the controller on a QThread
    recent.py                    recently-watched history
    watchlog.py                  per-day/per-title watch-time analytics
    hotkeys.py                   global-hotkey spec parsing/formatting
  ui/
    bridge.py                    Qt signals worker -> UI + Qt log handler
    app.py                       PySide6 main window
```

### How detection works

1. Every `poll_interval_seconds` (default 5 s) the controller asks Chrome's
   debugging endpoint for all page + iframe targets.
2. It evaluates one JavaScript snippet per page (and its child iframes) that
   returns `{title, visibility, focused, video: {currentTime, duration, paused,
   ended, readyState, src}}`.
3. The tab with the best score (visible, focused, playing, loaded) wins.
4. The matching site detector parses the URL / page title / `__NEXT_DATA__`
   into `{title, episode}`.
5. The title is matched against AniList (cache first, then search). A
   multi-term fallback (full title → first 3 → first 2 → first significant
   token) handles cases where AniList's strict search rejects the extracted
   phrasing.
6. The result is pushed to Discord, throttled so the RPC pipe isn't spammed.

---

## Limitations

- **Chrome must run with `--remote-debugging-port=9222`.** A normal Chrome
  session is not inspectable. AniPresence can launch Chrome for you (with a
  dedicated profile if Chrome is already running); see below.
- **Discord activity images** must be asset keys or publicly reachable image
  URLs with a file extension. AniList covers qualify; if Discord ever rejects an
  image the app retries without it so text/timestamps/buttons still show.
- **Netflix / Hulu episode numbers** are hidden inside DRM-protected streams
  and are not exposed to the page. The title is extracted from the page title;
  the episode number is shown only when the page title contains something like
  `S1:E7`. Progress still works (the `<video>` element exposes `currentTime`).
- **Sites change their DOM/URLs.** Detectors are intentionally isolated so a
  broken site can be fixed or replaced without touching the rest of the app.
- **AniList coverage.** Obscure or mistyped titles may not resolve; the app
  falls back to showing the raw detected title.
- **Discord must be running** and logged in for Rich Presence to work.

---

## Why can't my friends see my Rich Presence?

Discord only broadcasts Rich Presence to other users for applications it has
**verified** (games, bots, etc.). A regular, self-created application ID is
"unverified", so the presence it sets is visible **only to you** — you'll see
it in your own profile, but friends/other users won't.

To make it visible to others you'd have to get your application verified via
the Developer Portal (Settings → Verification) and meet Discord's requirements,
which is intended for real games/apps and usually won't pass for a personal
anime-tracking tool. Practical workarounds people use:

- **Accept it as a personal-only presence** (works great for your own profile).
- **Use a shared, already-verified app** that exposes RPC and paste its
  application ID into the *Discord Application ID* field instead of your own —
  see "1b. Broadcast to friends".
- **Verify the app anyway** via
  <https://discord.com/developers/applications> → your app → **Verification**
  → *Submit for verification* and provide the requested info. Approval is
  discretionary and typically requires a real public product.

Before assuming it's a verification issue, double-check the other person's
**User Settings → Activity Privacy** (activity sharing must be enabled) and
that they're viewing you in a server/friend list where activity is shown.

---

## Installation

The Windows installer includes Python. For source development with the SDK,
use **Python 3.11+**. For playback, use [Bridge, Chromium, mpv or VLC](docs/v4/GUIDE.md).

```powershell
git clone <this repo> AniPresence
cd AniPresence
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 1. Create a Discord Application

1. Open <https://discord.com/developers/applications> and click
   **New Application** (name it e.g. `AniPresence`).
2. Copy the **Application ID** (top of the page, under *General Information*).
3. Open the app's **Rich Presence → Art Assets** tab (optional but nice):
   - You can upload any assets, but **you don't have to** — AniPresence uses
     public URLs for cover art, so no assets are required.
4. Paste the Application ID into the app's config (below) or into the config
   file in `%APPDATA%\AniPresence\config.json`.

> Note: your Discord account does **not** need to be in the developer team of
> the application for it to use its own Rich Presence. Any application ID
> works with the local Discord client.

### 1b. (Optional) Broadcast to friends via a verified app

A self-made App ID is unverified, so its Rich Presence is visible **only to
you**. To make it visible to friends/other users, paste a **verified**
application's ID into the *Discord Application ID* field instead. Caveats:

- The status line will show that app's name (e.g. `Playing PreMiD`).
- Your Discord account must have authorized that application.
- Using another app's identity is not what Discord intends; it may be
  suppressed, and doing it against an app's wishes could risk your account.
  Prefer getting your own app verified via the Developer Portal if you can.

### 1c. (Optional) Broadcast to friends via the Vencord plugin

Vencord (a client mod) accepts local activity updates that skip Discord's
server-side app verification, so friends can see your presence without
verification. AniPresence ships a small userplugin that bridges its activity
into that channel:

1. Copy the `vencord-plugin\anipresence\` folder into Vencord's
   `src\userplugins\` and rebuild Vencord (`pnpm build`).
2. In the app (Settings → Discord & browser), set **Broadcast** to `Vencord
   bridge` or `Both`.
3. The plugin opens a tiny local server on `127.0.0.1:6339` and dispatches a
   `LOCAL_ACTIVITY_UPDATE` whenever AniPresence posts a new activity, which
   Vencord turns into a presence visible to other users.

The bridge binds to `127.0.0.1` only. If the plugin isn't running, AniPresence
falls back to the Discord pipe automatically (`is_connected` status stays
grayed).

### 2. Prepare the browser

AniPresence needs a Chromium-based browser (Chrome or Brave) exposed on its
debugging port. Pick which one in the UI (`Settings → Discord & browser`) or via
the `browser` config key. Two options:

- **Let the app do it.** Keep `chrome_auto_launch = true` in the config. When
  no debug port is found the app launches Chrome itself:
  - if Chrome is closed → your normal profile is used;
  - if Chrome is already open → a **separate AniPresence window** with a
    dedicated profile is opened (the debug flag is ignored on a running
    default-profile Chrome). Use that window for anime.
- **Manual (recommended for your real profile):** fully quit Chrome, then start
  it once with the flag, e.g.:
  ```powershell
  & "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222
  ```
  Subsequent launches from the taskbar/desktop keep the flag for that session.

### 3. Run

```powershell
python main.py
```

The window shows connection status for Chrome and Discord, the currently
detected anime, and a log. Toggles for RPC / auto-detection and the poll
interval are persisted in the config.

**Background mode**: closing the window minimizes AniPresence to the system
tray instead of quitting (toggle in Controls). The tray menu shows the current
anime, can open it as a site or PWA, clear the presence, or quit for real.
Desktop notifications appear when the browser or Discord connects.

**Correcting a wrong match**: hit "Wrong match?" on the detected-anime card to
set the correct title/episode. The fix is remembered per page, so the same URL
detects correctly next time.

**Recently watched** stays across restarts (`%APPDATA%\AniPresence\recent.json`).
Double-click an entry to view its details, then select Watch, or right-click
for "Open as PWA". Playback time is accumulated per title — open **Statistics** to see your
totals. Covers are cached in `%APPDATA%\AniPresence\covers\`.

**Privacy mode** strips URLs out of the on-screen log (and recent tooltips).

**Interface layout**: **Settings → Appearance → Use modern interface** switches
between Modern (default) and Classic without restarting. Playback, the current
page, unsaved fields, and active login/download operations stay intact. Modern
moves the general controls and account selector into Settings;
extra Now Playing actions are under **More actions**. The sidebar becomes an
icon rail on narrow windows; hover an icon for its page name.

**Glass and animations**: Settings → Appearance has independent switches for
**Glass panels & soft accent lighting** and **Smooth page transitions & playback
progress**. Glass works in both layouts and themes, even without Windows Mica or
cover art. Cinematic mode adds the blurred cover behind the translucent panels.
Transitions animate a small accent line so large settings pages and charts do
not need to repaint every frame. Turning animations off applies immediately.

**Accent color & theme**: in Settings → Appearance (the header in Classic),
pick a preset from the dropdown next to the theme
selector, or choose **Custom color…** to open the picker (either pins the color
and disables auto accent). With **Auto accent from cover art** enabled, the
accent follows the current show's key art instead. The theme can be `Dark`,
`Light`, `OLED` or `System` — `System` follows Windows' light/dark app mode and even
updates live while the app runs. "Compact layout" tightens spacing for smaller
windows.

**Start with Windows** registers the packaged exe in the Windows startup (it
then starts minimized to the tray).

**Backup config** copies `config.json` to your Desktop.

**Launching the detected anime as a PWA**: use the "Launch as PWA" button on the detected
anime card (under More actions in Modern).
the URL is opened in a standalone, tab-less app window of your configured
browser (Chrome, Brave, Edge or Opera) and is detected by AniPresence like any
other tab. If the browser is already running on the debug port the window is
opened directly via CDP; otherwise it is launched with `--app=<url>`.

### Working with a normal (non-debug) browser

By default AniPresence connects over Chrome's DevTools Protocol, which only
works if the browser was started with `--remote-debugging-port`. To track your
everyday browser tabs instead (any window, any profile, no relaunching), use
the bundled extension:

1. Start AniPresence with the browser bridge enabled. The log shows the
   listening port. The pairing token stays out of the log.
2. Open your browser's extension page (e.g. `chrome://extensions` for
   Chrome/Edge), enable **Developer mode**, then **Load unpacked** and select
   the `browser-extension\` folder (or the `extension` folder, when installed
   from the setup program).
3. Open the extension's **Options** page. The port and token are usually
   filled in automatically (AniPresence writes `settings.json` into the folder
   on startup); hit **Test connection** to confirm. Only if you copied the
   folder elsewhere do you need to type them manually. See the
   [Bridge 2.0 instructions](docs/v4/GUIDE.md#browser-playback) for Firefox.

The extension reports the active player back to AniPresence, so tabs you open
normally start showing in your Discord presence. It works alongside the CDP
path: whichever reports first each poll wins, so PWA windows and regular tabs
both work.

The bridge listens on `127.0.0.1` and requires its token on every POST.
Treat the generated `settings.json` as private; never distribute it with a project.

**Troubleshooting**: open AniPresence's **Log** tab — it prints
`browser extension connected (token accepted)` on the first good report, or
`extension bridge rejected a request ... (wrong token)` if the token doesn't
match. If you see the "wrong token" line: press **Reload** on the extension in
`chrome://extensions` (its files change every app launch) so it re-reads
`settings.json`, and confirm the folder you loaded is the one sitting next to
the app you're running (repo `browser-extension\` for a source run,
`extension` in the install folder for a setup-program install). The extension's
Options **Test connection** distinguishes "can't reach the app" (app not
running / different port) from "wrong token".

CLI options:

```powershell
python main.py --config .\config.example.json   # use a specific config file
python main.py --port 9223                      # override the debug port
python main.py --debug                          # verbose logging
python main.py --autostart                      # start minimized (used by Windows startup)
```

---

## Configuration

The app reads `%APPDATA%\AniPresence\config.json` on first run (created with
defaults). All keys:

| Key | Default | Meaning |
| --- | --- | --- |
| `discord_application_id` | `""` | Your Discord application ID (required for RPC) |
| `chrome_debugging_port` | `9222` | Chrome remote-debugging port |
| `poll_interval_seconds` | `5` | Detection poll rate |
| `chrome_auto_launch` | `true` | Launch the browser with the debug flag if needed |
| `browser` | `"chrome"` | Browser to detect/launch: `chrome`, `brave`, `edge`, or `opera` |
| `chrome_path` | `""` | Explicit path to the browser exe if auto-detect fails |
| `anilist_cache_ttl_days` | `7` | How long AniList results are cached |
| `anilist_username` | `""` | Public AniList username used for account lists and stats imports |
| `anilist_sync_enabled` | `false` | Two-way AniList sync: pull your list and push progress after an episode is substantially watched |
| `anilist_access_token` | `""` | OAuth bearer token for the sync account (enables private-list reads and progress updates) |
| `anilist_client_id` | `""` | Public OAuth client ID for browser-based AniList login |
| `show_paused_presence` | `true` | Show a "Paused" presence instead of hiding it |
| `presence_episode_names` | `true` | Include detected episode names in Discord |
| `presence_airing_dates` | `true` | Include the next airing date when available |
| `presence_cover_art` | `true` | Include anime cover art in Discord |
| `presence_paused_label` | `true` | Include the Paused text label (timers still stop when disabled) |
| `auto_check_updates` | `true` | Check at startup and every six hours |
| `update_feed_url` | GitHub latest-release API for `Stxrqzy/anipresence-releases` | HTTPS GitHub release API or custom JSON feed |
| `rpc_enabled` | `true` | Master switch for Discord Rich Presence |
| `rpc_broadcast` | `"discord"` | Where to announce activity: `"discord"` (RPC pipe), `"vencord"` (Vencord plugin bridge), or `"both"` |
| `detection_enabled` | `true` | Master switch for Chrome detection |
| `hide_when_no_video` | `true` | Clear the presence when nothing is playing |
| `min_match_score` | `60` | Fuzzy-match confidence floor (logging only) |
| `theme` | `"dark"` | Interface theme: `dark`, `light`, `oled`, or `system` (follows Windows light/dark) |
| `artwork_theme` | `"Midnight Violet"` | Named preset scenery for the header and sidebar |
| `font_family` | `"Figtree"` | Interface font family |
| `font_path` | `""` | Imported font saved in the app-data fonts folder |
| `overview_title_logo` | `false` | Show a cached TMDB title logo on Overview, with text fallback |
| `streaming_site` | `"ani.pm"` | Destination for anime entries: `ani.pm`, `Crunchyroll`, `Netflix`, or `Custom` |
| `streaming_search_url` | `""` | Custom HTTP(S) search URL containing `{query}` |
| `ui_layout` | `"modern"` | Interface layout: `modern` sidebar or `classic` tabs; switch live in Settings → Appearance |
| `glass_effects` | `true` | Translucent glass panels and soft accent-colored background lighting |
| `smooth_animations` | `true` | Short page transitions and smoothly updated playback progress |
| `accent` | `"#7c5cff"` | Accent color as a hex string |
| `auto_accent` | `true` | Sample the accent color from the current cover art |
| `compact` | `false` | Compact layout (tighter spacing/padding) |
| `minimize_to_tray` | `true` | Close hides to the tray instead of quitting |
| `start_windows` | `false` | Register in Windows startup (packaged exe only) |
| `privacy_mode` | `false` | Strip URLs from the on-screen log and recent tooltips |
| `overrides` | `{}` | Per-page "wrong match" corrections (`url -> {title, episode}`) |
| `idle_presence` | `false` | Show a "Browsing anime" presence when nothing is playing |
| `mica_backdrop` | `true` | Frosted-glass backdrop (Mica on Win 11, acrylic on Win 10) |
| `cinematic_backdrop` | `true` | Dim the cover art behind the whole window (cinematic look) |
| `extension_enabled` | `true` | Enable the localhost browser-extension bridge |
| `extension_port` | `8793` | Port the browser extension reports to |
| `extension_token` | `""` | Bridge token (auto-generated on first run; set it in the extension options) |

Logs: `%APPDATA%\AniPresence\logs\anipresence.log`.

### Two-way AniList sync

In Settings → AniList account & sync, use **Connect AniList** to approve access in your
browser. AniPresence verifies the token's owner, selects that account, and enables
sync. You can also paste an existing token into **AniList access token** and enable
**Keep AniList in sync (two-way)**. Sync runs in both directions:

- **Pull (AniList → app).** Your list is read into the Library and Stats tabs on
  every launch and whenever you press **Sync now**. With a token the read uses
  the authenticated viewer's own list, so it works for private profiles and
  reflects changes you make on AniList; without a token it falls back to the
  active account's public username list.
- **Push (app → AniList).** Automatic progress for a matched numbered episode
  requires both 90% measured coverage and 90% playback position. Seeking ahead
  does not fill gaps. Explicit rewatch cycles stay local. Automatic updates
  never lower progress and retry failed requests.

The token belongs to the account that receives updates; the username selector
only controls the public fallback. The token is stored locally in `config.json`;
do not share it.

#### Browser login setup (once)

Create an application at <https://anilist.co/settings/developer> named AniPresence.
Set its redirect URL to **`http://127.0.0.1:8794/callback`** and paste its public
client ID into the Settings field. If AniList returns **unsupported_grant_type**,
also enter that application's **Client Secret** in the password field. This
selects AniList's authorization-code grant, which exchanges the returned code
for an access token. The secret is saved for subsequent account sign-ins and
protected with current-user Windows DPAPI. Switching or disconnecting accounts
keeps it; clear the password field to forget it. Credentials are excluded from
data backups and bundled releases.
Without a secret, the implicit grant remains available for clients that support it.
Then **Connect AniList** opens your default browser, and the returned token is saved
automatically. Login expires after three minutes and can be cancelled. The
loopback listener only runs during login. The app opens a local launch URL which
redirects to AniList with the complete authorization parameters. Disconnect clears the local token;
access may also be revoked from AniList's settings.

The sync panel shows the verified account, last successful sync, pending episode
updates, and errors. **Retry failed syncs** retries completed episodes even after
you leave their tabs, and refreshes the list. Failed episode updates retry after a
60-second cooldown while the app runs. The pending queue lasts for the current app
session. Progress belonging to another token is never retried under a new token.

### Presence controls and extension diagnostics

Settings → Detection & Discord includes toggles for episode names, next-airing dates,
cover art, and the Paused label. **Keep presence when video is paused** controls
whether the whole activity stays visible. Paused playback never displays a moving
timer, regardless of the label toggle.

Extension diagnostics show the bridge port, last report, background-worker
version, and the reader versions in open tabs. A mismatched worker version calls
for reloading/updating the extension; a stale tab reader calls for refreshing the
anime page. **Open installed extension folder** locates the bundle to load in the
browser. The panel also reports token mismatches and disconnected extensions.

### Automatic update checks and downloads

Update checks begin as soon as the app opens, run in the background, and repeat
every six hours. When a newer stable version exists, a banner appears in the
window; **View update** expands Settings → Updates.
You can disable automatic checks there or re-enable them to check immediately.
The update controls offer **Download installer**
with progress followed by **Install update**. Install launches setup and quits the
running app. Downloads go to `%APPDATA%\AniPresence\updates` and are checked against
the feed's SHA-256 digest when one is supplied.

The default feed is the GitHub latest-release API for `Stxrqzy/anipresence-releases`.
**The repository must be public and have a published release with an installer
asset**; pushing a commit/tag alone does not publish the installer. For private
development repositories, host a public HTTPS JSON feed instead:

```json
{
  "version": "4.0.1",
  "url": "https://your-host.example/AniPresence-Setup-4.0.1.exe",
  "sha256": "<64-character SHA-256 hash>"
}
```

`scripts/build.ps1` creates `installer/update.json` with the installer hash and
the expected GitHub release-asset URL. Publish the installer on release `v4.0.1`
(or the version being built), or upload both files to your own host and adjust
the feed URL. This app does not embed GitHub credentials for private releases.

---

## Building an .exe

Use PyInstaller with the checked-in spec:

```powershell
pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm AniPresence.spec
```

The app will be at `dist\AniPresence\AniPresence.exe`. It reads and writes its
config/logs/cache in `%APPDATA%\AniPresence\`, so the folder is portable.

### Making an installer

`scripts\build.ps1` runs both steps and keeps the version in sync:
the version is read from `src\__init__.py` and injected into Inno Setup via
`/DMyAppVersion`. Run it from PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

This produces `installer\AniPresence-Setup-<version>.exe` — a per-user
installer (no admin needed) with Start-menu/desktop shortcuts and uninstall.
(It also deletes the runtime `settings.json` artifacts from `dist` so the
bridge token is never packaged.)

To step through manually, first build the exe:

```powershell
pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm AniPresence.spec
```

Then compile the Inno Setup script (requires Inno Setup 6,
[jrsoftware.org](https://jrsoftware.org/isinfo.php)) — without the script the
`.iss` uses its hardcoded `MyAppVersion` fallback, so pass one explicitly to
keep it in sync:

```powershell
# e.g. ISCC.exe with Inno Setup installed elsewhere
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" /DMyAppVersion=4.0.1 AniPresence.iss
```

---

## Adding a new website

Choose **Extensions → Create Extension** or start with
`python -m anipresence_sdk init my-site --template html5 --domain anime.example.com`.
Test against local fixtures and review the declared permissions before enabling.
See the [SDK reference](docs/sdk/1.0.0/README.md) and
[submission workflow](docs/community/SETUP.md). Native adapters are part of
the desktop application and require a desktop release to change.
