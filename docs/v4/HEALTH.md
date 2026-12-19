# Extension Health Center

Open **Extensions → Health**. The first panel shows detection and Bridge status
for the active profile. The list includes installed extensions only. Search by
name, ID, publisher or domain; filter by status to narrow the list. Select a row
or press **Enter** for diagnostics. Right-click or use **Shift+F10** for actions.

**Run Health Check** verifies local installations and automatically opens a
reviewed public episode for each eligible extension in a temporary Chrome or
Edge profile. It checks the series and episode number, closes each test tab
and removes the temporary profile. Choose **Cancel** to stop. Your existing
tabs, sign-ins, watch history, Discord presence and AniList progress stay separate.

The automatic checks cover WatchCartoonOnline, ani.pm, Bilibili, Miruro,
WCOFun and signed community installations of AnimeX and ReAnime. Access
depends on the site and region. Select a row for the reason a check was
skipped. For other extensions, open an episode yourself and use **Test Detection**.
The two-second refresh of session observations does not open pages.
Use **Updates → Check for Updates** to fetch a fresh signed catalogue.

## Read the result

| Status | What it means | What to do |
| --- | --- | --- |
| Waiting | No matching extraction attempt in this session. | Play an episode on a supported domain. |
| Skipped | No verified public episode was available, or the browser or site prevented a check. | Check the explanation in details. This result does not indicate an extension failure. |
| Healthy | The most recent attempt extracted metadata. | Check the title and episode in Overview. Extraction alone does not verify playback, a correct AniList match or successful sync. |
| No match | The adapter ran without extracting usable metadata. Navigation pages can do this. | Open the episode, show the player controls, refresh the tab and try **Test Detection**. |
| Conflict | Multiple enabled adapters matched a page. Diagnostics show the candidates and winner. | In **Configuration**, prefer one adapter for the exact host or set a lower priority number to run it earlier. Clear the preference or restore the priority default to undo. |
| Malfunctioning | An adapter failed or its settings could not be loaded. | Check configuration, test again, or roll back a recent change. A later success clears the active error while retaining the previous error time for this session. |
| Incompatible | The installed version needs a different desktop or Bridge version. | Review the requirements in **Compatibility & permissions** and check for updates. |
| Blocked | Verification or a required policy check failed. | Read the reason in details. Check for a trusted replacement. Development projects require development mode in Studio. |
| Disabled | This profile has turned the extension off. | Review permissions and choose **Enable** when ready. |
| Private | Session diagnostics are hidden. | Leave Incognito and privacy mode before testing or copying diagnostics. |

**Installed** shows the profile's enabled state, installed version, source and
update status. These are separate from session health. An enabled extension
may still be waiting for a matching page.

## Troubleshoot

1. If detection is paused, select **Resume Detection**. Compare the reported
   Bridge worker and tab reader versions with **Expected**. Reload or update
   Bridge in the browser and refresh existing tabs. **Bridge Folder** opens
   the bundled extension directory. If a token mismatch is reported, check
   the Bridge Options page.
2. Select an enabled extension and choose **Test Detection**. This reads only
   existing Bridge video reports, not CDP-only data. It does not control a
   player, publish presence, change tracking or write to the health history.
3. Check **Episode check**, **Last live attempt**, **Last live success**, **Last error**,
   domains, permissions, version requirements and SHA-256 in details. The
   last successful live extraction can show the series, episode, season and
   AniList ID. **Restart Extension** clears that detector's observations and
   rebuilds the trusted plans on the next detection tick. For an overlap, review the
   selected adapter before changing priorities.
4. **Reinstall** restores a bundled or migrated local descriptor, or rechecks
   a signed package against the current catalogue before installing it again.
   **Restore Bundled** in Installed lets you review and restore a removed
   bundled extension without changing other installations. For signed files,
   choose **Install Local**. For a local development snapshot, use
   **Developer → Import Project** or **Open Developer Studio**.
5. **Rollback** requires a trusted, compatible previous version. If an update
   is queued for the end of playback, cancel the queue first. **Reset settings
   and disable** clears the extension's settings and turns it off. **Uninstall**
   removes it from this profile, including a local project's imported snapshot.
   The original project folder stays on disk.

## Privacy and support

Session observations live in memory. They are scoped to the current profile;
switching profiles or entering Incognito clears them. Incognito and privacy
mode suppress new session observations, detection tests and diagnostic copies.
Installed package metadata and controls remain available.

**Export Diagnostics…** saves a plain text file for the selected extension.
**Copy Diagnostics** copies a text summary of all installed extensions from
Health, or just one from its details. It includes desktop and Bridge versions,
extension IDs (local projects are anonymized), versions, statuses and times.
It omits page titles, URLs, accounts, tokens, project paths, settings and raw
errors. Review the clipboard before sharing. **Report Issue** opens the app
or community issue form without attaching a report. Diagnostic reports stay
local. Public episode checks expose your network address to the sites visited.
