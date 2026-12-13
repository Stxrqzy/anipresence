# Connected Experience privacy

- **Desktop:** Windows DPAPI protects the per-profile Gemini keys alongside
  the other credentials. Portable backups exclude credentials. A raw copy of
  the application data folder is private and is not a portable backup.
  Taste preferences and feedback are stored locally. Private journal entries
  and private Anime Universe ratings are not part of Gemini prompts.
- **AniList:** lookup, catalogue and optional public favorite queries use
  AniList, including your public account name when looking up favorites.
  Discord publishing, automatic progress and Incognito retain their own
  controls. The tray uses the desktop's existing playback and artwork state.
- **Google:** only when enabled, the desktop sends selected anime IDs,
  titles, status, ratings, repeats, recent examples, metadata, favorite anime,
  characters and creators, genre feedback, weights and candidate data.
  The API key authenticates the HTTPS request in a header. The prompt excludes
  account identifiers, credentials, browsing links and notes. The request uses
  `store: false`; Google's separate processing, retention and
  [API terms](https://ai.google.dev/gemini-api/terms) still apply. Free-tier
  data may be used to improve Google products. Turning off Gemini cannot
  recall an already transmitted request.
- **Netflix:** the reader uses the active watch page's exposed labels and
  video state. The loopback Bridge passes playback context to the desktop.
  The AniList resolver uses a title, not a Netflix URL. No Netflix password,
  cookies, manifest or protected media are needed.
- **Companion:** direct OAuth profiles store encrypted grants, public profile
  details, preferences, expiry and optional desktop links on the host. A
  browser holds an HttpOnly session cookie and in-memory library snapshots.
  Public catalogue requests go to AniList. The service worker caches the app
  shell, not API responses. Sign out on shared devices. Removing a profile
  deletes its device grant; revoke application access on AniList to invalidate
  the underlying authorization. If the host uses the [optional Node service](../../companion/backend/README.md),
  that server also processes the authorization code, grant, AniList queries,
  library data, edits and linked-account verification in memory over HTTPS.
  It has no database access or profile encryption key.
- **Optional pairing:** paired mode shares a library snapshot, supported
  preferences and an encrypted credential with the configured host. Legacy
  paired browsers retrieve their own credential into memory. Linking to OAuth
  verifies both AniList users and can import initial supported preferences.
  Only explicitly shared playback positions are available for handoff. Raw
  measured spans, journals, bookmarks, Gemini keys and custom site URLs are
  not sent to the Companion. See [hosting and retention](../../companion/README.md).
