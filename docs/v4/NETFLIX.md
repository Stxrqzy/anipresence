# Netflix detection and live acceptance

Bridge 2.0.1 could report a playing video while forwarding only a generic
“Netflix” title. The domain matched, but **“Matching domain, but no episode
metadata was extracted from this snapshot.”** and **“Video found · title not
recognized”** were possible before any AniList search. A working connection
alone could not recover the title.

## Check your setup

1. Install desktop 4.1.0. Check **Extensions → Installed → Netflix** is enabled
   at 1.1.0. Reload Bridge, refresh each watching tab and check the worker and
   open-tab readers both report **2.1.0**. Verify Netflix site permission.
2. Play a title you can access normally on a `/watch/…` page. Listings,
   previews and browse pages don't count. Focus the playing tab and reveal
   the controls briefly. Check detection diagnostics for the player, Netflix
   label source, title, episode and AniList match.
3. If the number is unknown or a season maps to multiple releases, use
   **Correct title / episode** and enter the exact AniList season title and
   episode within that entry. The correction is scoped to the watch page.
   Do not extrapolate a season offset. When only a generic title is available,
   detection waits for evidence or correction.

The shared Bridge/CDP reader uses player headings and spans, accessible
labels, Media Session, watch-specific JSON-LD and the page title. Labels may
survive hidden controls for the same player; navigation or a new media source
invalidates previous labels. No playback IDs are treated as episode numbers.
A unique normalized AniList title/alias is required. A matching film can be
episode 1; missing series ordinals and out-of-range numbers are held. A title
alone cannot distinguish every live-action remake from an identically named
anime. Check the match before enabling sync.

## Manual acceptance with an authorized account

Automated evidence is from synthetic fixtures (`tests/fixtures/netflix.json`,
`tests/extension_metadata.cjs` and `tests/test_controller_extension.py`).
It does **not** establish that current authenticated Netflix layouts work.

- Start with sync off. Check a known anime on each supported browser. Verify
  the displayed title, season, episode, poster and Discord timer; pause/resume,
  hide and reveal controls, seek and let the next episode autoplay.
- Change seasons, switch language, use Back/Forward, open another playing tab,
  close the active one and leave playback. Verify old data never becomes the
  new episode. Repeat with a movie, a special, a non-anime title and an
  ambiguous split season. Unknowns should wait for correction.
- Check Incognito and Spoiler Shield. On an authorized test list verify that
  seeking to credits alone cannot advance progress. A numbered match needs
  both 90% measured coverage and 90% position. Check rewatches separately.
- If extraction fails, record browser and Bridge versions, locale, visible
  controls, source category and sanitized labels like `Example · S2:E3`.
  Replace the title and episode name, use a fake watch ID and omit account
  data, URLs, screenshots with profiles, network captures, cookies and tokens.
  Never collect protected media or private player internals.
