# AniPresence 3.5 — The Intelligent Experience

## Smart Queue and session planning

Open **Home → Smart Queue**, Library's organization action, or `Ctrl+K` then
`> queue`. Anime and reading share a private account queue. Automatic suggestions
use unfinished playback, saved reading positions, planned/inactive titles and
known saved franchise watch-order continuations. Switch to manual mode in queue rules.

Pin, prioritize, drag, postpone, remove or mark an item **Done in queue**.
These actions do not change AniList progress or completion. A session budget
selects items that fit; unknown runtimes are reported. Reading minutes are a
configurable estimate, not measured time or a prediction from chapter count.
Decimal/special chapter successors are never invented.

**Collections** supports manual membership and nested all/any/exclusion rules,
metadata filters, sorting, appearance, and pinning to Home. **Backlog** explains
unfinished, inactive, paused, prioritized and near-complete suggestions.
Collection membership updates from the active account's local library snapshot.

**Find your next story** adds mood, familiarity, library/catalogue scope, budgets
and deterministic surprise selection. Each suggestion explains its ranking;
catalogue ranking is limited to the fetched candidate set.

## Advanced library editor

Open Library's advanced editor or `Ctrl+K` → `> editor`. Choose poster grid,
compact grid, landscape cards, detailed list or table. Search/filter, save filters,
select multiple titles, assign collections, or change local tags, favorites and
priorities.

Remote score/status/removal batches require the connected account and a current
remote baseline. Removal explicitly confirms. Pending operations survive restarts;
open **Library changes** to review or cancel them. Conflicts pause for review;
retry never forces an overwrite.

Local Undo checks record revisions transactionally. Remote score/status Undo is
another preflight-checked operation. Removal has no automatic Undo. AniList has
no atomic conditional write, so a concurrent change between preflight and write
cannot be eliminated.

## Your Home

**Customize dashboard** saves order, visibility, pinning, size and density for the
active account. Drag sections or use keyboard move controls. Presets: Balanced,
Watching-focused, Reading-focused, Discovery-focused and Minimal.

The editor uses checkable, draggable section cards with display options beside
them. **Save** applies the draft; **Cancel** leaves the saved dashboard intact.

Modules include queue, continue watching/reading, upcoming episodes, recommendations,
recent activity, pinned collections, measured statistics, backlog,
journals, scene bookmarks and trending. Hidden Home modules do not submit their
storage/catalogue work. Upcoming Chapters reports unavailable schedule data until
a reliable provider exists.

## Inbox and Command Palette

The header **Inbox** persists account-specific notifications. Search/filter,
mark read/unread, dismiss or snooze for one hour. Preferences control categories,
optional desktop delivery and local-time quiet hours. Turning on existing Next
airing reminders enables that delivery through the inbox.

Events include announced episode broadcasts, sync errors, expired queue snoozes,
connection/update notices and a prior-month recap when recorded activity exists.
Broadcast times are not promises of streaming availability. No chapter-release
events are fabricated. The app must be running for notifications.

`Ctrl+K` searches local anime/history plus reading, queue, collections,
journal/bookmark references and settings. Use `@reading`, `@queue`, `@collections`,
`@journals`, `@bookmarks`, `@anime` or `@settings` to narrow the source.
Use `>` for commands; recent commands are saved per account. Private note bodies
are not searched. Ordinary unscoped title searches retain debounced AniList fallback.

Inbox, dashboard customization and the palette share branded rounded dialogs
over a blurred background. The palette's scope chips insert search filters;
arrow keys select results, Enter opens them and Escape closes the dialog.

## Next airing

Open **Library → Next airing** for poster cards showing episode numbers, local
broadcast dates and live day/hour/minute/second countdowns. Choose All scheduled,
Next 7 days or Next 24 hours. Countdown repainting stops while the panel is hidden.
Reminder preferences remain per account; use **Back to library** to return.

## Mini companion, Spoiler Shield and bookmarks

Open **Mini companion** from Home, Settings → Experience or the palette.
It shares the desktop controller and image cache. Resize, move, or pin it above
other windows. Closing it stops its display timer; tracking continues through
the main controller. Play/pause requires a matching, fresh player in the bundled
extension. **Pause tracking** is a separate control.

Settings → Experience offers account-specific **Off / Standard / Strict**:

- **Off:** normal presentation.
- **Standard:** configurable synopsis and uncompleted episode title/image/description
  protection; spoiler-marked private notes require reveal.
- **Strict:** episode detail protection even for completed entries, protected notes
  and spoiler-free public presence without episode/progress/artwork.

