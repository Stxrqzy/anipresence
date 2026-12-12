# AniPresence cloud companion

A responsive web/mobile companion on **Cloudflare Workers + D1**. The desktop
is needed to pair initially; afterwards the web app works independently.

Default address: **https://anipresence-companion.tnahexy.workers.dev**.
It is prefilled in desktop Settings. Select **Connect → Pair device** with your
active AniList account to use it. Deployment steps below are for self-hosting.

**4.0 upgrade:** this checkout does not deploy the hosted service. Back up D1,
apply outstanding migrations including `migrations/0004_continuity.sql`
(`npm.cmd run db:remote` for your configured deployment), then deploy the updated
Worker and web assets. Keep the existing `TOKEN_KEY`. The following secret
generation example is for a new deployment only.

## What syncs

- AniList library and confirmed episode progress, including corrections.
- Favorite/avoided genres, recommendation feedback, theme, and supported
  streaming-service preferences.
- Local-time airing calendar from your library, seasonal discovery, trailers,
  and recommendations explained using your ratings and taste.
- Explicit **Share position** from the desktop timeline stores a single encrypted
  handoff in the paired vault: anime ID, episode label, position and duration.
  Authenticated `GET /api/continuity` loads the current revision; a write must
  match that revision. Load again after a conflict. Positions expire after seven
  days and can be cleared on desktop or web. Handoffs never advance AniList.

Local measured watch time, browser-detection state, custom streaming URLs and
desktop credentials/settings are not uploaded. AniList remains the source of
truth for progress. The desktop checks the companion every 90 seconds while
running; the web app has a **Sync AniList** action. Personal seasonal results are ranked within the
chosen season/page; desktop recommendations also use AniList recommendation seeds.

## Deploy to your Cloudflare account

Prerequisites: Node.js 22+ and a Cloudflare account on Workers Free. From this folder:

```powershell
npm.cmd ci
npx.cmd wrangler login
npx.cmd wrangler d1 create anipresence
```

Copy the returned database UUID into `d1_databases[0].database_id` in
`wrangler.jsonc`, replacing this deployment's database ID. Then:

```powershell
npm.cmd run db:remote
node -e "process.stdout.write(require('node:crypto').randomBytes(32).toString('hex'))" | npx.cmd wrangler secret put TOKEN_KEY
npm.cmd run deploy
```

`TOKEN_KEY` encrypts AniList tokens with AES-GCM. Keep the same secret across
deployments; replacing it requires reconnecting AniList accounts. Never put
tokens or this secret in `wrangler.jsonc` or commit them.

Copy the deployed `https://…workers.dev` origin to desktop **Settings → Cloud
companion · Phone & web**, then:

1. Connect the active AniList account.
2. Select **Connect**, then **Pair device**.
3. Open the one-time link on your phone or another browser within ten minutes.
4. Optionally add the app to your home screen through your browser's install menu.

No additional OAuth application is needed: the desktop verifies the token owner
directly with AniList, then supplies its existing authorization to the Worker
over HTTPS. AniList blocks requests from shared Cloudflare server addresses, so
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
- Static assets: free, unlimited requests.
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
npx.cmd wrangler deploy --dry-run
```

For local authenticated development, create an ignored `.dev.vars` containing
`TOKEN_KEY="<a local-only random secret of at least 32 characters>"`. The desktop
only accepts deployed HTTPS origins. Tests use isolated SQLite databases and
stub AniList responses; they never change a real account.

The app shell is cached for offline startup; authenticated responses are not
cached. Library/progress actions require connectivity. Reminders operate while
the companion is open and browser notification permission is granted; background
push notifications are not implemented.

Progress edits verify the latest AniList progress before saving and use an
account lease to serialize requests from companion devices. AniList does not
offer transactional compare-and-swap against changes from other applications.
Preference edits use D1 revision checks; a conflict requires refreshing the newer
version rather than blindly overwriting it.
