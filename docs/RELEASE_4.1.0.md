# AniPresence 4.1.0 — The Connected Experience Update

The desktop still detects playback, publishes Discord Rich Presence, tracks
measured viewing on AniList and helps you choose anime. Bring your own player.

## What changed

- **Taste DNA 2.0:** Discovery's **For you** ranks verified AniList anime,
  explains its suggestions, and offers sections for recent interests, themes,
  studios, hidden gems, shorter shows, upcoming anime and planning. Feedback
  and weights apply per profile. [Optional Gemini](v4/GEMINI.md) can reorder
  candidates, never create library entries.
- **Windows tray:** left-click for artwork, playback progress, account and
  connection status, privacy, detection, sync and player controls. The
  right-click menu remains available.
- **Netflix:** Bridge 2.1.0 and CDP now collect player labels even when the
  tab title says only “Netflix”. The adapter checks AniList matches, keeps
  ambiguous episodes out of tracking and offers manual correction.
  [Coverage and live acceptance](v4/NETFLIX.md).
- **Cloud Companion 2.0:** a configured host can sign in directly through
  AniList, manage several accounts and edit status, score and progress without
  a running desktop. Pair optionally to load a shared position.

## Upgrade

Use `AniPresence-Setup-4.1.0.exe` and reload the bundled Bridge. Separate
artifacts are `AniPresence-Bridge-2.1.0-chromium.zip` and
`AniPresence-Bridge-2.1.0-firefox.xpi` (unsigned development packages).
See the [migration guide](v4/MIGRATION.md) and [privacy notes](v4/PRIVACY.md).

The desktop installer does not deploy the website. The host owner must
configure [OAuth, D1 and hosting](../companion/README.md) and verify backend
access to AniList. Authenticated Netflix playback, a real Gemini request
and the hosted OAuth round trip require separate live acceptance.
