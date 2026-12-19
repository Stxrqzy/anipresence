# AniPresence Cloud Companion 2.0

This is the 4.1.2 web/mobile app and backend for Cloudflare Workers + D1.
The default desktop host is **https://anipresence-companion.tnahexy.workers.dev**.
Installing desktop 4.1.2 does not update a running host.

## Sign in and manage accounts

1. Choose your AniList account on Windows. Open **Settings → Cloud companion
   · Phone & web**, select **Connect** if needed, then **Pair device**.
2. Open the private link in your browser, or paste it into **Pair this browser**.
   The link works once within ten minutes. Only use links from your own desktop.
3. Switch desktop accounts and repeat in the **same browser profile**. Open
   each new link directly or select your name → **Pair another account**.
4. Select your name and choose any paired account. All tabs in that browser
   follow the selection. Each of up to 16 accounts has its own 30-day session.
   Pairing the same AniList account again replaces its session in this browser.
5. **Manage accounts** removes one account or signs out all accounts from this
   browser. Other browsers and the desktop keep their own sessions.

After pairing you can close the desktop. Use **Sync AniList** to refresh the
list. Select an anime in Library or Discover to edit or add a list entry.
Confirm the episode total, status and score before saving. A score of 0 clears
the rating. These actions write directly to AniList from the browser.

## What syncs

- AniList library and confirmed episode progress, including corrections.
- In paired mode: favorite/avoided genres, basic recommendation feedback,
  theme, notification and supported streaming-service preferences.
- Local-time airing calendar from your library, seasonal discovery, trailers,
  and recommendations explained using your ratings and taste.
- **Settings → Cloud Companion → Playback handoff → Share position** stores a single encrypted
  handoff in the paired vault: anime ID, episode label, position and duration.
  Authenticated `GET /api/continuity` loads the current revision; a write must
  match that revision. Load again after a conflict. Positions expire after seven
  days and can be cleared on desktop or web. Handoffs never advance AniList.

Local measured watch time, browser-detection state, custom streaming URLs,
journals, bookmarks and Gemini keys stay local. AniList remains the source of
truth for progress. The desktop checks the companion every 90 seconds while
running; the web app has a **Sync AniList** action. Personal seasonal results are ranked within the
chosen season/page; desktop recommendations also use AniList recommendation seeds.

## Host owner: configure and deploy

Pairing needs only the existing Worker, its assets, D1 and `TOKEN_KEY`.
Shared Worker requests to AniList received HTTP 403; the desktop and paired
browser use AniList directly. No Node host, web client secret or OAuth
registration is required. Legacy web sign-in initiation is disabled by
default, including on Workers with previously configured AniList secrets.

Use Node.js 22.13+ with `node:sqlite`, Wrangler and a Cloudflare account.
Run these commands from `companion/` for the intended environment:

```powershell
npm.cmd ci
npm.cmd test
npm.cmd run build
npx.cmd wrangler login
npx.cmd wrangler whoami
```

1. Confirm the account, Worker name and D1 UUID in `wrangler.jsonc`. **New
   hosts only:** `npx.cmd wrangler d1 create anipresence` and use the
   returned database UUID. Never reuse the repository's production UUID
   for staging. Keep `DB`, `ASSETS`, worker-first routing and `./public`.
2. Set `vars.COMPANION_ORIGIN` to the exact HTTPS origin, no path or trailing
   slash. Keep `ENABLE_WEB_OAUTH` unset for the paired website.
3. **Existing hosts:** preserve `TOKEN_KEY`, record the previous Worker
   version, and back up D1 to protected storage outside the repository. The
   export contains private data. For example, with an existing private folder:

```powershell
npx.cmd wrangler d1 export anipresence --remote --output "$env:USERPROFILE\PrivateBackups\anipresence-before-410.sql"
npx.cmd wrangler d1 migrations list anipresence --remote
```

4. **New hosts only:** create a random encryption secret once:

```powershell
node -e "process.stdout.write(require('node:crypto').randomBytes(32).toString('hex'))" | npx.cmd wrangler secret put TOKEN_KEY
```

