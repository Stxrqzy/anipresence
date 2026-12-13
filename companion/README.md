# AniPresence Cloud Companion 2.0

This is the 4.1.1 web/mobile app and backend for Cloudflare Workers + D1.
The default desktop host is **https://anipresence-companion.tnahexy.workers.dev**.
Installing desktop 4.1.1 does not update a running host.

## Sign in and manage accounts

On a configured host, choose **Continue with AniList**, sign in on AniList
and authorize the Companion. You don't need a desktop, a developer account,
an app registration or an access token. Use **Sync AniList** for fresh list
data. Select an anime in Library or Discover to edit or add a list entry.
Check the episode total, status and score before saving. A score of 0 clears
the rating. These actions write to AniList, independent of desktop detection.

Open the profile menu for **Add account**. AniList uses its current browser
login: switch users on anilist.co first. Authorizing the same numeric account
renews the existing profile. Choose a row to switch, **Manage accounts** to
remove a profile, or sign out of the current account or all accounts **on this
browser**. This does not sign you out on AniList. Removed profiles lose their
device-specific preferences; the AniList list stays intact.

To link a desktop, open its one-time pairing link while signed into the
matching profile and confirm, or choose **Settings → Link existing paired
browser**. The server verifies both tokens' AniList Viewer IDs before linking.
A new profile can import the paired preferences once. Subsequent OAuth
preferences belong to this device and account. **Unlink desktop** removes
access to the handoff. Existing paired browsers can continue in paired mode.

## What syncs

- AniList library and confirmed episode progress, including corrections.
- In paired mode: favorite/avoided genres, basic recommendation feedback,
  theme, notification and supported streaming-service preferences.
- Local-time airing calendar from your library, seasonal discovery, trailers,
  and recommendations explained using your ratings and taste.
- Explicit **Share position** from the desktop timeline stores a single encrypted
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

**Rollout prerequisite:** previous deployments encountered AniList blocks
on shared Cloudflare egress. Test both the code exchange and authenticated
GraphQL Viewer on an approved staging host with a separate D1 database,
key and OAuth application. A local dry run or `oauth:true` health response
cannot verify that connection. If access fails, retain paired mode and resolve
egress with AniList and the provider before advertising direct sign-in.
Never move the secret or code exchange into client JavaScript.

**Optional server-side hosting:** if AniList rejects requests from your
Worker, use the [Node backend setup](backend/README.md) on an approved
HTTPS host. The Worker still owns the browser callback and session. The
Node service handles code exchange and authenticated AniList queries for
OAuth profiles, including verification of optional desktop links. The
existing client-direct pairing path is independent of this setting.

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
   slash. Register **one host-owned** [AniList OAuth client](https://anilist.co/settings/developer)
   with redirect `https://anipresence-companion.tnahexy.workers.dev/api/cloud/callback`
   or `<your-origin>/api/cloud/callback` for a different host. Use the official
   [authorization code flow](https://docs.anilist.co/guide/auth/authorization-code).
   This callback is separate from the desktop's loopback client.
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

5. With deployment authorization, enter the AniList client credentials
   at Wrangler's secret prompts. Apply outstanding migrations in order
   (0001–0005), including `0004_continuity.sql` for older hosts and
   `0005_oauth.sql` for web profiles. Deploy the Worker and assets together:

```powershell
npx.cmd wrangler secret put ANILIST_CLIENT_ID
npx.cmd wrangler secret put ANILIST_CLIENT_SECRET
npm.cmd run db:remote
npm.cmd run deploy
Invoke-RestMethod "https://anipresence-companion.tnahexy.workers.dev/api/health"
```

6. Substitute your origin for the health URL. Expect `version: 4.1.1`,
   `companion: 2.0`, `oauth: true` and `transport: client-direct` (the
   retained pairing protocol). On staging, check denial/retry, duplicate and
   second-account login, profile switching in two tabs, direct sync with the
   desktop off, one reversible test-list edit, wrong-owner pairing rejection,
   same-owner handoff, unlinking, removal and sign-out-all. Confirm no API
   responses in Cache Storage or OAuth credentials in web storage.
7. If deployment fails, roll the Worker and assets back to the recorded
   version; migration 0005 is additive and can remain in place. Preserve
   the database and encryption key. Restore a protected export to a separate
   database for inspection before considering any destructive recovery.

### Security and retention

The Worker exchanges the code directly or via the configured backend, verifies `Viewer.id`, and
encrypts grants with AES-GCM under `TOKEN_KEY`. Never commit real secrets,
log callback query strings, or enable request/body tracing for these routes.
The 10-minute single-use state is bound to a separate browser nonce and
the device cookie. Device sessions use rotating random `__Host-` Secure,
HttpOnly, SameSite=Lax cookies; only hashes are persisted for lookup.
Profile requests require the active ID and revision; mutations also check
Origin. A 401 invalidates that profile. Reauthorize after expiration.
The maximum session lifetime is 30 days from authorization. Expired sessions
are rejected immediately; stale device rows and challenges are pruned on
new login attempts. Removing a profile deletes its stored grant, and signing
out everywhere on this browser cascades to its web profiles and invalidates
its paired session. To revoke authorization globally, use AniList settings.

### Optional paired mode

Copy the deployed `https://…workers.dev` origin to desktop **Settings → Cloud
companion · Phone & web**, then:

1. Connect the active AniList account.
2. Select **Connect**, then **Pair device**.
3. Open the one-time link on your phone or another browser within ten minutes.
4. Optionally add the app to your home screen through your browser's install menu.

For this mode no additional OAuth application is needed: the desktop verifies the token owner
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
