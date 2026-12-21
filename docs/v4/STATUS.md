# 4.x implementation and verification ledger

## 4.4.6 · Seasons and split releases

- Compared AniList premiere dates against TMDB season and episode data.
  Checked Jujutsu Kaisen seasons 2 and 3, Fire Force season 3 part 2, Solo
  Leveling season 2, Hell's Paradise season 2, all four Thousand-Year Blood
  War parts, Tokyo Ghoul:re, Attack on Titan, Re:ZERO and other releases.
- Verified transitions within Dragon Ball Z Kai: The Final Chapters (episode
  36), Fairy Tail Series 2 (episode 91) and One Piece (episode 1162).
  TMDB lists 61 episodes for The Final Chapters across seasons 5 and 6;
  AniList lists 69. Unavailable episodes have no matching TMDB still.
- Checked 373 mapped episodes across 18 later releases using provider data.
  TMDB supplies the same still for Fairy Tail Series 2 episodes 45 and 47,
  with different titles and summaries.
- Checked that AniList streams repeating Season 1 are excluded from sequel
  cards and that absolute stream numbers for Solo Leveling and Fire Force
  translate to local episode numbers. Regression tests cover legacy caches,
  same-year season starts, ambiguous matches and release boundaries.
- Passed 1,092 tests across separate runs and verified all 324 extracted
  application files. Checked the packaged dashboard and episode cards with
  old matches, plus 4.4.5 upgrade and restart with all 16 extensions preserved.

## 4.4.5 · Bleach banner and cover

- Reproduced the Thousand-Year Blood War backdrop in 4.4.4 with cached
  artwork for Bleach episode 1. With the same cache, the 4.4.5 installer
  build downloaded the original 1900 × 400 AniList banner and TMDB's
  2000 × 3000 Season 1 poster. The episode still and logo stayed intact.
- Tested new matches, cache recovery, cover selection, profile overrides and
  sequel isolation. Verified 324 extracted files, 156 frozen modules, startup
  and a 4.4.4 upgrade and restart with all 16 extensions preserved.

## 4.4.4 · MyAnimeList and Bleach artwork

- Checked live AniList mappings for Bleach (269 → MAL 269) and Thousand-Year
  Blood War (116674 → MAL 41467). The original series recovered its transparent
  1440 × 318 logo from cached TMDB metadata. Tested new matches, sequel artwork
  and the profile-specific logo override.
- Verified a live 400 × 600 MAL cover download from a cached CDN URL. Used
  simulated API responses for poster lookup, loopback login, token rotation,
  paginated lists and writes. No live MAL account was connected or modified.
- Tested list editing, newer remote edits, retry after failure, measured
  playback, Incognito, profile changes and Windows credential protection.
- Matched all 324 extracted installer files and checked 156 frozen modules.
  Verified clean startup, upgrade from 4.4.3 and restart with 16 extensions
  preserved. The packaged dashboard downloaded the original logo and MAL poster.

## 4.4.3 · Artwork recovery

- Reproduced the loss of a dashboard logo and Continue Watching still in
  4.4.2 with an isolated profile containing valid metadata and no image files.
  Checked real downloads of two logos and two episode stills from TMDB's
  public image host and reused them after restart without a metadata lookup.
- Tested cache cleanup, offline and invalid responses, retry timing, and
  poster selection. Scrolled a 30-episode list at 100% and 150% scaling and
  verified that distinct stills replaced the series banner as rows appeared.
- Matched all 324 extracted installer files and checked 151 frozen modules.
  The packaged app displayed both images missing in the 4.4.2 comparison.
  A separate upgrade and restart preserved the logo toggle, cover source,
  dashboard layout, protected credentials, journal, bookmarks and 16 integrations.

## 4.4.2 · Dashboard logos and navigation

- Checked logo loading, title fallback, switching featured titles, removing a
  local logo and moving its original file. Exercised account switching and
  Incognito with a local image. TMDB selection used test data.
- Opened Settings by keyboard and through the header menu in both layouts.
  Checked the popup in dark and light themes, interruption during opening,
  Escape, outside clicks, reduced motion and the navigation layout switch.
- Measured Library and Browse at 600, 920, 1200, 1287 and 1680 px with full
  and short rows. The first and last poster edges were within one logical
  pixel of equal margins. Checked poster hit testing and repeated the new
  tests at 150% scaling. A separate grid sweep covered every integer width
  from 390 to 2000 px with 1, 2, 4, 7 and 28 posters (8,055 cases).
- Matched 324 installer files to the build and checked 151 frozen modules.
  Used Windows UI Automation to open **⋮ → Settings** in the extracted app
  with each navigation layout and verified the saved page on exit. Upgrading
  a 4.4.1 profile and restarting preserved the schedule, banner settings,
  display preferences, protected credentials, journal, bookmarks and all
  16 integrations.

## 4.4.1 · Appearance and performance

- Checked day/night boundaries including midnight, live color preview and
  cancellation, display preferences in backups, and local schedules during
  Companion sync. Played two-frame GIF and WebP wallpapers across a loop,
  then switched accounts and exercised Incognito, OLED, reduced motion,
  Low resource mode and hiding the window.
- Inspected Appearance & fonts at 600, 920 and 1200 px. Repeated the new
  controls, Overview and dashboard tests at 150% display scaling.
- Compared 4.4.0 with the new rendering changes in offscreen Qt at 1400 × 800,
  using 1,500 synthetic entries, 40 local covers and animations disabled.
  Median resize time dropped from 27.87 to 18.78 ms and filtering from 27.83
  to 22.61 ms. Median scrolling was similar (25.35 to 24.88 ms), with slower
  95th-percentile jumps (39.26 to 51.28 ms). Median playback updates without
  artwork were 2.90 and 3.10 ms. The decoded cache after background trimming
  held 7.85 MiB versus 13.69 MiB. This measures cached images, not whole-process
  memory. Timings include Qt event processing and vary with system load.
- Measured the automatic accent step separately across 80 repeat calls on
  a 380 × 600 gray cover. The median dropped from 8.44 ms to 0.001 ms after
  the initial sample. The cached result also covers art without a usable tint.
- Matched 324 extracted files to the build and verified 151 frozen modules,
  GIF/WebP support, six startup scenarios, animated Overview and scheduled
  wallpaper startup. The first launch after extraction took 6.57 s. Four
  alternating launches per version with fresh profiles and the animated
  Overview gave median visible startup times of 2.41 s on 4.4.0 and 2.32 s
  on 4.4.1. The upgrade from 4.4.0 and a subsequent restart preserved protected
  credentials, theme, layout, bookmarks, journal and all 16 integrations.

## 4.4.0 · Dashboard player and search

- Exercised a simulated Bridge report through the desktop controller and Qt
  window, restored a 286.75-second position, and confirmed play/pause through
  the command queue. Checked stale player documents, paused playback,
  midnight rollover, spoiler settings, missing timing and account changes.
