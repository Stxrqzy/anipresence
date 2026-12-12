# Historical 3.6 declarative integration format

For 4.0 Extensions, use the [AniPresence Plugin SDK](sdk/1.0.0/README.md)
and [community setup guide](community/SETUP.md). The historical reading
capability described below is no longer accepted.

## Trust and distribution

The v3.6 catalogue is `assets/integrations/registry.json`. It ships with the
desktop application and works without a registry server. New releases update
the catalogue, reviewed hashes and revocations. There is no arbitrary remote
repository URL or automatic trust in a package's own author/review declarations.
Do not describe this as a public hosted plugin store.

Each registry entry pins SHA-256 of canonical JSON (sorted keys, compact
separators, UTF-8, unescaped Unicode, no NaN). The app validates that pin on
catalogue loading and rechecks installed content before activating it.
An installed version absent from the new catalogue, revoked, incompatible,
or modified on disk is blocked. Rollback is subject to the same checks.
The packaged catalogue/application are the trust root; this is not protection
against a local attacker who can replace the application itself.

Package JSON is interpreted as data. It cannot supply Python, JavaScript,
regular expressions, CSS selectors, imports, filesystem paths, commands or
network requests. Package code is never imported or evaluated. Installation
does not use ZIP extraction, avoiding archive traversal and decompression paths.

## Examples and validation

Complete examples:

- `assets/integrations/retrocrush-1.0.0.json`
- `assets/integrations/retrocrush-1.1.0.json` — adds the exact non-www host
- `assets/integrations/webtoon-1.0.0.json`

Run:

```powershell
python scripts/validate_integration.py assets/integrations/webtoon-1.0.0.json
python -m pytest tests/test_integrations.py -q
```

The validator prints the canonical hash. Validation alone does not grant
installation trust. A maintainer must review the rule and fixtures and add its
exact hash to the application catalogue. Preserve a known-good previous version
in the catalogue when offering rollback. Set `revoked: true` and a `reason` to
block an unsafe version; do not remove the reason from release notes.

## Schema 1

Only these fields are accepted:

`schema`, `id`, `name`, `version`, `description`, `author`, `license`, `homepage`,
`min_app`, `max_app`, `min_extension`, `kind`, `hosts`, `rules`.

- ID: lowercase letters, digits and hyphens, 3–64 characters.
- Versions: three numeric components. The app compatibility interval is inclusive.
- Hosts: 1–8 **exact public DNS hostnames**, including each intended `www` form.
  Wildcards, IPs, credentials, non-HTTPS runtime URLs and nonstandard ports fail.
- Package limit: 16 KB. Strings, hosts, query fields and runtime URLs are bounded.
- `anime-title`: `path_prefix`, literal `title_separator`, boolean
  `require_episode`. It uses the application's bounded title/episode parser;
  normal active-player and AniList-confidence safeguards still apply.
- `reading-query`: `identity_query`, `chapter_query`, `path_suffix`. The current
  and explicitly saved URL must have the same allowed host and one identical
  title identity. Duplicate query fields or ambiguous saved associations fail.
  Chapter labels retain their decimal spelling. No chapter completion is inferred.

WEBTOON's episode numbering is not universally equivalent to a print manga's
chapter numbering. Users must confirm that mapping when saving an association.
RetroCrush rules only recognize `/watch/` titles that contain explicit episode
labels; movie detection is not claimed.

## Storage and operation

Each account has one `PrivateStore` document per installed integration.
The active package, rollback package, enabled flag and settings are replaced in
one SQLite transaction using an expected revision. Failed writes keep the
existing version. Reset clears settings and disables the integration; uninstall
removes its account-local document. Reinstall restores the same reviewed version.

The background detector reloads immutable active packages at most every two
seconds. Account switching clears its active snapshot immediately. Health
includes validation/compatibility state and a memory-only last rule-match time,
without title/URL logging. Incognito history exclusion suppresses these match
timestamps. Runtime matching emits no additional web requests.

Security review and synthetic parser verification are distinct from external
site certification. These two packages have **not** been verified against live
authenticated sites, and site title/URL changes may prevent recognition.
