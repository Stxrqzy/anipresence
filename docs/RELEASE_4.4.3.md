# AniPresence 4.4.3 · Restore missing logos and episode artwork

**[Download the Windows installer](https://github.com/Stxrqzy/anipresence/releases/download/v4.4.3/AniPresence-Setup-4.4.3.exe)** · [User guide](https://github.com/Stxrqzy/anipresence/blob/v4.4.3/docs/v4/GUIDE.md)

Cache cleanup could remove artwork while AniPresence still had its download links. This left some titles without logos and made episode cards repeat the series banner. History could still show images that remained on disk.

AniPresence now downloads missing images as you browse. Poster grids request only posters, and episode stills load as you scroll. A failed download keeps its link for a later attempt.

## Updating

Exit AniPresence from the system tray, run Setup, then reopen the affected anime while online. **Keep your existing cache and TMDB settings.** If a download fails, revisit the page after five minutes. When a title has no logo or an episode has no still, you'll still see the text title or series artwork.

Bridge 2.2.3 is unchanged. The Chromium ZIP and Firefox XPI are unsigned development packages.

**Windows installer SHA-256**
```text
7a83d567dda09e64d6a824368a7baa3081e295298cafbbb5d0501f014e4c10a6
```