- Inspected the banner at 600 and 1250 px, the search preview, the banner
  editor and Statistics. Checked the dashboard and search at 150% scaling.
- Compared 4.3.1 and 4.4.0 in offscreen Qt at 1400 × 800 with 1,500
  synthetic titles, 40 local covers and animations disabled. In one run the
  median time per large scroll jump fell from 28.16 to 24.63 ms and filtering
  from 51.12 to 26.20 ms. The grid retained 23.83 MiB of rendered posters
  instead of 47.96 MiB and released them on leaving the page. Median playback
  update time increased from 1.62 to 3.07 ms with the additional controls.
  These timings include processing Qt events and vary with machine load.
- Matched all 324 extracted files to the build, checked 145 frozen modules
  and launched six fresh and migrated profiles plus an animated Overview.
  Upgraded a 4.3.1 profile, restarted it and verified its protected
  credentials, layout, bookmarks, journal and 16 integrations.

## 4.3.1 · Dashboard playback and responsiveness

- Checked both left corners with solid white artwork and inspected playback
  in dark and light themes. Covered pause, seek, unavailable duration,
  spoiler protection, Incognito and switching slides during playback.
- Checked the header refresh in both navigation layouts at 600, 920 and
  1500 px. Verified History and Statistics requests, stale account responses,
  the refresh spin and reduced motion.
- Tested interrupted search transitions, immediate privacy cleanup, library
  edits and index reuse. Repeated the banner and animation tests at 150% scale.
- Matched all 324 installed files to the build, checked 141 frozen modules
  and launched six fresh and migrated profiles plus an animated Overview.
  Upgraded a 4.3.0 test profile and restarted it, checking its layout,
  credentials, shortcuts, bookmarks, journal and 16 integrations after each launch.

## 4.3.0 · Overview, search and episodes

- Checked editable top-bar search at 13 widths from 600 to 1770 px, including
  keyboard selection, dismissal, privacy changes and late account results.
  A separate regression covers opening search while a poster preview is pending.
- Compared Browse, Library, History, anime details, the title bar and
  Notifications in dark and light modes. Standard controls use a 40 px height
  and matching font settings. Opened the dropdowns and compared their row
  heights, fonts and selection styling. Navigation, touch targets and compact
  icons retain their own sizing.
- Checked carousel rotation, reduced motion, horizontal poster rows,
  drag-and-drop drafts and saved account layouts. Inspected the first paint
  and subsequent metadata refresh of a 130-episode title. A 1,200-episode
  test covers 24 groups, including episodes 1151–1200.
- Exercised a local player page using the Windows WebView2 backend and
  checked trailer URL validation and browser fallback. External providers
  decide whether an individual trailer can play in an embedded view.
- Tested custom wallpaper storage and export, Incognito and OLED suppression,
  shortcut recording and conflicts, mini-player command targeting, premiere
  reminders, weekly measurements and Discord draft editing. Playback tests
  use controlled player reports and local data.
- Replayed upgrades from Classic, Modern and Cinema with HTTP requests
  intercepted. Older dashboards that omit the discovery rows made no
  requests to AniList at startup.
- Passed 1,006 Python tests across five groups and 34 Node tests. Rechecked
  the affected UI tests after aligning the expanded dropdown fonts.
- Matched 324 extracted files against the build, checked 137 required frozen
  modules and passed six startup scenarios. The 4.2.5 upgrade and restart
  preserved saved layouts, credentials, shortcuts, private records and all
  16 integrations. Both Bridge 2.2.3 archives matched clean builds.
- Used Windows UI Automation to type a command in the packaged top bar,
  save a dashboard edit, find the mini-player in Settings and open Library.
  Confirmed a clean exit and the saved change in a disposable profile.

## 4.2.5 · Dashboard editing, Settings search and anime backgrounds

- Compared Browse and Library at 13 widths from 600 to 1770 px. At 1680 px
  both displayed seven columns with 232 × 365 cells. The 34 × 34 corner
  controls matched pixel for pixel on all seven sample posters. Checked
  the four-pixel hover lift, hit testing and cancellation with motion disabled.
- Inspected both navigation layouts using disposable profiles and checked all
  six backdrop styles in dark, light and OLED. Tested banner and cover changes,
  Incognito clearing and clearing the artwork at the end of playback.
- Checked pinned Settings search, category filtering, keyboard navigation
  and links to Discord, AniList, Assistant and Updates after filtering. Confirmed
  that an active search and unsaved widget edits survived a compact layout
  rebuild. Tested saving, cancelling and switching accounts mid-edit.
- Used Windows UI Automation on the packaged app to hide and save a widget,
  search for the background setting and open Library. Verified the saved
  layout in the disposable profile after a clean exit.
- Matched 319 installer files and checked 130 required frozen modules.
  All six startup scenarios passed. An upgrade and restart from 4.2.4
  retained navigation, dashboard layout, backdrop style, credentials,
  private records and all 16 integrations. Both Bridge 2.2.3 archives
  matched clean builds.

## 4.2.4 · Top bar, Browse and Discord recovery

- Verified the navigation switch without recreating the current page. Checked
  the active and hover indicators, hidden page banners, compact controls,
  poster grid and frosted filters across widths from 600 to 1770 pixels.
  Inspected light and dark layouts, History and Library.
- Established two connections to Discord desktop without posting activity.
  A disposable Windows named pipe verified activity, idle disconnect detection,
  reconnect and clear. Controller tests cover separate acknowledgements,
  retry delays, manual presence, invalid IDs and Incognito.
- Exercised the plugin's HTTP listener with a simulated Vencord dispatcher.
  Used Windows UI Automation to repair the packaged app's connection to an
  isolated local endpoint and open History, Browse and Advanced. Visibility
  on another user's Discord profile was not tested.
- Verified 319 installer files, 124 required frozen modules, six startup
  scenarios and an upgrade and restart from 4.2.3 retaining credentials,
  private records and 16 integrations. Both Bridge 2.2.3 archives matched
  clean rebuilds without pairing files.

## 4.2.3 · Bridge status and repair

- Verified Chrome and Edge playback controls, including popup, side panel,
  fullscreen, iframe and desktop commands. Opened the same test episode in
  both browsers and confirmed independent tab identities. Firefox 162 sent
  authenticated playback reports from a temporary add-on.
- Confirmed a packaged desktop recovered from an excluded Windows port
  with 8793 occupied, repaired damaged pairing settings, and retained its
  token when another port conflict occurred on restart. Chrome reconnected
  while idle and Edge authenticated on two consecutive browser launches.
- Opened diagnostics from the packaged desktop’s browser button and used
  **Repair connection** to restore a broken pairing file on the same port.
  Checked desktop and narrow layouts, light and dark dialogs, and manual
  and desktop-managed pairing in Chrome.
