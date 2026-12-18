# Marketplace Worker — shared frontend contract

Production origin: `https://anipresence-marketplace.tnahexy.workers.dev`.
Use relative URLs, same-origin cookies and JSON. For **every browser mutation**
send `Content-Type: application/json`, `X-Marketplace: 1` and a JSON body (`{}`
if empty); the browser supplies `Origin`. Failures are `{error: "message"}`
with a non-2xx status (401 sign in again, 403 forbidden, 429 slow down).
Times are Unix seconds. Render all user text as **plain text**, never HTML.
Use local scripts and styles; no inline scripts or external embeds.

## GitHub sign-in (no OAuth configuration)

- `GET /api/me` → `{user: null}` or `{user}`.
  User: `{id,login,avatar,moderator,banned}`. `id` is the numeric GitHub user ID.
- `POST /api/auth/challenge` `{login}` → `{code,filename,expiresAt}`.
  Ask the user to open <https://gist.github.com/> in another tab and create
  a new **secret or public** gist as that GitHub user, with the supplied filename
  and just the code as its contents. Keep this browser session open.
- `POST /api/auth/verify` `{gist}` (gist URL or ID) → `{user}`. The proof
  expires after 10 minutes; the user can delete the gist after signing in.
  `POST /api/auth/logout` `{}` → `{ok:true}`.

## Catalogue and activity

- `GET /api/stats` → `{items: {"kind/id": {downloads,installs,rating,count,trending}}}`.
  Rating is mean stars (0 when unrated), count is visible ratings, trending
  is a numeric recent activity score (higher first).
- `GET /api/download/{kind}/{id}` → verified attachment or error. Link here,
  never to `/packages/` directly. URL-encode each segment. Community downloads
  and install reports require an unexpired `registry.expires` for extensions
  or `registry.creative.expires` for themes, presets and layouts. Missing or
  expired authority returns 503; these entries remain browsable. Official
  local content is independent of these feeds. Bundled entries have no package.
- `HEAD /api/download/{kind}/{id}` verifies the same bytes and returns
  `X-Content-SHA256` without recording a download. Both methods share the
  per-address rate limit.
- `POST /api/installed` `{kind,id,version,sha256}` → `{ok:true}`; opt-in
  native client only, JSON without Origin, credentials or personal identifiers.

## Community

- `GET /api/reviews/{kind}/{id}?sort=newest&offset=0` → `{reviews,mine,total,next}`.
  Sort: `newest`, `helpful`, `highest`, `lowest`. `mine` is the viewer's
  review or null; `next` is an offset or null. Page size 20.
  Review: `{id,kind,itemId,author,rating,body,createdAt,updatedAt,helpful,
  viewerHelpful,reported,hidden}`. `id` is a positive integer. `author` is a User.
- `PUT /api/reviews/{kind}/{id}` `{rating,body}` → `{review}`. Creates or
  edits your one review per item. Integer 1–5; plain text body optional
  (empty string for stars only), max 1500 characters.
- `DELETE /api/reviews/{reviewId}` `{}` → `{ok:true}` (own visible review).
- `POST /api/reviews/{reviewId}/helpful` `{helpful:true}` or `{helpful:false}`
  → `{ok:true}`. `POST /api/reviews/{reviewId}/report` `{reason}` (1–500
  characters) → `{ok:true}`. No self-votes or self-reports.
- `GET /api/profiles/{login}?offset=0` → `{user,reviews,total,next,helpful,published}`.
  Public GitHub-backed profile; `published` is an array of `kind/id` keys
  matching the catalogue publisher. Unclaimed catalogue publishers have
  `user.id: null` until their first verified sign-in. Reviews use the same
  schema as above.

## Moderation (verified GitHub ID 115488180 only)

- `GET /api/moderation?offset=0` → `{reports,next}`; each open report is
  `{id,review,reporter,reason,createdAt}`. Add `&view=hidden` → `{hidden,next}`
  (reviews) or `&view=banned` → `{banned,next}` (users) to undo actions.
- `POST /api/moderation` `{action,reviewId}`; action `hide`, `restore` or
  `dismiss` (resolve reports). For `ban` / `unban` send `{action,userId}`
  with the numeric GitHub ID instead. Response `{ok:true}`. Bans suppress
  the user's reviews and prevent community writes.

## Deployment requirements

- Bind the dedicated D1 database as `DB` and apply `migrations/0001_community.sql`
  through D1 migrations. Bind the generated public directory as `ASSETS`
  with `run_worker_first: true` **for all paths** (including packages).
  Regenerate the signed catalogue and its associated assets before expiry.
- Configure one Worker secret: `MARKETPLACE_SECRET` (at least 32 characters;
  use 32 cryptographically random bytes encoded as hex). Keep it stable across
  releases. Rotation resets active rate and deduplication keys. No GitHub
  token, OAuth app, cron, or other bindings required.
- The Worker accepts only the production HTTPS origin above. `node --test`
  from `marketplace/` uses Node 24's SQLite, synthetic credentials, a mocked
  GitHub API and local assets; it needs no remote access or real secrets.

## Counting, privacy and limits

- Only successfully verified attachment responses count as downloads; the
  service cannot confirm completion. Installation reports are opt-in, not
  attestation. The native client reports **only** the four catalogue fields
  after a successful installation. The server checks the version and digest.
- Per item/version/digest and network address, count one download per rolling
  24 hours and one installation per rolling 30 days. Shared addresses can
  undercount and changing addresses can overcount. Trending covers today
  and six prior UTC days: `(downloads + 2 × installs) × (7 − days ago)`,
  summed across those days. No individual activity history or raw IP is saved.
  D1 stores event-specific keyed hashes until expiry and aggregate daily totals.
  Expired records are ignored immediately and pruned on subsequent traffic.
- Per address per 10 minutes: 60 download requests, 40 installation reports,
  6 sign-in challenges, 12 verification attempts, 80 community mutations.
  Per account per 10 minutes: 10 review submissions, 10 deletions, 40 helpful
  changes and 6 reports. A report is unique per reviewer and review. Changing
  stars or text resets helpful votes. Hidden reviews are locked until restored.
- The secure, HTTP-only, SameSite=Strict cookie expires after 7 days; logout
  revokes it. Sign-in sends the gist ID to GitHub's public API and verifies
  ownership plus contents. The Worker saves the verified numeric ID and
  username, not the gist URL or content. The public API may rate-limit sign-in.
  Reports are moderator-only; reviews and authors are public. Moderator actions
  are recorded with actor, target, action and timestamp.
