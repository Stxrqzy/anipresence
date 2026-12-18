# Operating the AniPresence Marketplace

Production: <https://anipresence-marketplace.tnahexy.workers.dev/>. This Worker
uses its own `anipresence-marketplace` D1 database. Run Wrangler **from this
directory**. Never point `DB` at Companion. [API and data handling](API.md).

## Build and test

Use Python 3.12+ with `pip install -r ../requirements.txt` and Node 24.
Clone `Stxrqzy/anipresence-extensions` as `../registry` or pass its actual
checkout path. Fetch its `registry-published` history for package dates.

```powershell
npm ci
python catalogue.py --registry ../registry
npm test
npm run build
```

The generator reads the actual desktop registry, artwork, palettes, layout
presets and Discord renderer. It verifies the stable Pages envelope and each
immutable package before rendering. A registry checkout supplies dates only.
The home page and API use the same generated `public/catalogue.json`. Never
hand-edit generated assets or provision keys from the website.

After the first owner-approved **creative-stable** publication, add
`--creative` to every build. Keep the two sequences independent. The workflow
enables that flag when the published branch contains the feed. Missing,
invalid, expired or conflicting signed inputs fail the build. Ensure the
deployment sees the expected sequence after every publication. If a package
is revoked, publish the signed revocation and rebuild immediately: the
website serves the previous snapshot until redeployed or expired. Desktop
installs verify against Pages separately.

## Deployment

1. Confirm the Worker name, D1 ID, same-origin hostname and `run_worker_first`
   in `wrangler.jsonc`. Run `npm run db:remote` only for pending migrations.
2. First deployment only: provision `MARKETPLACE_SECRET` as a random 32-byte
   hex string with Wrangler's `--secrets-file` outside the repository. Preserve
   the binding on subsequent deployments. No signing keys or GitHub tokens
   belong on the Worker.
3. Run `npm run deploy` then `python verify.py`. This compares public bytes,
   verifies package hashes using HEAD, tests API guards and checks stats
   coverage without submitting reviews, downloads or installs. Avoid repeated
   probes within the ten-minute download limit.
4. The **Marketplace** Actions workflow checks daily and on demand. To enable
   automated redeploys on signed feed changes, set repository variable
   `MARKETPLACE_AUTODEPLOY=true` and configure `CLOUDFLARE_API_TOKEN` (limited
   Workers deployment access) and `CLOUDFLARE_ACCOUNT_ID` for the
   `marketplace` GitHub environment. Set any required environment reviewers.
   For app or website changes, manually dispatch with `deploy` checked.
   Without these credentials, deploy locally with Wrangler. Signing stays in
   the [registry's approval workflow](../docs/community/SETUP.md).
5. Check the live stats page for expiry and the registry's daily renewal
   workflow. For rollback, prefer rebuilding a reviewed revision against the
   latest signed feeds. Never roll back the trust sequence or D1 user data.

## Community operations

Sign in with a GitHub gist proof. Delete the gist after verification. The
numeric GitHub owner ID controls moderation; verified publisher badges are
curated independently of review authors. Review reports, hide or restore
reviews, or suspend and reinstate authors through the moderator interface.
Check service quotas in Cloudflare, especially D1 writes, and GitHub's
unauthenticated gist lookup limits when troubleshooting verification.
See [creative packages](../docs/v4/CREATIVE.md) and the
[extension builder](../docs/sdk/1.0.0/BUILDER.md) for the contribution flow.