Reveals are local to the current view. Unknown progress does not count as completion.

**Scene Bookmarks** stores multiple independent moments per episode/chapter.
Capture from details, Reading, mini, palette, overlay or **Ctrl+Alt+M**. Edit
timestamps, exact chapter/volume labels, optional page labels, notes, tags and URLs.
Old journal timestamps are copied once; the original journals remain intact.

**Open saved source** opens its exact saved URL. **Restore timestamp in active
player** requires the same media, episode, URL and fresh browser documents, a
seekable HTML5 video and an acknowledgement. Reload the bundled **1.9.0** extension and
existing tabs after upgrading. Arbitrary reader-page restoration and non-extension
players are unsupported; saved labels remain available manually.

## Rewind

Open Home → **Rewind**, the palette, or the activity explorer's **Open cinematic
Rewind**. Choose Anime/Reading/Combined, year/month/all-time or custom dates.
Move through six story chapters with the buttons or arrow keys. Reduced motion
and the low-resource profile disable transitions.

Rewind separates measured watching/reading, AniList estimates and undated progress.
Rankings use measured time; genre time is apportioned rather than multiplied.
Activity-day/streak counts include dated feed estimates and say so. Missing history
does not generate invented achievements. Export a slide directly at HD or 4K.

## Backup, credentials and upgrades

Settings → Experience → **Backup & Restore** creates a versioned `.anipresence`
archive containing local account records, notes, collections, queues, saved
filters, archived evidence and guide records, bookmarks, reading sessions, history and selected
appearance/workspace preferences. Inspect an archive before restoring.

Restore is additive: existing record identities and history files win. Optionally
restore preferences. Credentials, pending sync/Undo operations, caches and external
font/theme image files are excluded. Export custom themes separately with the
existing portable theme editor. The uncompressed archive limit is 100 MB.
This is a data backup, not a full operating-system/profile clone.

Windows credentials migrate to current-user DPAPI protection with atomic config
replacement. A locked envelope needs its original Windows user profile; it is
retained rather than silently replaced. SQLite schema v3 is additive and retains
existing reading data. Older desktop versions cannot read the new credential
envelope/schema. Credential-free backups require reconnecting accounts on a new
installation. Non-Windows credential storage retains the earlier behavior.

The AniList application client secret is saved in the protected credential store
and reused for subsequent account sign-ins, including after disconnecting an
account. Clear its password field in Settings to forget it. It is excluded from
data backups and redacted from diagnostics.

Automatic anime progress and explicit bulk edits are durable. Existing individual
detail-page status/episode edits report failures directly and retain their
pre-existing immediate-write behavior; they are not an offline editing queue.

## Sidebar and accounts

Choose Responsive, Compact icons or Expanded labels in Settings → Experience.
The compact rail centers icons and the account avatar. Expanded mode uses grouped
labels; long account names are elided rather than overlapping the subtitle.
Settings and Activity log always stay at the bottom, above the account button,
including after changing the order or hiding main pages.

Click the account button to open **Switch Accounts** beside the sidebar. It shows
the active selection, profile avatars and Connected/Public/Local status. Select a
row to switch, or use Add / connect account and Account settings. Arrow keys and
Tab move focus, Enter/Space activate, and Escape closes the flyout.

The flyout animates open and closed. Switching shows a branded “Preparing your
workspace…” screen during local account preparation; its activity bar is
indeterminate. Reduced motion and the low-resource profile disable transitions.
Episode Evidence / Adaptation Map has also been removed; older private records
remain archived and supported by backups.

Guide Studio has been removed, including its navigation, Home section, palette
results and automatic queue suggestions. Saved dashboard preferences omit the
retired section; existing guide records remain archived for backup compatibility.

## Shortcuts

| Shortcut | Action |
| --- | --- |
| Ctrl+K | Command Palette |
| Ctrl+B | Sidebar visibility |
| Ctrl+Alt+A | Show/hide main window |
| Ctrl+Alt+P | Pause/resume detection |
| Ctrl+Alt+X | Clear presence |
| Ctrl+Alt+N | Existing next-episode action |
| Ctrl+Alt+M | Capture current scene bookmark |
| Left / Right in Rewind | Previous/next chapter |

Global shortcuts can be changed in Settings → Keyboard shortcuts. Existing
provider limitations and physical-controller acceptance gaps remain documented
in the [3.4 guide](EXPANSION_USER_GUIDE.md) and
[3.5 acceptance ledger](INTELLIGENT_EXPERIENCE.md).