5. With deployment authorization, apply outstanding migrations in order
   (0001–0005). Skip `db:remote` if already current. Multi-account pairing
   uses the existing schema. Deploy the Worker and assets together:

```powershell
npm.cmd run db:remote
npm.cmd run deploy
Invoke-RestMethod "https://anipresence-companion.tnahexy.workers.dev/api/health"
```

6. Substitute your origin for the health URL. Expect `version: 4.1.2`,
   `companion: 2.0`, `multi_pairing: true`, `oauth: false` and `transport:
   client-direct`. Check a legacy pairing, duplicate and second-account links,
   switching in two tabs, direct sync with the desktop off, one reversible
   test-list edit, wrong-owner rejection, handoff, removal and sign-out-all.
   Confirm no API responses in Cache Storage or credentials in web storage.
7. If deployment fails, roll the Worker and assets back to the recorded
   version; migration 0005 is additive and can remain in place. Preserve
   the database and encryption key. Restore a protected export to a separate
   database for inspection before considering any destructive recovery.

### Security and retention

The browser exchanges the link for a pending HttpOnly cookie and checks
`Viewer.id` and the username before adding a session. Valid single-account
`ap_session` cookies are retained on upgrade. `__Host-ap_pairs` holds the
independent random session secrets in a Secure, HttpOnly, SameSite=Strict
cookie. Only hashes are stored in D1. Switching rotates the profile revision
without extending any session's D1 expiry. Stale tabs cannot use the new
selection with an old revision. Pairing mutations require same-origin requests.
Never log links, requests, responses, session cookies or authorization headers.

The desktop verifies the token owner
directly with AniList, then supplies its existing authorization to the Worker
over HTTPS. Because of earlier blocks on shared Cloudflare egress,
the desktop and paired browsers make AniList requests directly. The Worker
encrypts the token and issues independent device sessions. Paired browsers fetch
their credential over HTTPS into memory only; it is not stored in localStorage,
service-worker caches or browser cookies. The browser verifies Viewer before use.
Vault access is scoped to the SHA-256 digest of the full credential, never to a
client-asserted username or user ID. Reauthorizing AniList with a different token
creates a separate vault; pair other devices again after reconnecting.
Pairing links are
single-use; web sessions use Secure/HttpOnly/SameSite cookies and expire in 30 days.
Desktop sessions also expire in 30 days. Reconnect/pair again when needed.

**Disconnect desktop** signs out only that desktop. Web Settings can sign out
the current browser or disconnect every device and delete the account's cloud
data. This does not delete the AniList library.

## Free-tier limits

No paid bindings or scheduled jobs are required. Cloudflare currently includes:

- Workers: **100,000 dynamic requests/day**, **10 ms CPU/request**.
- This configuration runs the Worker before assets for security headers;
  budget for those invocations as well as API traffic.
- D1: **5 million rows read/day**, **100,000 rows written/day**, **5 GB storage**.

Usage is shared across your account and paired users. Free-tier limits can
interrupt service when exhausted. Seasonal catalogue and library requests use
the paired device's connection to AniList. Monitor usage in Cloudflare before
sharing a deployment widely. AniList has separate rate limits.

Sources: [Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/)
and [D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/).

## Local development and checks

```powershell
npm.cmd ci
npm.cmd test
npm.cmd run db:local
npm.cmd run dev
npm.cmd run build
```

Copy `.dev.vars.example` to the ignored `.dev.vars` for local development.
Use disposable values and a registered HTTPS staging origin for live OAuth.
The desktop only accepts HTTPS origins. Tests use isolated SQLite databases
and stub AniList responses; they never change a real account. `npm.cmd run
build` writes the Worker bundle to `.wrangler/production` and checks the
static files in `public/` without publishing.

The app shell is cached for offline startup; authenticated responses are not
cached. Library/progress actions require connectivity. Reminders operate while
the companion is open and browser notification permission is granted; background
push notifications are not implemented.

Progress edits verify the latest AniList progress before saving and use an
lease (per paired vault or per OAuth device/profile). AniList does not
offer transactional compare-and-swap against changes from other applications.
Preference edits use D1 revision checks; a conflict requires refreshing the newer
version rather than blindly overwriting it.
