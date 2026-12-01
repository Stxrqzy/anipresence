# AniPresence 3.4 expansion guide

For 3.5 organization, Home, notifications, mini companion, Spoiler Shield,
scene bookmarks, Rewind and backup/restore, use the
[Intelligent Experience guide](INTELLIGENT_EXPERIENCE_USER_GUIDE.md).
Its SQLite-v3/DPAPI migration notes supersede the older upgrade notes below.
Guide Studio was removed in 3.5. The Guides instructions below describe only 3.4;
previous guide records remain archived and are preserved by data backups.

See [the acceptance ledger](EXPANSION.md) for release verification, publication
status and incomplete areas.

## Reading

Open **Reading**, search AniList, then open a title. Save chapter/volume labels,
status, private notes, a queue flag and an optional reader destination.
`12.50` and special chapter names are retained exactly.

**Refresh AniList** loads and imports one page at a time. Use Next page to continue.
Select the intended account before importing; connected private lists use that
account's token. Local search, status and adult-content filters apply to the entire
saved library before pagination.

Saving is local unless **Sync whole-number progress and status to AniList** is
checked. The displayed remote snapshot helps you review differences. Changed
external progress stops queued uploads; refresh the list, review the local and
remote values, then explicitly save again. Saving with sync unchecked cancels
that title's queued intent. Decimal/special chapter labels are never rounded into
AniList cumulative progress.

**Confirm chapter read** records completion without inventing time. Repeating that
confirmation does not duplicate it. **Record a reread** records an explicit repeat
after the first completion. These controls are separate from AniList sync.

Under **Reading & browser options**, enable foreground measurement and optionally
reading presence. Save an exact reader URL first. The extension recognizes that
association and supported chapter-path variants; it requires a focused visible tab
and recent trusted interaction. Imported progress, idle tabs and scroll jumps do
not generate reading time. Completion suggestions still require confirmation.

## Details, sources and private journals

- **People:** paginated characters, voice actors, language filters and staff.
- **Journal:** title/episode/chapter notes, tags, ratings and timestamp bookmarks.
- **Music:** choose an exact AniList-mapped AnimeThemes edition, load its themes,
  and reveal details when ready. Source and available listening links open in
  your browser. The application does not download recordings.
- **Episode evidence & adaptation map:** enter cited classifications or exact
  episode-to-chapter spans. These are private user-cited claims, not automatic
  verification. Conflicting sources remain separate; absent coverage is unknown.
- **Franchise:** optionally include manga/novels and cross-media adaptations.

**Settings → Experience** offers spoiler protection with separate synopsis,
episode-name, image and description controls. Details have a reveal control.
Spoiler-flagged private journal text is hidden until revealed when protection is on.

## Guide Studio

Create a guide, add anime/reading entries and optional ranges/sections, reorder
them and save a revision. Automatic progress uses the active account's local
library snapshot. Done/skip/not-done overrides affect only the guide.

Load an earlier revision, edit and save to create a new revision. Fork creates
an independent local guide. JSON export includes the saved guide and attribution;
it excludes private journal data and progress overrides. Imported files are
validated and become local forks. Public publishing and moderation are unavailable.

## Browser overlay and skipping

Reload the bundled extension and existing tabs after updating it. Enable the
overlay under **Reading → Reading & browser options**. It appears only for a
confident matched anime or an associated measured reading session.

Controls support player pause/resume, private bookmarks, desktop details,
per-site theme/position and hiding a site. Reset hidden sites from Reading options.
The extension worker authenticates commands; credentials never enter the page.
Page reloads, navigation and account changes invalidate stale commands.

AniSkip metadata and automatic skipping are separate opt-ins; automatic skipping
defaults off. The app checks explicit MAL identity, episode, video duration and
interval bounds. Per-title auto-skip permissions are available in the overlay.
Missing or mismatched timing produces no skip action. Chrome and Edge passed the
isolated local-media checks for cross-origin playback, validated seeking, bookmarks
and document fullscreen. Actual third-party players remain unverified; native
video fullscreen may hide DOM overlays.

## Insights and discovery

Open **Insights & Wrapped** from Reading or Statistics. Choose Anime, Reading or
Combined and a date range. Charts and exports distinguish measured anime,
estimated anime and measured reading. Undated progress appears only in All time.
Select a day/bar for source totals. Titles offers search, pagination and opening
details; Genres apportions measured time across each title's known genres.
Export daily CSV, full JSON, Wrapped PNG or activity-chart PNG. Image exports offer
1920×1080 and 3840×2160 canvases independently of window size. Wrapped labels show
the rule that produced them.

**Find a story / Find a read** understands explicit phrases such as
`short completed fantasy rated 8+ without horror`. The interpreted filters and
remaining title-search text are visible. Recommendations are ranked within the
fetched page. Like/dislike/hide feedback can be undone; reading and anime feedback
are separate. **Edit this media type's taste profile** lets you choose favorite/avoided genres for the
selected media type and account. The queue picker supports an anime runtime budget when duration is
known. Reading duration is not inferred from chapters.

## Customize the app

- V3 **Customize dashboard:** reorder/hide sections or restore defaults.
- **Theme editor:** export/import portable JSON with embedded validated images;
  imports open as drafts before Save & apply.
- **Settings search:** searches labels/options rather than credential values.
- **Ctrl+K**, then `>`: navigation and local command actions.
- **Experience:** responsive/compact/expanded sidebar modes, sidebar order and
  visibility; image-cache budgets; low-resource effects preset; larger TV controls.
  Settings remains reachable when customizing navigation.
- Keyboard: Tab/Shift+Tab, list arrows, Enter and Esc.
- **Enable XInput controller in TV mode:** Windows controllers use D-pad/left stick
  for directions, A to activate, B to close dialogs, and shoulders to move focus.
  Input is handled only while AniPresence is active. Physical hardware acceptance
  is still pending; keyboard-mapped controllers can also use the standard keys.

## Data and upgrades

New account-scoped data is stored in `private.sqlite3` beside existing app data.
SQLite schema v2 adds expiring sync leases; existing JSON watch history/configuration
formats remain. Back up the app-data directory with AniPresence closed. Private
notes, evidence, guides, reading measurement and reading preferences are not
uploaded to the cloud companion. Only explicitly selected AniList integer
progress/status fields sync remotely.
