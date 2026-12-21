# AniPresence 4.4.6

Install from [desktop releases](https://github.com/Stxrqzy/anipresence/releases/latest).
Older clients checking the separate release repository may need a manual
installation once. The former default feed migrates to the main repository.

## First steps in 4.4

- Exit from the tray before upgrading. Reload Bridge 2.2.3 and refresh open
  tabs. All profiles now open in Cinema. Check [migration and recovery](MIGRATION.md)
  if you used Custom Detection Sites.
- Browse the [Marketplace](https://anipresence-marketplace.tnahexy.workers.dev/)
  and review the destination account and permissions on the desktop.
  [Extensions](#extensions) covers installation, updates and diagnostics.
- Open **⋮ → Settings → Appearance & fonts** to manage [themes, Discord presets
  and dashboard layouts](CREATIVE.md). Installing and applying are separate steps.
- Open [AI Assistant](ASSISTANT.md) in the sidebar or top bar. Try “Plan a 60 minute
  session” after refreshing your library. Choose **Library only** to stay offline.

## Quick controls

Open **More actions** (⋮) in the header and choose **Settings**, or press
**Ctrl+6**. Use **↑ / ↓** to move through the menu, **Enter** to choose and
**Esc** to close. The menu also includes Incognito, dashboard customization,
hidden pages and a switch between top bar and sidebar navigation.

![More actions with Settings first](more-actions.png)

In the top bar, hover over an icon for its page name. The accent line marks
the current page. Turn off smooth transitions to disable the menu animation
and keep the indicators stationary between selections.

The **Refresh AniList** icon stays in the header in both layouts. It refreshes
the current account's library and calendar. On **History** and **Statistics**
it also requests recent activity. On **Statistics** it syncs list progress.
The icon spins during a manual refresh and briefly shows a check on success.

During playback, **Overview** shows the episode name when available and
allowed by spoiler settings. The bar shows elapsed and total time when the
player reports both. **Ends at** estimates the local finish time at the current
speed. Pausing keeps the remaining time visible and hides the estimate.
Select the first banner dot to return to playback.

![Dashboard showing the finish time, remaining time and player controls](dashboard-player.png)

With a matching Bridge player, click or drag the bar to seek, use **−10** or
**+10**, or select **Pause**. On supported URLs, **Next episode** changes to
**Up next** in the final minute. Select it to open the episode.
When you choose **Continue** on a saved episode, the desktop waits up to
90 seconds for the same episode, link and duration. It restores the saved
position only if the player is within the first 15 seconds and behind that
position. Sites that open a search page may require manual navigation.

Use **•••** on the banner to set its minimum height, brightness, gradient
strength and ambient color, or choose a background for the featured anime.
Select **Choose title logo…** and **Save** to use a local image for that
anime on this account. Transparent PNG or WebP images work best. The app
keeps a local copy. **Remove logo** restores automatic selection.

For automatic logos, enter a TMDB key or read access token in **Settings →
Artwork & metadata**. The banner shows the title while loading or when no
logo is available. Hover over a logo to read the title. Logos are enabled
on upgrade; turn them off in **Settings → Appearance & fonts** to use text.

**Seasons and parts.** AniPresence uses the release's premiere date and
episode count to find its episodes on TMDB. For example, Episode 1 of
Jujutsu Kaisen Season 2 is “Hidden Inventory” even though TMDB numbers it
25. Your progress and episode numbers still follow the selected AniList entry.

When TMDB groups several releases together, the app uses the AniList cover
and banner for the selected release. A separate TMDB season poster can still
appear when TMDB covers are selected. A sequel can show its full title in
place of a shared logo. Your custom banner, logo and cover settings still apply.
If a match is uncertain, the app leaves missing details blank or shows an
episode number. Open the anime while online to refresh older matches.

If episode cards repeat the series banner after cache cleanup, open the
anime while online and scroll through its episodes. AniPresence downloads
missing images as they come into view. You can keep your existing cache and
TMDB settings. If a download fails, revisit the page after five minutes.
Episodes without a published still can continue to show the series banner.

Use **Settings → Experience** for animation speed, timestamp resume and the
up-next prompt. Low resource mode and disabled smooth animations take priority.

**Ctrl+K** focuses the editable search bar or opens the sidebar's search
dialog. Local matches appear as you type. Use **↑ / ↓** and **Enter** to
open a result, or **Esc** to dismiss. Start a query with `>` for commands
or select `@anime`, `@settings`, `@queue` or `@collections` for local search.
Ordinary queries of two or more characters also search AniList after a pause.
An empty search shows recent searches and trending suggestions when available.
Click a recent term to search again or **Clear recent** to remove saved terms.
Hover over a title to see details without leaving search.

Use **Settings → Keyboard shortcuts** to change these defaults. Select a
shortcut, press the new combination or press **Esc** to cancel. Conflicts
are shown in Settings. Reset restores both in-app and global shortcuts.

| Shortcut | Action |
| --- | --- |
| Ctrl+1 through Ctrl+6 | Overview, Browse, History, Library, Statistics, Settings |
| Ctrl+M | Open the mini-player |
| Ctrl+J | Open Notifications |
| Ctrl+Shift+D | Edit Discord presence |

Pin the mini-player with **Always on top**. Pause, resume, drag the time
slider or skip ten seconds in either direction. Playback commands require
one matching browser player through Bridge. Seeking leaves unwatched gaps
in measured progress. **Pause tracking** pauses detection.

Left-click the Windows tray icon for a compact view of the active account,
playback, Discord status and AniList sync. Choose the account at the top to
switch profiles. **Detection** pauses recognition; only **Pause playback** or
**Resume playback** controls a player, and that button needs one compatible
Bridge target. **Clear presence** clears once; turn off **Presence** for a
lasting change. **Incognito** hides the card's playback details. Escape or
click outside to dismiss. Double-click or middle-click toggles the desktop
window. Right-click opens the native menu.

## Personalize your workspace

- In **Settings → Appearance & fonts**, choose **Scheduled** for automatic
  day/night switching. Set **Light from** and **Dark from** in local time.
  The defaults are 07:00 and 19:00. Overnight schedules work too. Paired
  companions use **System** while the desktop keeps its own schedule.
- Choose **Custom color…** to preview an accent. Accepting a color turns off
  automatic cover matching. Select an installed font or import a TTF or OTF,
  then adjust **Text size** from 90% to 120%. Use the **Corner radius** and
  **Panel opacity** sliders to override the current theme. Drag either slider
  fully left to follow the theme again. **Use theme defaults** restores both
  sliders and 100% text size. These display controls apply across profiles;
  custom themes and accents stay with their account.
- For motion, open **Atmospheric artwork → Customize… → Wallpaper** and
  choose an animated GIF or WebP up to 8 MB and 2.1 megapixels. Save and apply
  the theme. **Smooth transitions** enables playback. Exporting a theme
  includes its first frame. [More about artwork](CREATIVE.md).

![Appearance controls with scheduled light and dark times](appearance-settings.png)

- On Overview, use the arrows to browse featured titles and horizontal rows.
  Starting playback brings that anime to the front. Use **Edit widgets**
  to add **Personalized Recommendations** or **Currently Trending** to an
  older layout. Drag a widget by its handle, use the arrows to move it or
  choose **Hide**. **Add widget** restores a hidden section. **Options**
  lets you pin a section to the top and change its size or density where
  supported. Pinned widgets move within their own group. Choose **Save**
  to keep this layout for the current account, or **Cancel** to discard
  edits. Switching accounts discards unfinished edits. **Customize dashboard**
  (shown as **Layouts** in narrow windows) also offers presets and drag-and-drop.
- In **Settings**, press **Ctrl+F** to search. **Enter** cycles through matches.
  The category menu narrows the search. Press **Esc** in the search box to
  clear both filters and restore the sections you had open.
- In **Appearance & fonts**, **Dynamic anime background** uses the current
  banner, falling back to cover art. Choose a blur, gradient, vignette or
  tint under **Backdrop style**. The background clears when playback clears
  and stays off in Incognito, OLED and Low resource mode. **Frosted glass**
  and **Smooth transitions** control panels and movement separately.
  A [custom theme](CREATIVE.md) can supply a wallpaper in place of playback
  artwork. **Reset** beside Wallpaper restores the playback setting.
- Browse, Library, Related and More Like This use the same poster controls.
  Click the frosted corner button or press **Space** on a focused poster
  to change its list status. Hover briefly or press **P** to preview a
  poster. Open details, watch a trailer when available or add it to a queue.

After five seconds hidden or minimized, the window releases rendered posters
and trims its decoded image cache to 8 MiB. Once per day and shortly after
startup, the app removes downloaded covers older than 90 days and clears
older downloads first above 512 MiB. It keeps the last day's downloads.
This cleanup only scans generated cover filenames in the `covers` folder.

## Episodes and trailers

Open an anime and select a range such as **1–50** or **51–100**. The final
group contains the remaining episodes. Enter an episode number and press
**Enter** to jump to its group, or filter by a known title. Episode groups
replace the story arc view. List and grid views use the same ranges.

**Trailer** opens a YouTube or Dailymotion player using Microsoft Edge WebView2
on Windows. Choose **Open in browser** if the provider restricts embedding.
The app uses the browser directly when the embedded view is unavailable.

## Notifications and weekly reports

Open **Notifications → Upcoming** for local broadcast times and countdowns.
Refresh your AniList library for updated dates. Premiere alerts use scheduled
first episodes from Watching and Planning. In preferences, choose categories,
the premiere notice period, desktop alerts, hidden previews and quiet hours.

**Weekly report** opens the last completed Monday–Sunday week. Use **Next**
for this week or **Previous** for earlier weeks. The report uses measured
playback on this device, with daily totals, a comparison to the same days
last week and leading titles where available. Imported list progress and
estimated episode durations do not add watch time.

## Discord connection

Click the Discord indicator or open **Settings → Detection & Discord**.
Press **Ctrl+Shift+D** to preview draft text, artwork, buttons and timers
with sample anime or current playback. Choose a playback state to edit,
then **Apply design** to use the design on the next playback update.
Enable presence and enter the numeric Application ID for Discord desktop.
**Connected** means that the local connection is ready. The last delivery
time appears after an activity is acknowledged. Discord's activity privacy
settings also control who can see your presence.

AniPresence retries failed connections after 5, 10, 20 and then 30 seconds.
**Repair connection** retries immediately and rebuilds the current activity.
If **Both** is selected, **Partial** means only one channel is connected.
Check the individual messages for Discord and Vencord. Older plugins may
show **Waiting** until the first activity is sent. **Private** means that
Incognito is blocking presence. Repair respects that privacy setting.

## Connected discovery and mobile access

- Use **Browse** to search AniList and filter by genre, tag, studio, year,
  season, format, status and country of origin. **Advanced** includes
  seasonal picks, the weekly schedule, story search and a minimum score.
  The origin filter describes production country; AniList does not provide
  a complete catalogue of available audio tracks.
- Open **Browse → Advanced → For you**. Select a
  section, inspect its explanation and give feedback. **Anime Universe →
  Taste DNA → Explore For you** opens the same results. See [weights, Gemini
  and troubleshooting](GEMINI.md). A Gemini key is optional.
- Reload **Bridge 2.2.3** and refresh open tabs. If Netflix says “Video
  found · title not recognized”, see [Netflix detection](NETFLIX.md).
- In **Settings → Cloud companion**, choose **Connect**, then **Pair device**.
  Open the private link in your browser. Switch desktop profiles and repeat in
  that browser for each account. In [Cloud Companion](../../companion/README.md)
  select your name to switch, pair another account or manage sessions. Use
  **Sync AniList** to refresh and select an anime to edit status, progress or score.
- Review [what stays local and what is shared](PRIVACY.md).

## Upgrade from 3.x

1. Exit AniPresence, including its tray process. Keep a copy of the entire
   `%APPDATA%\AniPresence` directory before installing.
2. Start 4.3. It prepares every account before starting detection or sync.
   Anime records stay active. Reading records, original mixed records and pending
   reading jobs move to `legacy/reading-v1.sqlite3`. Changed reading preferences
   go to `legacy/preferences-v1.json`. No AniList reading list is changed.
3. Keep the archive beside the upgraded profile. If startup reports an integrity
   error, preserve the reported files and use the [recovery guide](MIGRATION.md).
   A 3.x client needs a separate pre-upgrade profile, not the schema-5 database.
4. Reload Bridge and refresh open anime tabs. Check **Extensions → Installed**
   on each account if you previously installed a detector manually.

Backup & Restore adds missing records without overwriting newer ones. Old backups
are converted and their recovery data is saved separately under `legacy/imports`.
Portable backups exclude credentials, synchronization jobs and installation
receipts. Enable development mode and review signed installations again on a
new machine. Keep a full offline profile copy for a complete downgrade.

## Browser playback

Start AniPresence, click the browser indicator at the top of the window and
choose **Bridge folder**. In Chrome or Edge, enable Developer mode on the
extensions page, choose **Load unpacked** and select that folder. If Bridge
is already installed, click its reload button and refresh open playback tabs.
Choose **Connection settings → Test connection** in the Bridge popup.

Click the desktop indicator to check the reporting browser and detection details:

- **Connected:** check the detected player, title and episode. Detection may
  also be paused while the browser stays connected.
- **Waiting for video:** start an episode. If it's already playing, refresh
  the tab and allow Bridge access to the page and embedded player site.
- **Reconnecting:** keep the browser and desktop open. Bridge checks
  automatically on startup and about every 30 seconds while idle.
- **Disconnected:** enable Bridge in your browser and click **Repair connection**
  on the desktop to recheck the port and refresh the installed pairing file.

If Windows reserves the saved port or another app is using it, AniPresence
tries port 8793 and then a free local port. It saves the working port and
updates the installed extension automatically. If you paired a separate copy
manually, update its port in **Connection settings** and test again.
An idle connection alone never counts as watched time.

Remote debugging is optional and off by default, including after upgrading.
If you use it, enable **Settings → Detection & Discord → Use remote debugging
if Bridge disconnects**. Select your fallback browser and port. Automatic
launch is a separate setting. Bridge takes priority whenever it connects.

The separate Chromium ZIP and Firefox XPI are unsigned and contain no pairing
file. For Firefox development, use **about:debugging → This Firefox → Load
Temporary Add-on** and select the XPI. For an unpacked copy or temporary add-on
without automatic pairing, copy `bridgePort` and `bridgeToken` from the desktop's
local `extension/settings.json` into Options, save and test. Never include the
file in a submission. Temporary Firefox installs end when Firefox closes.

Use the toolbar popup or side panel/sidebar on the playing tab. Playback controls
require a live matching player; **Skip** also needs an applicable interval.
The popup works with the on-page overlay hidden. After navigation or player
replacement, wait for the new session to appear before issuing a command.

## Local playback

Open **Settings → Experience** and enable the player you use. Both are off by
default. Start mpv with its local IPC pipe, for example:

```powershell
mpv.exe --input-ipc-server=\\.\pipe\anipresence-mpv "Example - 12.50.mkv"
```

For VLC, enable the Web interface, restrict it to loopback on port 8080, set its
Lua HTTP password, restart VLC and enter the password in Experience. The Windows
desktop protects that password with the current user's DPAPI credentials.
Detection uses the filename stem, not the folder, for title matching. Use labels
like `Example - 05`, `Example S02E03` or `Example - OVA 2`. A playing local file
takes priority over browser playback. Browser seek buttons do not control VLC or mpv.

## Anime details and progress

Open an anime and choose the **eye** beside the main action to change its
library status. In **Episodes**, search or sort episodes and use the check
marks for watched episodes. Upcoming episodes show the scheduled release
when known. **Cast & Crew** lets you switch between Japanese and English
voice credits. Missing portraits and credits depend on AniList coverage.

- Replaying the same minute adds elapsed time but does not fill a different
  minute. A seek, pause, player change or long gap breaks measurement.
- Automatic AniList and MyAnimeList advancement requires an eligible matched numbered episode,
  a connected sync account, at least 90% measured coverage and at least 90%
  playback position. A resume point or imported progress cannot supply coverage.
  `12.50`, `12` and `SP1` are distinct labels.

With a [paired Companion](../../companion/README.md), open **Settings → Cloud
Companion → Playback handoff**. Choose **Load handoff**
before **Share position**. Only the anime ID, episode label, timestamp and duration
are shared for seven days. On another paired desktop, open the same episode in a
matching player, load the handoff and choose **Resume here**. The paired web
app can display or clear it. If another device changed it, reload before writing.
Sharing is unavailable in Incognito. Resuming does not count as watching.

## MyAnimeList

1. Open **Settings → MyAnimeList account & sync**. Choose **Copy URL**, then
   **[Register app](https://myanimelist.net/apiconfig)**. Select **other** for
   the app type and enter `http://127.0.0.1:8795/callback` as the redirect URL.
   Paste the 32-character **client ID** into AniPresence. Leave the client secret
   on MyAnimeList.
2. **Posters:** in **Settings → Artwork & metadata → Cover source**, choose
   **MyAnimeList covers**. The client ID is enough for artwork. When a match or
   image is unavailable, AniPresence keeps the AniList cover. You can still
   use TMDB for logos, backgrounds and episode stills.
3. **List:** select the desktop profile you want to use, including **Default**
   if you don't use AniList. Choose **Connect MAL** and approve access in the
   browser. Check the account name. Open **Library → More → MyAnimeList** to
   refresh your list, filter by title, edit a status or episode count and
   **Save to MAL**. To add an anime, open its details and choose the **eye →
   Edit on MyAnimeList…**. If the entry changed elsewhere, refresh before saving.
4. **Automatic progress:** turn on **Sync watched episodes to MyAnimeList** for
   this profile. The [playback checks](#anime-details-and-progress) apply even
   when AniList sync is off. MAL updates use the explicit MAL ID from AniList.
   The app skips unmatched titles, conflicting episode totals, rewatches,
   completed, dropped and on-hold entries. It won't lower progress automatically.

Automatic updates retry after a connection failure. **Disconnect** removes
the current profile's login and pending updates. Your online list stays intact.
The client ID and cover preference apply across the desktop. AniList and MAL
list edits are separate; connecting both does not copy one library into the other.

## Anime Universe

Open **Settings → Experience → Anime Universe** or search the Command Palette.
Follow a genre, studio or creator to related titles in your library. **Taste DNA**
shows local affinity weights from ratings, feedback and preferences. **Radar**
shows AniList broadcast dates from the last library refresh in local time; open
a row for the source. Broadcast dates do not guarantee streaming availability.

Opt in to **Achievements**
for local milestones based on measured episodes and cycles. In a title's music
dialog, select a mapped edition, load themes, name a collection and choose
**Save theme to collection**. Find it in **Soundtracks**. Links open at the
provider; only metadata is saved.

## Extensions

Open **Extensions** in the sidebar or Settings → Experience.
Each tab retains its search, filter, sort and scroll position during navigation.
Use Ctrl+F to search, Enter for details, Escape to return, F5 to refresh
and Shift+F10, a right-click or a long press for row actions.
**Open Marketplace** launches the [public catalogue](https://anipresence-marketplace.tnahexy.workers.dev/).
Choose an item, click **Install in AniPresence**, allow the browser to open
the desktop and check the active account and permissions. Cancel if either is
wrong. If the browser can't open the link, run Windows Setup again or choose
**Download file**, then **Installed → Install Local**. **Restore Bundled**
brings back removed built-ins. The **Community** menu has
support forms, release links and developer resources.
Search by name, domain or author, filter, sort and choose **View
details** to inspect version, domains, capability, compatibility and digest.
**Installed** manages the current account. A lower priority override runs
earlier. Prefer a specific Extension for an exact host to resolve an overlap;
details show the latest competing matches. Restore defaults or clear the host
preference to undo the override.

**[Health](HEALTH.md)** can open temporary episode pages for automatic checks
and skip sites without a suitable public test. It also reports recent attempts,
successful extractions and adapter errors. A match says only that the
adapter extracted metadata. **Test Detection** uses open Bridge video reports
outside private modes; it neither controls the player nor posts to Discord or
AniList. It does not inspect CDP-only metadata. See the [site audit](../SUPPORTED_SITES.md).

The bundled catalogue works offline. Official native adapters use the existing
desktop detectors and require a desktop update for implementation changes.
The bundled RetroCrush 1.2 Extension supports 4.0. An enabled, unchanged 1.1
installation upgrades with its existing domain scope. Review the additional
domain before explicitly updating from 1.0.

**Updates** offers manual checks, update-all and
optional automatic checks every six hours. Channel, automatic updates and playback
deferral save automatically. Cancel an ongoing check here or a queued activation from
details. Review new domains or capabilities for the exact package digest.
Rollback requires a compatible, trusted previous version. A revoked version
cannot run. Choose **stable**; preview has no provisioned registry. The signed
catalogue requires [manual renewal](../community/SETUP.md) every 30 days.

## Create an Extension

For a guided walkthrough, start with the [Visual builder](../sdk/1.0.0/BUILDER.md).

1. Choose **Create Extension**. Supply an ID, exact domain, template and parent
   directory. The wizard generates a local project. **Developer → Import** also
   accepts an existing folder or `.apext` and registers a disabled snapshot.
2. Use **Developer → Open Developer Studio** to open a folder or inspect an
   `.apext` package. Edit JSON in a folder, save and run **Validate / Test**.
   Inspect the collection plan and declared permissions.
3. Enable development mode for this account, **Import disabled**, then explicitly
   enable the reviewed project in Installed. **Validate local changes** watches
   files. **Hot reload imported project** additionally activates validated edits
   from this imported folder. Expanded permissions need fresh review. Uninstalling
   the project removes its account snapshot. Your original project stays on disk.
   For an older leftover entry marked **Not installed**, choose
   **Developer → Local Projects → Remove snapshot**.
4. In **Live inspection**, find a matching tab. Pick an element with a trusted
   click during the one-minute authorization, or capture a snapshot. Selecting
   an element requires `document.read`. Review the selector before saving.
   URL queries and fragments are removed from captured fixtures; review paths,
   settings and page text for private information before export.
5. Retest, **Package** and **Prepare submission**. The output is a local review
   directory with source, package, digest and test report. No upload happens.
    Follow the [submission guide](https://github.com/Stxrqzy/anipresence-extensions/blob/main/CONTRIBUTING.md).
    See the [SDK reference](https://stxrqzy.github.io/anipresence/1.0.0/) for equivalent CLI commands,
   resource limits and fixture formats.
