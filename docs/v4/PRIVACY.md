# AniPresence privacy

- **Search:** Opening an anime result can save the last six ordinary queries
  in this profile's local database. Use **Clear recent** in empty search to
  remove them. Scoped searches and commands are excluded. Incognito and privacy
  mode disable recent searches, trending requests and hover previews. Otherwise
  the desktop may request trending titles and metadata for hovered anime from
  AniList. Ordinary searches also send the query to AniList after a pause.
- **Banner artwork:** Choosing an image copies it into the local `banners`
  folder. Removing a background unlinks it from that anime. The local copy
  remains available to other profiles that selected the same image.

- **Marketplace:** browsing and installing require no sign-in. The desktop
  checks signed community item IDs with GitHub Pages. If you select the
  installation-count checkbox, it sends kind, ID, version and SHA-256 to
  the Marketplace. The service uses a keyed hash of the network address
  for deduplication and rate limits. GitHub gist verification is for community
  interactions. Ratings, reviews and GitHub profile information are public.
  [Service details](../../marketplace/API.md).
- **Browser connection:** Bridge sends tab reports to the local desktop
  over loopback. These can include page URLs, titles and playback position.
  When there are no tabs to report, Bridge checks the connection with an
  authenticated local ping containing no page data. The desktop uses the
  browser family and Bridge version for diagnostics and keeps browser tab
  identities in memory. Keep `settings.json` private. Remote debugging is
  optional and disabled by default.
- **Extension health:** [Run Health Check](HEALTH.md) visits selected public
  episode pages in a separate temporary browser profile. These sites receive
  ordinary web requests, including your IP address. Checks use no saved sign-ins,
  block player loads and stop when you switch profiles or enter Incognito.
  Opening the Health tab alone does not start these visits.
- **AI Assistant:** Local + AniList uses title queries and catalogue IDs;
  Library only uses cached data. Selecting Gemini in chat shares your question,
  selected recent Gemini exchanges and relevant anime facts with Google.
  Temporary chats disable local history, not online requests. See
  [modes, context and retention](ASSISTANT.md).

- **Desktop:** Windows DPAPI protects the per-profile Gemini keys alongside
  the other credentials. Portable backups exclude credentials. A raw copy of
  the application data folder is private and is not a portable backup.
  Taste preferences and feedback are stored locally. Private journal entries
  and private Anime Universe ratings are not part of Gemini prompts.
- **AniList:** lookup, catalogue and optional public favorite queries use
  AniList, including your public account name when looking up favorites.
  Global search can send ordinary queries of two or more characters to
  AniList. Commands (`>`) and scoped searches (`@`) stay local. Visible
  discovery rows and poster previews can request catalogue data and artwork.
  Discord publishing, automatic progress and Incognito retain their own
  controls. The tray uses the desktop's existing playback and artwork state.
- **Trailers:** selecting a trailer contacts YouTube or Dailymotion through
  WebView2 or your browser. The provider receives ordinary web requests.
  The embedded player uses a temporary local page on `127.0.0.1`.
- **MyAnimeList:** choosing MAL posters sends the public client ID and anime
  ID to MAL and downloads images from its CDN. Older cached entries can
  require an AniList lookup by ID. Privacy mode and Incognito pause MAL artwork
  requests. Connecting a profile uses a browser callback on `127.0.0.1:8795`.
  Windows DPAPI protects that profile's tokens and pending episode updates.
  Opening the list requests your MAL entries. Saving an edit or enabling
  automatic sync can send an anime ID, status and episode count. Incognito's
  **Pause anime synchronization** covers MAL. Disconnecting clears the local
  connection; you can also revoke access on MyAnimeList.
- **Weekly reports and themes:** reports use the active profile's local
  measurements. Exported custom themes include selected wallpaper and other
  artwork. Review these images before sharing a theme.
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
- **Companion:** desktop pairing shares a library snapshot, supported preferences
  and an encrypted AniList credential with the configured host. One-time links
  are private. The browser verifies each account directly with AniList and uses
  its credential in memory. Secure HttpOnly cookies hold independent session
  secrets. The app shell is cached, not API responses. All tabs in the same
  browser profile share the active account. Anyone with access to that profile
  can switch accounts; use **Manage accounts → Sign out of all accounts** on
  shared devices. Removing an account signs it out of this browser only.
  Only explicitly shared playback positions are available for handoff. Raw
  measured spans, journals, bookmarks, Gemini keys and custom site URLs are
  not sent to the Companion. See [hosting and retention](../../companion/README.md).