- Verified 319 installer files, 119 required frozen modules, six startup
  scenarios, and upgrades from 4.2.0 and 4.2.2. Both Bridge 2.2.3 archives
  matched clean rebuilds and excluded pairing settings.

## 4.2.2 · Browser connection recovery

- Reproduced Windows denying the saved loopback port and confirmed recovery
  with the default port also occupied. Tests cover saving the replacement
  port, keeping the pairing token, rejecting unauthorized requests and
  distinguishing idle connections from fresh video samples.
- Passed 221 targeted Python tests and 10 Marketplace tests. Chrome and Edge
  exercised iframe playback, overlay controls, the popup, the side panel and
  desktop seeking. Firefox 162 sent an authenticated media report from a
  temporary add-on. Both Bridge 2.2.2 archives matched fresh builds and
  excluded pairing data.
- Checked the installer digest, all 319 application files, six fresh and
  upgrade launches and profile retention from 4.2.0. With the extracted
  desktop and an isolated Chrome profile, the packaged Bridge authenticated
  with only a blank tab open, recovered a changed port on its next heartbeat
  and sent a video report.

## 4.2.1 · Desktop and Bridge

See the [release notes](../RELEASE_4.2.1.md), [upgrade guide](MIGRATION.md)
and [public episode checks](HEALTH.md).

- Inspected Cinema details, countdowns, the library menu, cast and crew,
  populated Assistant chats and Extensions with isolated desktop profiles.
  Checked wide and narrow windows, including light-theme synopsis contrast.
- Live Chrome checks used a separate profile with 16 bundled detectors and
  signed AnimeX and ReAnime 1.0.0. WatchCartoonOnline, AnimeX and ReAnime
  matched. The other reviewed pages redirected, denied access or reported
  a regional restriction. Availability can change between runs.
- Verified the Chrome overlay, popup, side panel, timestamp restoration and
  field picker with local fixtures. Both Bridge 2.2.1 archives matched fresh
  builds and contained 13 files, excluding runtime settings.
- Rebuilt the local Marketplace catalogue with 33 products. The Windows
  protocol test exercised signed ReAnime and three creative installs in
  disposable profiles. All ten Marketplace and 24 Companion tests passed.
  No production service was redeployed.
- The full Python suite passed 968 tests. Follow-up runs covered two additional
  regressions for paginated episode search and the precedence of live detection
  over a sample check. The final extension UI run passed all 27 tests.
- Verified the installer checksum against `installer/update.json`, tested the
  Inno archive and compared all 319 extracted application files with the build.
  Checked 114 required modules and 16 extension icons. Six isolated fresh and
  upgraded profiles reached the main window in 5.31–6.36 seconds and exited
  cleanly. Separate 4.1.3 and 4.2.0 upgrades retained all 16 detectors and
  protected credentials across a restart. The 4.2.0 fixture retained its journal
  entry, bookmark and franchise route.

## 4.2.0 · The Ecosystem Update

See the [release notes](../RELEASE_4.2.0.md), [Marketplace operations](../../marketplace/README.md)
and [registry approval procedure](../community/SETUP.md).

### Public services

