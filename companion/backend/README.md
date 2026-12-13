# AniPresence · AniList backend

**Legacy OAuth deployments only.** The 4.1.2 website uses desktop pairing
and needs no additional backend. These instructions are for older OAuth
clients with the matching Worker API explicitly enabled (`ENABLE_WEB_OAUTH=true`).

Use this optional service when the Companion Worker cannot reach AniList.
Run it on an HTTPS host you control that is permitted to use AniList's API.
The website, OAuth callback, browser sessions, encrypted profiles, desktop
pairing and account checks stay on the existing Worker and D1 database.
Only deploy this together with a Worker that supports `ANILIST_BACKEND_ORIGIN`.

## 1. Check the host

Use Node 24 or the supplied Dockerfile. There are no npm dependencies or
persistent files. From this directory on the candidate server, check public
GraphQL access before adding credentials:

```sh
node --input-type=module -e "import {graphql} from './provider.mjs'; const r=await graphql('query { GenreCollection }',{},''); console.log(r.status,Array.isArray((await r.json().catch(()=>null))?.data?.GenreCollection))"
```

Expect `200 true`. A failure here needs attention from the hosting provider
or AniList. A pass still requires testing the real OAuth flow in staging.

## 2. Configure the Node service

Supply these values through the host's secret manager. Use a separate staging
origin, AniList application, D1 database and keys for acceptance testing.

| Setting | Value |
|---|---|
| `COMPANION_ORIGIN` | HTTPS **website** origin without a trailing slash, e.g. `https://anipresence-companion.tnahexy.workers.dev` |
| `ANILIST_CLIENT_ID` | Same numeric application ID as on the Worker |
| `ANILIST_CLIENT_SECRET` | Secret for that AniList application |
| `ANILIST_BACKEND_KEY` | New random 32-byte key encoded as 64 lowercase hexadecimal characters, shared only with this Worker |

Generate the backend key in a password manager or run the following in a
private PowerShell window to copy it to the clipboard. Clear the clipboard
after entering it in both secret managers. Never reuse or copy `TOKEN_KEY`.

```powershell
node -e "process.stdout.write(require('node:crypto').randomBytes(32).toString('hex'))" | Set-Clipboard
```

Start with `node server.mjs` (defaults to `127.0.0.1:8080`) behind an HTTPS
reverse proxy. For a managed container, build from this directory with
`docker build -t anipresence-backend .`; the image binds `0.0.0.0` on
the platform's `PORT` or 8080. Expose only the managed HTTPS endpoint.
Use an always-on service with at least 25 seconds per request. Disable
request/response capture, authorization header logging, caching and automatic
POST retries. The service processes codes, grants and AniList data in memory.
It accepts only exchange, viewer, library, entry check and save operations.

`GET /health` should return `{"service":"AniPresence","protocol":1}`.
An unauthenticated `POST /v1/anilist` should return 403. Neither check calls
AniList. Do not register the backend as the AniList callback: keep
`<COMPANION_ORIGIN>/api/cloud/callback`.

## 3. Connect the Worker

From `companion/` in the **intended environment**, set the backend key using
`npx.cmd wrangler secret put ANILIST_BACKEND_KEY`. Keep the existing Worker
secrets. Deploy the matching Worker code with both origins in `vars` in the
target Wrangler configuration, or supply both at deploy time:

```powershell
npm.cmd run deploy -- --keep-vars --var "COMPANION_ORIGIN:https://website.example" --var "ANILIST_BACKEND_ORIGIN:https://backend.example"
```

Substitute the exact HTTPS origins; persist both for subsequent deployments.
The Worker requires the backend key and origin together. An incomplete
configuration disables OAuth. It never falls back to sending the same code
or edit twice. No new migration is required after `0005_oauth.sql`.

Verify sign-in, library load, account switching, desktop ownership checks and
a reversible test-list edit in staging before repeating on production. Check
that the browser talks only to the website for private data. For rollback,
restore the prior Worker version and bindings, leaving D1 and its encryption
key intact. Direct mode requires the original Worker client secret and both
backend settings absent; it still needs AniList connectivity from Cloudflare.
