# Visual extension builder

Build a local anime detector in **Extensions → Developer → Open Developer Studio**. You can map page elements, check live playback and export an `.apext` without writing JSON. The project uses ordinary SDK 1 rules, so you can also open it with the CLI or **Advanced · JSON**.

## Create and connect

1. Install or reload **AniPresence Bridge 2.2.2** and refresh the watching tab. Video and attribute picks require both the background worker and that tab's reader to be 2.2.0 or newer. Check the browser's site access and the desktop Bridge connection.
2. Choose **New…** and keep **html5**. Enter a unique lowercase ID such as `my-anime-site`, a display name, your author name and an existing parent folder. The wizard creates a new folder under it.
3. For `https://anime.example.com/play/show/12`, use `anime.example.com` as the exact domain and `/play/` as the watch path. Replace these examples with your site. Avoid a prefix that also matches browsing pages. Include `www.` only if present. Leave out queries and fragments.
4. If the video is inside a frame on a different site, enter only that player's exact public domain under **Embedded player**. This permits player reports from that host, not picking elements inside the frame. Other templates have different permissions and filters.
5. Turn on **Development mode for this account**. Select **Import disabled**. Check the displayed hosts and capabilities: `anime.detect` enables detection, `document.read` reads selected public elements, and `player.read` reads playback. **Inspector** shows the complete saved plan. Choose **Enable reviewed import** if the scope is correct. This activates the imported detector for normal use on this account.
6. Open an episode, wait a few seconds, click **Find tabs** and select its tab. Turn on **Live preview**. The preview reads fresh Bridge reports and runs the same SDK rules as detection. The preview itself issues no playback commands and writes no watch history.

## Map a field

1. In **Visual builder**, choose **Field** and **Read**. Start with `text`. Click **Pick in browser**, switch to the chosen tab and hover over the public value you want. The border shows the target and the notice shows how many elements match. Click once or press Escape to cancel.
2. Back in Studio, check the selector and sample. For repeated elements, try the current episode heading instead of an entire list. The builder accepts a single non-empty match. If necessary change **Read** and pick again.
3. Choose how to keep the value, then click **Use selection**. Repeat for other fields. For example, pick `Harbor Lights Episode 12.50` twice: choose **Before “Episode”** for the anime title and **After “Episode”** for the episode. Check that the preview says `Harbor Lights` and `12.50`.

| Field | What to select |
|---|---|
| Anime title | A series heading, or an element with `data-anime-title`. |
| Episode | The active episode or `data-episode-number`. **Keep label** preserves specials like `OVA 2`. **First number** preserves decimals but can pick a season number from combined labels. |
| Episode title | The individual episode's name, separate from the series title. |
| AniList ID | Only a known positive numeric AniList anime ID. Leave it unset if the site only shows its own ID. |
| Video player | A top-page HTML5 video. Its current time, duration, speed and pause/play state come together from the media element. Page clock labels are not timing sources. |

Text mappings add a first choice and preserve existing fallbacks. A video pick replaces the player selector list because multiple selectors would still allow other videos to win. For embedded playback leave the default `video` rule and declare the player host. Among eligible players the SDK prefers playing videos, then the longest duration.

**Live versus draft:** the active plan keeps supplying fresh data. New text picks are explicitly marked clicked samples and stay frozen until activation. A video pick filters authorized player reports by that video’s ID. Nothing starts collecting a new selector just because it is in a draft. URLs in the preview and captures omit queries and fragments, so query-dependent rules need a separate synthetic test.

## Save, check and share

1. **Validate / Test** runs the project's fixtures against your draft. Inspect **Tests** for expected versus actual values and the first failed conditions or fallback attempts. **Discard draft** restores the saved file. Advanced JSON shares the draft; save or discard before switching files.
2. **Save draft** validates and writes local JSON. To use the changes, import disabled and enable again. Alternatively, before saving, opt into **Hot reload imported project** for that same imported folder. Failed checks or permission expansions keep the previous active version. For new permissions, import and review again.
3. Wait for fresh reports, find tabs again and check **Live preview**. Try another episode, pause, seek and resume. Verify that the rule you added matches, not just a fallback. Changing documents or page URLs requires selecting the tab again.
4. **Capture fixture for review…** opens **Live inspection** for the saved active project. Review paths, titles, settings, selected values and expected results for private information or mistakes. **Save fixture…** writes only after the SDK checks pass. Use a lowercase name like `fixtures/episode-two.json` and keep the unrelated-domain negative test. Synthetic starter fixtures alone cannot establish site compatibility.
5. **Package…** produces a local `.apext` after passing fixtures. **Prepare submission…** makes a local handoff with source, package, digest and instructions. Review documentation, permissions, artwork, license and version before sharing. Neither action publishes or signs anything.

## Troubleshoot the builder

| Symptom | What to check |
|---|---|
| No tabs | Confirm detection is on, Incognito is off and the exact saved project is enabled for the current account. Check the domain, Bridge connection and site permission. Refresh the tab. |
| Page condition blocked | Check the watch path, including its leading slash. Inspect other `when` filters in Advanced mode. |
| No public elements, empty value or not collected | Pick a smaller unique element or a different permitted attribute. Confirm the saved plan was activated. Scripts, forms, editable controls and iframe contents cannot be picked. |
| Transform did not match | Try **Keep label** or pick the number separately. Check the next fallback in **Rule checks**. |
| No player | Start playback and wait for finite duration and current time. Check the exact frame domain and selector. A protected, inaccessible or live stream without a finite duration may be unavailable. |
| Preview stopped | Account, privacy, plan, document, URL or report freshness changed. Check authorization and find the tab again. Each pick expires after 60 seconds and is single-use. |

Use **Advanced · JSON** for more complex filters, fallbacks, structured metadata or additional exact hosts. The same SDK validation, capability checks, field limits and execution deadlines apply. Extensions contain data only; no scripts, arbitrary fetches, credentials or page HTML are needed.