- Deployed the [Marketplace](https://anipresence-marketplace.tnahexy.workers.dev/)
  with its own Worker and D1. `python marketplace/verify.py` compared 77 public
  assets and checked all 34 package routes. HEAD verified 18 digests without
  adding downloads; 16 bundled detectors correctly had no download.
- Chrome exercised 60 page and viewport combinations at 320, 390, 768 and
  1366 px. A further 152 checks on the final deployment covered every item,
  developer and privacy guides, stats and publishers at those widths. All 34
  desktop links and download visibility checks passed, with no browser errors
  or horizontal overflow.
- A production sign-in through the API verified an owner-authorized temporary
  GitHub gist, the account's numeric ID, moderator role, session and logout.
  The gist was deleted and removal confirmed. Missing or mismatched proofs
  were rejected. No test ratings, reviews, votes or moderation actions were
  posted. Ten Node/SQLite tests used simulated GitHub responses for these
  operations, including single-use verification, rate limits and replay.
- `python scripts/check_marketplace.py` verified stable sequence 3 with
  `anipresence-registry-v1`, AnimeX and ReAnime 1.0.0. It expires **2027-01-12
  18:51:35 UTC**. The separate creative feed awaits its first owner-approved
  signing. All 16 official `.apcontent` files match the desktop's canonical bytes.
- Live AniList queries returned Frieren (154587) and Violet Evergarden (21827)
  for comparison and recommendations seeded by Cowboy Bebop. Gemini transport,
  cancellation, grounding, privacy and fallback used controlled responses.
- Companion health still reports 4.1.2, multiple pairings, client-direct
  transport and web OAuth off. Its 24 tests use local fixtures. The Marketplace
  deployment did not change Companion or its database.

### Windows, Bridge and tools

- The full Windows Python suite passed: **932 tests** in one run.
- 71 isolated Qt checks passed. UI captures included compact 665×590 and
  1240×820 windows. The activity tests isolate process-wide privacy state and
  registered test credentials so earlier accounts cannot affect later journals.
- `python scripts/check_protocol.py` exercised the source entry point with
  disposable profiles, real subprocesses and live signed ReAnime. The four
  approved installs covered cold start, running, tray-hidden and minimized
  activation. It checked one extension receipt and three creative receipts.
- `scripts/check_browser_overlay.py` used Chrome with Bridge 2.2.0, a separate
  profile and local media. Cross-origin iframe playback, bookmarks, pause,
  seek, fullscreen, popup, side panel and desktop timestamp restore passed.
  The desktop now drains bounded unused POST data after responding, avoiding
  Windows connection resets. A 250-request loop confirmed the responses.
- `python scripts/check_browser_builder.py` requires Chrome and Python
  Playwright. It ran the real Bridge and SDK on a synthetic page served by
  Playwright. It selected text, an attribute and the HTML5 player, rejected
  form input and an untrusted click, and replayed the sanitized capture.
- The SDK documentation build produced 17 topics. Registry tooling passed
  nine tests and 16 detector fixtures; the template passed two fixtures.
  Community creative signatures and revocations used isolated test keys.
  A clean staging checkout reproduced the deployed catalogue. The Windows
  registry preflight correctly flagged line-ending and compression differences.
  Repacking the unmodified Git source bytes with standard zlib reproduced both
  signed extension SHA-256 digests. See [build requirements](../community/SETUP.md).

### Installer

- `scripts/build.ps1` produced `AniPresence-Setup-4.2.0.exe`. Inno integrity and
  extraction passed. `scripts/check_package.py` matched all 319 application files,
  verified 112 required frozen modules and found 16 detector icons. The entry
  point and 50 changed modules matched the staged code. Each unsigned
  Bridge 2.2.0 archive contained 13 files and excluded runtime settings.
- Six disposable clean and legacy-profile launches exited successfully. A
  profile created by the 4.1.3 executable retained its protected credentials,
  update preferences and 16 current detectors through upgrade and restart.
  The eligible custom site became a local detector; the original entries
  remained recoverable. Windows UI Automation approved a signed ReAnime
  installation in the extracted executable, declined a theme requested by a
  second process and verified both outcomes in the disposable database.
- Installer SHA-256:
  `52e889f54d5fa5fdf736cfe7ad02a987f4bf43767c24d74285a51786ddac2c7d`.

### Remaining live checks

Interactive Windows installation, shell registration, shortcuts and uninstall
were not exercised. The tests used an extracted payload and direct protocol
arguments. Authenticated Netflix playback, real Discord display, Gemini
generation, paired AniList writes, public review and moderation changes,
physical controllers and touchscreens still require live checks.
Automated Worker deployment needs the [environment credentials and opt-in](../../marketplace/README.md);
manual registry signing remains required.

## 4.1.3 · Darker desktop theme

- 35 focused tests passed. With Midnight Violet, Classic, Modern and Cinema
  rendered the same Dark canvas (`#08070d`), cards (`#111017`) and controls
  (`#191820`).
- All eight changed UI modules matched their frozen code. The extracted
  installer matched 314 files and passed six clean and upgrade launches.
  Upgrading from 4.0.2 preserved 17 extensions. Installer SHA-256:
  `202fc55ef5b81431c2ee96cf8af2e1dfa8f8c8c02104a480ec39ccbe49c8a994`.

## 4.1.2 · Multi-account pairing

- The hosted client uses desktop links and a menu of independent paired
  sessions. No new schema, web OAuth client or separate Node host is required.
- 24 Companion tests passed, covering legacy pairing, replacement credentials,
  single-use claims, expiry, stale requests, device isolation and switching
  between a remote read and a write. Chrome with local HTTPS Wrangler, D1 and
  simulated AniList passed pairing via paste and link, two-tab switching,
  reload, an edit, mismatched owner, duplicate, removal and sign-out at
  320, 390 and 1440 px. A real user's account still requires live acceptance.
- 59 focused Python tests and the isolated Qt companion account-change test
  passed. Inno integrity and extraction, 314 files, 100 frozen modules,
  17 icons, six launches and migration from 4.0.2 passed. Installer SHA-256:
  `cfb36f4092a3e3e1abc5ce444b5275ee4df9a3599b539396d344aebb1cea955c`.

## 4.1.1 · Companion sign-in

- Production D1 was backed up and the export restored in memory before
  applying 0004 and 0005. Historical table counts matched after migration.
  The 4.1.1 runtime hotfix reached production after reproducing workerd's
  rejection of `redirect: "error"`. The Worker still received a GraphQL
  403 in a synthetic test. Health reports configuration, not sign-in success.
- The optional [Node service](../../companion/backend/README.md) and matching
  Worker changes are prepared locally. 20 tests passed, including workerd
  with D1, a local Node server and simulated AniList responses. Public
  GraphQL via Node succeeded locally. A hosted service, staging sign-in
  and a real test-list edit remain pending.
- 54 focused Python tests passed. Inno integrity, 314 extracted files, 100
  frozen modules, 17 icons, six clean/upgrade launches across the three
  layouts and an upgrade from 4.0.2 passed. Installer SHA-256:
  `f4407f7f3dd54c1170fc9ec687581528787076d84712d74a4a08124f66283318`.

## 4.1.0 · The Connected Experience Update

Local validation on Windows, starting at `v4.0.2` (`30f43b3`). See
[release notes](../RELEASE_4.1.0.md) and [host deployment](../../companion/README.md).

| Area | Implementation and evidence |
|---|---|
| Taste DNA | `src/anime/taste.py`, `recommendation_engine.py`, `src/ui/ai_settings.py`, Discovery and Anime Universe reuse AniList metadata and Qt workers. Tests cover malformed and invented results, transport errors, local ranking, concurrent account caches, feedback, privacy transitions, DPAPI profile switches and portable backup exclusion. |
| Tray | `src/ui/tray_panel.py` reads the spoiler-filtered desktop payload, cached art and sync state, and uses existing toggles, player commands and account popup. Isolated Qt tests exercised positioning, privacy, toggles, profile changes, Escape and timer shutdown. Physical multi-monitor and taskbar placement still warrant a live desktop check. |
| Netflix | `browser-extension/netflix.js`, Bridge, CDP, native adapter and controller tests cover generic tab titles, localized player and accessible labels, Media Session, watch-specific JSON-LD, hidden controls, transitions, stale samples, manual correction, ambiguous seasons, RPC payloads and movies. [Live checklist](NETFLIX.md). |
| Companion | `companion/src/oauth.js`, Worker routing, `0005_oauth.sql` and web assets use isolated web devices and profiles alongside the existing vaults. 17 Node tests passed with SQLite and simulated AniList. Wrangler applied 0001–0005 locally, built the production Worker and checked 11 static files. The bundled Worker returned 4.1.0 and `no-store` for local health. Chrome with simulated API responses passed the sign-in screen, account switching, library, details and settings at 320, 390 and 1440 px. |
| Regression | 782 Python tests passed together outside the two isolated window files. Two additional recommendation/backup tests passed separately. All 72 isolated Qt cases passed across runs, including reruns after fixes. Critical Ruff checks across the repository, targeted Ruff on new modules/tests, isolated mypy on six desktop modules, Node syntax, Bridge command, SDK, picker and metadata tests and site registry freshness passed. |
| Packaging | Clean `scripts/build.ps1` build. Both unsigned 2.1.0 Bridge packages contain 13 files each, with the reader loaded before content and no runtime settings. Inno integrity and extraction passed. `scripts/check_package.py` matched 314 files, checked 100 required frozen modules, compared critical code to source and found 17 extension icons. Six fresh/upgrade launches across three layouts exited 0. Disposable profiles created by 3.6.2, 4.0.0, 4.0.1 and 4.0.2 passed upgrade and restart. The 4.0.2 inventory kept 17 extensions and changed only the recognized Netflix descriptor. |

Installer `AniPresence-Setup-4.1.0.exe` (unsigned), SHA-256
`6e5a3231cc2e5ee131aabde471487ba8a0c321cc6cb7cfa4957b04ea77681cef`.
The metadata URL is the intended main-repository asset URL. Verification
used extraction and disposable app data, not an in-place installation.

**Pending live acceptance:** authorized Netflix playback, a real Gemini key,
and hosted AniList authorization, backend reachability and test-list writes.
No production deployment, remote D1 operation or release publication was
performed as part of these checks.

## 4.0.2 · Community Marketplace

See the [release notes](../RELEASE_4.0.2.md) and [registry runbook](../community/SETUP.md).

- The deployed stable index was fetched twice using the desktop transport and
  a temporary ledger. Sequence 1, 0 packages, 17 active bundled extensions,
  key `anipresence-registry-v1`, expires 2027-01-11 22:00:15 UTC. Negative
  checks rejected a modified payload, a higher sequence floor, a future issue
  time and an expired index. Renewal needs manual approval every 30 days.
- The Qt Community filter showed the verified [empty state](../screenshots/marketplace.png).
  Offline retry, approvals, package download restrictions, updates, deferred
  activation, revocation and rollback use controlled fixtures. No live package
  could be installed from the empty feed.
- 767 Python checks outside `test_ui_effects.py` passed across runs. A Windows
  connection abort and a startup timeout passed on rerun. All 68 UI cases
  passed via the isolated runner. Explicit dialog teardown fixed a combined
  process access violation; the six-case reproducer passed. 12 Companion tests passed.
- The SDK wheel passed `resources` and eight commands on each of five starters,
  including byte comparisons between packages and review handoffs. The local
  Pages build produced 12 topics. Both unsigned Bridge archives matched the
  prior 2.0.1 contents. Command, picker, metadata and SDK collector checks passed.
- The official template at `12b5a1f9b3ab641fcabd32652f415cb2224eb60e`
  passed both fixtures, review export and disabled development import in a
  disposable profile. The hosted SDK schemas matched the checkout.
- Ruff critical checks covered source, SDK, scripts and tests. Targeted Ruff
  and isolated mypy checks passed, the latter covering ten changed modules.
- `scripts/build.ps1` produced a 48,267,903-byte Windows installer. Inno
  Unpacker checked 313 entries; all 312 extracted application files matched
  the build. Verified 97 modules, 17 icons, offline SDK docs, both Bridge
  copies and identical source, bundle and installer public trust settings.
  Setup SHA-256: `2eb97d0036569710f1ecb3ffa3a840b2f301a376416bb26b926d529585293667`.
- Six extracted fresh/upgrade launches exited cleanly across all three layouts.
  Real 3.6.2, 4.0.0 and 4.0.1 profiles passed upgrade and restart. An initial
  feed migration only changed memory; the rebuilt installer persisted the main
  release URL even without UI edits. The 4.0.1 profile retained credentials,
  disabled update checks, the Extensions page and all 17 extension records.

## Historical release · 4.0.1 · Extensions

See the [release notes](../../CHANGELOG.md) and [site audit](../SUPPORTED_SITES.md).
The new page uses the existing account-bound manager, detector runtime, registry
and Studio. The catalogue is a Qt table model with painted rows. Package fetches
and validation use the existing worker queue. No new playback poller is needed.

| Check | Local evidence |
|---|---|
| Python and Qt | 760 passed outside `test_ui_effects.py` and 68 in it. Five subsequent cases passed for historical hashes/backups, artwork and navigation, developer reload, signed offline retry/update/rollback and privacy transitions. Changed paths rerun separately. |
| UI | Offscreen Qt captures in Classic, Modern and Cinema; dark, light and OLED; 100%, 125%, 150%; 665×550 through 1310×875. Checked compact, expanded and hidden sidebars, TV mode, mouse, keyboard and Qt touch configuration. No physical touchscreen test. |
| Bridge 2.0.1 | Chromium and Firefox archives checked against source. Command, picker, SDK collector, CDP/Bridge DOM fixtures and generated registry checks passed. Chrome and Edge used local iframe media, overlay, popup, side panel and seek tests. Firefox used an isolated temporary add-on and authenticated local media report. |
| SDK and Companion | Offline SDK docs built. Installed SDK 1.0.0 wheel passed seven CLI actions on each of five templates, including reproducible packages. 12 Companion tests passed. |
| Local players | mpv and VLC reported advancing playback and episode 12.50. VLC twice missed the 20-second startup deadline before passing on retry. |
| Static checks | Ruff critical checks across source, scripts, tests and SDK; full configured Ruff checks and isolated mypy with `--check-untyped-defs --follow-imports=skip --ignore-missing-imports` on the three page modules and `native_v400.py`. |
| Windows installer | `scripts/build.ps1` succeeded. Inno Unpacker checked 313 entries, including the installation script. `scripts/check_package.py --compare-bundle` matched all 312 application files, checked 95 required modules, 17 SVGs, SDK documentation and both browser copies. |
| Extracted startup | Six clean exits across Classic, Modern and Cinema, fresh and schema-4 profiles (6.75–9.31 seconds to visible window). Fresh Classic and Cinema opened Extensions. No installation registration or shortcuts changed. |
| Previous versions | Actual 3.6.2 → 4.0.1 → restart preserved the pairing token and recovery archive. Actual 4.0.0 → 4.0.1 → restart reduced 22 defaults to 17, preserving a disabled adapter, settings, install dates and custom sites. No integration revisions changed on restart. |

Local `installer/AniPresence-Setup-4.0.1.exe` (48,264,174 bytes) SHA-256:
`5f4ab94e39e70dbbbfef9c218a32dffdbed59f0a19d5bd5b77baab723dc855ed`.
The installer product version and `installer/update.json` agree. No public release was uploaded.

AniList lookup, synchronization and Discord behavior were exercised with fixtures,
not live account writes. Public playback and registry deployment limits are
recorded in the site audit and [setup guide](../community/SETUP.md).

## Historical release · 4.0.0

**4.0.0 — The Community Update** · Local Windows build, based on `v3.6.2`.
See the [user guide](GUIDE.md), [migration and recovery instructions](MIGRATION.md)
and [changelog](../../CHANGELOG.md). No public release or deployment was made.

| Phase | Required deliverables | State |
|---|---|---|
| Audit | Repository boundaries, every detector/alias/priority, reading dependencies, baseline | Source audit and baseline recorded in `AUDIT.md` |
| Foundation | Anime-only desktop, browser and Companion; recoverable migration; official Extensions | Schema 5, schema-2 portable backups, frozen legacy validators, 21 preinstalled native adapters plus RetroCrush |
| Marketplace | Discover, Installed, Updates and Developer; review and lifecycle | Signed fixture registry tested through the UI. Approval, active/rollback receipts and deferred installation are account-local. No production roots supplied |
| Developer ecosystem | Studio, CLI, five templates, searchable documentation, repository scaffolds | Local import, inspection, testing, reload, rollback, packaging and submission preparation. Deployment requires maintainer setup |
| Anime experience | Measured playback, rewatch cycles, local players, Bridge, feedback and discovery | Timeline, private episode/arc ratings, Taste DNA, optional achievements, Universe, attributed Radar, AnimeThemes collections and explicit Companion handoff implemented |
| Packaging | Installer, update metadata and startup | Local Inno archive, extracted executable and disposable clean/upgrade profiles verified |

## 4.0 acceptance evidence

| Check | Result | Scope |
|---|---|---|
| Python | 761 passed in 158.71 s, plus one subsequent rewatch isolation test | `python -m pytest tests --ignore=tests/test_ui_effects.py -q`; added test verifies a complete rewatch cannot enqueue progress or fill first-watch gaps |
| Qt | 68 passed in 407.62 s | Full `tests/test_ui_effects.py` with deferred deletion and widget-bound callbacks. Earlier native crashes are recorded below |
| Marketplace and Studio | Passed | Real Qt dialogs with synthetic signed catalogues, digest review, incompatible release selection, local project activation and browser doubles |
| Companion | 12 passed | Node HTTP/SQLite fixtures including encrypted handoff revisions, expiration and account separation; no hosted writes |
| Browser scripts | Passed | `node tests/extension_commands.cjs`, `extension_developer.cjs` and `extension_sdk.cjs` with deterministic messages and DOM fixtures |
| Chrome and Edge | Passed on local fixtures | Embedded playback, target binding, pause, skip, seek, fullscreen bookmark, popup bookmark with hidden overlay and side-panel pause |
| Firefox 162.0 | Passed on a local fixture | Temporary add-on with disposable pairing, authenticated advancing playback. Sidebar interaction and store installation not certified |
| mpv 20261210-git-afd386480c and VLC 3.0.24 | Passed with generated local media | Real pipe and loopback HTTP reads, anonymized basename and exact `12.50` label, advancing positions 2.299027 s / 2 s |
| SDK 1.0.0 wheel | 35 checks passed outside the checkout | All seven commands for each of five templates. `build` and `package` produced identical bytes per template |
| Inno archive | 295 entries checked and extracted | All 281 PyInstaller files and the application icon matched. Both browser copies, schemas, bundled catalogue and 92 required frozen modules checked. No pairing settings or obsolete Webtoon asset |
| Extracted app | Six successful launches and clean exits | Classic, Modern and Cinema with isolated fresh and schema-4 profiles. Verified preserved anime journal, removed reading jobs, archive recovery of original sessions and pending jobs. First run: 6.43–12.47 s to visible window |
| Packaged 3.6.2 → 4.0.0 → restart | Passed, 8.16 / 6.32 / 6.43 s to visible window | Real 3.6.2-generated profile with a synthetic session. Preserved DPAPI pairing token and accent, verified the archive digest on restart and recovered `7.50` with its statistics visibility flag intact |

The setup compiler logged successful completion. The outer PowerShell wrapper
reported a nonzero status when redirecting PyInstaller's informational stderr.
Inno Unpacker 2.72.0 verified the resulting archive independently. The application
checks launch the extracted payload; they do not install shortcuts, change a
user's installation registration or exercise the interactive uninstall wizard.

### Performance comparison

| Synthetic workload | 3.6.2 | 4.0.0 |
|---|---:|---:|
| 10,000-title workspace median | 746.38 ms | 321.59 ms |
| Peak traced workspace memory | 36.13 MiB | 32.00 MiB |
| Palette workspace | 592.24 ms | 27.89 ms |
| Empty backup roundtrip | 47.38 ms | 52.89 ms |
| Anime-only analytics median, 100,000 dated records | 182.09 ms | 164.07 ms |

Reproduce the workspace case with `python scripts/measure_workspace.py`.
The backup sample was 5.51 ms slower. Backup export now checks recovery archives
and validates staged output. File I/O and concurrent test activity noticeably
affect this short measurement. These are synthetic timings, not service guarantees.

### Local artifacts

| File | SHA-256 |
|---|---|
| `installer/AniPresence-Setup-4.0.0.exe` (48,206,322 bytes) | `8fac75fca11e33e2a3a26ad1b7b884793378e73c7cd3761336c2f68ce7d25f07` |
| `dist/sdk/anipresence_sdk-1.0.0-py3-none-any.whl` | `3b6cf3a615c24f520e8c89881d6e0bfaadbfe00fb63e677a94265a8acac8e02c` |
| `dist/browser/AniPresence-Bridge-2.0.0-chromium.zip` | `872daa819a5773a1afb1ae4413aaaf2fdba542d48efe30f3ec71946c32b13c6c` |
| `dist/browser/AniPresence-Bridge-2.0.0-firefox.xpi` | `5015eefc8a3a173c0ec10daa49da4ef1d7ce4e0398102330b6d4218051944bcf` |

`installer/update.json` matches the local installer version and digest. Its
release download URL is a publication target. Both browser archives are unsigned.
`dist/community-4.0.0/` contains the two repository scaffolds, five examples,
the Pages workflow and searchable `sdk-docs/1.0.0/` site. Regenerate with
`python scripts/scaffold_community.py --output NEW_DIRECTORY`.

Live streaming-site coverage, a real production registry, hosted paired devices,
physical TV/controller/touch hardware and browser-store approval were not verified.
The local browser tests use synthetic media and isolated profiles.

## Invariants

- Anime data, accounts/credentials, customizations, TMDB story arcs and privacy
  behavior survive the transition.
- Reading data is recoverable outside the active schema; external reading lists
  are never changed by migration.
- Packages never gain arbitrary code/network/filesystem/shell or credential access.
- Marketing metrics, publishers and verification are shown only with evidence.
- Existing services are expanded; playback/metadata/privacy loops are not duplicated.
- No external repository, release, signing key or documentation deployment has
  been created or published for 4.0.

## Intermediate validation history

| Check | Result | Scope |
|---|---|---|
| Core baseline | 533 passed (84.26 s) | Deterministic pytest; isolated Qt files excluded |
| UI baseline | 67/68 on first run; failing animation check passed on isolated rerun | Existing 170 ms account-transition timing assertion; no UI source edits |
| Companion baseline | 10 passed | Node deterministic HTTP/storage tests; no deployment |
| Workspace baseline | Recorded in `AUDIT.md` | Synthetic 10,000-title timing |
| Current core suite | 671 passed (109.45 s) | Includes migration/SDK/browser/official parity/registry lifecycle; before adding registry builder and Studio |
| Earlier combined UI run | Native Qt access violation after 50 tests | History model reset allowed reentrant scroll-driven insertion; guarded and regression-tested |
| SDK and registry builder | 46 passed (8.62 s) | Deterministic rebuild/signature and PR/signing workflow boundaries |
| Installed SDK wheel | 25 CLI checks passed | Five templates: init, validate, test, inspect, package; separate venv outside source tree |
| SDK docs in Chromium | Search/missing-result/schema checks passed; zero console errors | Local HTTP site, not Pages deployment |
| Current expanded core suite | 688 passed (114.03 s) | Includes update worker, hot reload, settings and preference/backup migration primitives |
| Expanded core after developer/file-migration work | 715 passed (142.95 s) | Before frozen-validator move and removal of the legacy reading extension; expected duplicate-ZIP fixture warning subsequently handled |
| Earlier isolated UI run | 67/68 passed | Same History crash reproduced in isolation; the isolated rerun was not a clean pass |
| Earlier combined UI suite | 67 passed (696.41 s) | Before anime-only controller/UI changes; a later combined run crashed in the reset regression |
| Marketplace/Studio/navigation checks | 6 passed (41.09 s) | Wizard/editor/import, actual adapter disable, account boundary, sidebar layout |
| Preference/SQLite migrations | 32 passed (8.56 s) | Offline primitives, fault injection, exact backup reconstruction; not startup activation |
| Developer/SDK/controller | 103 passed (29.44 s) | Picker authorization, token/frame/document checks, captured-fixture redaction and existing controller flow |
| Latest extension/Studio checks | 51 passed (39.92 s) | Developer capture/export/picker, submission, rollback, update channel timing and persisted UI preferences |
| Latest migration/extension/Studio regression | 116 passed (26.90 s) | Frozen legacy validators, file roundtrip/faults, old capability rejection and current Studio actions |
| Updated installed SDK wheel | 36 CLI checks plus local submission passed | All seven commands across five templates; captured fixture through the installed runner; isolated from source checkout |
| Core after anime analytics/controller/Home removal | 720 passed (151.24 s) | Entire `tests` directory except `test_ui_effects.py`; before the final browser telemetry allowlist change |
| Browser telemetry/SDK/controller regression | 79 passed (21.27 s), plus 4 overlay tests (1.40 s) | Desktop report allowlist, snapshot/developer flow, authentication and document-bound commands |
| Browser JavaScript checks | Command routing, developer picker and SDK collector passed | Node deterministic fixtures; includes rejection of legacy reading/undeclared report fields |
| Real Chrome and Edge bridge smoke tests | Both passed | Isolated profiles and local top-page/cross-origin-player fixture; playback, skip, seek-to-timestamp, fullscreen bookmark, anime-only reports |
| Failed intermediate full UI run | Native Qt access violation after 51 passing tests | In History's reset regression; followed by deferred pagination and revised regression coverage |
| History pagination follow-up | 4 passed (14.08 s) | Deferred scroll pagination, real scrollbar event-loop test, hidden cancellation, guarded reset/insertion and feed selection |
| Latest full UI suite | 68 passed (390.91 s) | Entire `test_ui_effects.py` in one process after anime-only controller/Home changes and History pagination follow-up |
| Runtime refresh profile | 19.453 → 1.728 ms median; cached p95 2.889 ms | Synthetic one-project profile; revision cache vs forced rebuild, 100 runs; native detection median 0.267 ms |
| Anime analytics targeted regression | 27 passed (34.79 s) | Source provenance, exports, Rewind, privacy and Activity Explorer after removing reading aggregation |
| Anime analytics scale comparison | 182.09 → 164.07 ms median; 4.82 MiB traced peak | Same synthetic 10,000 anime titles / 100,000 dated records / 5,000 days, released 3.6.2 versus current source |
| Core after queue/search/bulk synchronization removal | 723 passed (108.75 s) | Before franchise/domain and schema-2 backup changes |
| Franchise/details/organization/Spoiler Shield checks | 28 passed (71.35 s) | Includes selected UI tests and anime-only catalogue/franchise boundaries |
| Schema-2 backup/import checks | 35 passed (3.77 s) | Native and converted backups, exact recovery, tampering, canonical conversion, archive-before-write failure handling |
| Latest domain/backup/migration regression | 111 passed (16.01 s) | Anime identity/bookmark/collection boundaries, schema-2 import, offline migration, privacy and existing anime behavior |
| Intermediate expanded core run | 714 passed; one HTTP socket-abort failure | Windows aborted the unknown-route bridge test connection; complete 14-test bridge file passed on isolated rerun (3.67 s). New reading-removal tests replace retired reader-service tests |
| Startup/config/storage/backup checks | 107 passed (13.45 s) | Schema 5, interrupted startup phases, archive verification, credential-envelope preservation and worker-start failure gate |
| Source entry-point upgrade smoke | 3 passed (20.10 s) | Real `main.py` in isolated Classic/Modern/Cinema profiles; archive before workers, preserved anime journal, screenshot and orderly shutdown. External HTTP disabled; not packaged installer verification |
| Expanded core after startup and portable recovery | 733 passed (153.66 s) | Entire `tests` directory except `test_ui_effects.py`; before the task-delivery teardown follow-up |
| Companion anime boundary | 11 passed (350 ms) | Deterministic Node HTTP/SQLite tests; rejects mixed/non-anime snapshot identities before account writes or upstream calls; not deployed |
| UI before startup activation | 68 passed (328.45 s) | Entire UI file after domain/backup removal, before schema-5 startup activation |
| Subsequent full UI runs | Intermittent native access violations | History reset and palette reset in separate runs; one run also hit the known account-animation timing assertion. Latest task-delivery follow-up is under validation |
| Task-delivery and targeted UI follow-up | 6 passed (35.86 s) | Plain Python worker-result queue, GUI-owned bounded delivery timer, parent deletion during work, task coalescing, animation completion signals, palette and History |
| Full UI after task-delivery follow-up | Native access violation after 50 passing tests | Still fails at History reset; task delivery is lifecycle hardening, not a demonstrated fix for the native failure |
| Isolated History investigation | 9 tests passed (31.65 s); 200 standalone reset cycles passed | Python 3.14.6 / PySide6 6.11.1. Windows crash event points into Shiboken `BindingManager::releaseWrapper`; underlying cause remains unconfirmed |
| Backup/startup bounds follow-up | 40 passed (11.30 s) | Multiple supplemental archives, exact roundtrip, shared expansion budget, bounded history reads, unchanged export destination on failure |
| Expanded core after task-delivery follow-up | 736 passed (192.34 s) | Entire `tests` directory except `test_ui_effects.py`; latest history-read bounds and sequential archive-summary edits additionally covered by the 40-test follow-up above |

## Implemented foundation primitives

- `src/core/migrations/reading_v1.py`: offline multi-account SQLite archive,
  selective mixed-record transforms, transaction rollback, once-only receipt,
  integrity verification and new-destination recovery. See `MIGRATION.md`.
- `anipresence_sdk/`: versioned manifest/rule schemas, bounded metadata/selector
  extraction, timeout-enforced regex, exact-domain permissions/settings,
  decimal/special episode labels, player normalization and fixture testing.
- SDK package verification: deterministic ZIP, bounded expansion, path/link/
  duplicate defenses, independent Ed25519 registry verification, expiry,
  anti-rollback parameter, revocation and permission-change comparison.
- CLI equivalent: `init|validate|test|dev|build|package|inspect`, JSON output and
  failure exit codes. `dev` watches/validates files. Desktop hot activation is a
  separate opt-in for an explicitly imported account-owned folder.
- Five generated templates include manifests, rules, icons, licenses, docs,
  changelogs, fixtures and isolated PR-check workflows/policies.
- Local SDK installation entry point in `pyproject.toml`; docs at
  `docs/sdk/1.0.0/README.md`; infrastructure state at `docs/community/SETUP.md`.

## Connected application foundation

- `src/browser/official.py`: exact compiled-in allowlist for 21 packages covering
  the original bespoke, generic and custom detectors. The duplicate GoGoAnime
  fallback retains its original later priority. Native implementation updates
  require a desktop update; descriptors cannot supply executable import paths.
- `IntegrationManager`: once-only account preinstallation, preserved disabled
  state/settings/uninstall intent, account-specific priorities and preferred hosts,
  development imports, signed artifacts and actual detector enable/disable.
- Browser bridge 2.0 collection plans and SDK snapshots enter the original
  controller pipeline, with extraction confidence capped against anime matching.
  DOM and worker doubles test domain restrictions, freshness and player selection.
- `src/core/extension_registry.py`: dedicated SQLite trust tables, highest
  sequence/equivocation checks, sticky revocations, immutable versions, bounded
  data-only artifact cache, account receipts and atomic activation. New domains/
  capabilities require exact-digest approval. Downloads recheck latest trust
  before commit; update-all uses revisions to preserve concurrent uninstall.
- Signed-update notifications use the existing account/privacy-bound inbox.
  Deferred activation runs from the existing controller worker when idle.
  A single cancellable background worker checks opted-in registries every six
  hours, persists check timing, pauses in Incognito, cancels on account changes
  and evaluates playback deferral after downloads.
- `Controller.private_path` now owns shared private storage. Anime UI/services no
  longer obtain their storage path from the reading tracker.
- Local development rollback atomically swaps the last two validated snapshots,
  including same-version edits and their settings, without changing source files.
- Developer Studio inspection uses current plan/scope/account-bound browser
  snapshots. The one-time element picker requires `document.read`, exact tab and
  document binding, a trusted user click, a 60-second authorization and a browser
  lease of at most 10 seconds. Account/privacy/plan/navigation changes revoke it.
- Captured schema-2 fixtures preserve only declared values and strip URL queries
  and fragments. Their expectations describe the redacted snapshot. Users review
  page text and paths before explicit export; normal detection never writes fixtures.
- Local submission handoffs contain allowlisted source, a deterministic package,
  digest/permission/test report and contribution steps; nothing is uploaded or signed.
- Offline backup file conversion/recovery now produces verified new destinations,
  with active schema-2 JSON and a separate legacy archive member. Frozen schema-1
  validators preserve old mixed documents independently of live reading models.
- The extension registry/schema/runtime no longer expose a reading capability.
  Existing reading install records are left for recoverable profile archival.
- Activity Explorer, Wrapped and Rewind now consume anime-only schema-2 analytics.
  JSON/CSV and high-resolution image exports preserve separate measured playback,
  dated AniList estimates and undated progress.
- The controller no longer creates or polls a reading tracker, publishes reading
  overlays/bookmark snapshots or sends reading presence through Discord/Vencord.
  The Reading page and its navigation/account hooks have been removed.
- Home, dashboard presets, command-palette scopes and recaps now expose anime
  activity. Workspace/palette reads omit legacy reading records without deleting
  them; migration still owns archival. The full 68-test UI regression suite passes
  after the History pagination follow-up.
- Browser content scripts no longer collect reader scroll fractions or interaction
  age. Worker and desktop report allowlists retain anime player/document/SDK fields
  and discard legacy reading telemetry from stale content scripts.
- History scroll pagination now runs through one coalescing, widget-owned timer,
  after Qt's current scroll/layout stack unwinds. Reset/hide cancels pending work;
  the callback rechecks current visibility and position. The re-entry test calls
  the application slot instead of forging an out-of-range native scrollbar signal,
  and a separate real-scroll test verifies deferred insertion and cancellation.
- Signed installed records require account-local receipts; portable preferences
  cannot manufacture permission consent. Unchanged runtime snapshots are reused.
- Smart Queue, session planning, decision ranking, search and library editing now
  consume anime snapshots only. Bulk sync rejects non-anime mutations before any
  AniList request and leaves legacy pending jobs untouched for archival.
- Catalogue/details/franchise queries and results are anime-only. Mixed cached
  franchise routes and collections retain anime members in read-only projections.
- Removed the dedicated reading API client, library, measurement engine, tracker
  and browser readers. Active `MediaKind` contains only anime; exact episode and
  special labels remain supported by journals/bookmarks. Legacy position models
  exist only under migrations. Removed reading-specific store write/ack APIs.
- Bookmark editors no longer expose reader page/volume fields. Conversion archives
  their original values, including fields attached to anime bookmarks, before
  stripping them from the active document. Existing reading bookmarks are omitted
  before search pagination without deleting stored records.
- Backups export an anime-only schema-2 manifest. Native schema-2 and old schema-1
  imports share strict validation. Old/converted imports persist a
  digest-addressed verified bundle under `legacy/imports/` before profile writes.
  Restores never install legacy reading records/sessions or replay sync jobs.
  Canonical conversion and exact source-manifest digests are both checked.
- Profile exports carry prior imported recovery bundles and backup-eligible
  migrated records as exact digest-bound members, separately from current anime
  data. Re-export/re-import preserves both newer anime edits and original mixed
  recovery data. Nested profiles are refused and all levels share one expanded
  size budget.
  Recovery parsing retains the outer ZIP reader across multiple members; export
  limits cumulative history/archive loading and counts archive summaries one at
  a time. Multi-archive import/export and reduced-budget failure tests cover this.
- `migrations/startup.py` prepares SQLite and configuration before `main.py`
  constructs configuration/UI workers. Direct configuration loads archive before
  credential migration can save; controller construction verifies database
  archival before creating services. Interrupted phases resume independently.
  New stores use schema 5 without reading tables; reading configuration defaults
  are removed. Failure stops startup with an error instead of launching workers.
- Companion snapshot ingestion rejects explicit non-anime/conflicting typed
  identities. Desktop and browser direct-AniList mappers reject non-anime metadata.
- Interactive task workers now put results into a Python queue rather than
  emitting a captured Qt signal after its owning dialog may have been destroyed.
  A task-owned 16 ms delivery timer runs only while work is active and delivers
  on the GUI thread; parent destruction drops late results and pending work.

## Reproducing application checks

Run `scripts/build.ps1` and extract the setup into a fresh directory. Use
`python scripts/check_package.py --directory EXTRACTED_APP --output NEW_DIRECTORY`
on Windows. The optional `--previous-directory` accepts the extracted 3.6.2 app.
Keep both copies isolated from normal installations. `scripts/check_browser_overlay.py`,
`scripts/check_firefox.py` and `scripts/check_local_player.py` use local media.
See each script's `--help` for executable paths and output options.

## External setup to resolve

Trusted registry public keys and protected signing environment; repository rights
for `Stxrqzy/anipresence-extensions` and
`Stxrqzy/anipresence-extension-template`; GitHub Pages, browser signing and
Companion deployment. See [community setup](../community/SETUP.md).
