# AniPresence 4.1.1 — Companion sign-in

Includes [The Connected Experience Update](RELEASE_4.1.0.md): Taste DNA 2.0,
Windows tray controls, Netflix detection fixes and Cloud Companion 2.0.

- Fixed the Cloudflare runtime error that stopped AniList requests before
  they were sent. The Companion rejects redirects instead of forwarding credentials.
- Sign-in messages distinguish code exchange, profile checks, rate limits
  and session storage failures.
- Hosts can run the [optional Node backend](../companion/backend/README.md)
  for AniList access while keeping the current website, D1 and paired devices.
  Direct login needs a host with verified access to AniList.

Install `AniPresence-Setup-4.1.1.exe` and reload Browser Bridge 2.1.0.
The website is deployed separately. No additional database migration is
needed for hosts already running 4.1.0 with migration 0005.
