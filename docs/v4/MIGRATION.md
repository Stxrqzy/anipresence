# Profile migrations

## Desktop 4.2.1

Reload Bridge 2.2.1 and refresh open tabs. Journal, scene bookmarks, the
episode timeline, franchise navigation and spoiler controls are retired.
Existing saved records remain in the profile. Keep a private copy of
`%APPDATA%\AniPresence` with the app closed before upgrading if you need
to view them later with 4.2.0. Previously configured public sharing limits
still protect outgoing presence. Open **Settings → Cloud Companion → Playback
handoff** to share or resume an episode position.

## The Ecosystem Update in 4.2.0

Exit from the tray, back up `%APPDATA%\AniPresence` privately and run Setup.
Reload Bridge 2.2.0 and refresh open tabs. Previous Classic and Modern layout
choices now open the Cinema workspace. The compatibility value `ui_layout`
is normalized on load. The dashboard layout controls section order and
visibility; it does not switch the application shell.

The old Custom Detection Sites list is copied first to
`legacy/custom-sites-v1.json` (or a hash-suffixed file when needed). Check
Notifications for the import and skip counts. Eligible entries become
per-account local extensions matching an exact HTTPS host and episode page
title. Check **Extensions → Installed** for disabled entries. Recover skipped
hosts, subdomains or more complex rules from the archive in Developer Studio.
The archive is private. Keep it out of submission folders.

## Connected Experience in 4.1.0

Exit from the tray, back up `%APPDATA%\AniPresence` privately, then install
4.1.0. The signed catalogue, SDK and existing account databases remain in
use. On each profile, only an exact recognized historical Netflix descriptor
is upgraded to 1.1.0. Disabled settings and uninstall decisions are retained.
Reload the installed extension **and refresh existing tabs**. Check Bridge
worker and reader versions are both 2.1.0.

New Gemini credentials start empty and generation is opt-in. Re-enter keys
after moving a portable backup to another machine. A full profile copy
contains private data; use a separate pre-upgrade copy to roll back.
For 4.1.2, deploy the [Companion Worker and website](../../companion/README.md)
together. Existing 4.1.x hosts need no database migration. The browser recognizes
a valid legacy pairing and retains it when adding another profile. Users who
only signed in through web OAuth must pair their desktop accounts instead.

## Releases and community trust in 4.0.2

Install the [main repository release](https://github.com/Stxrqzy/anipresence/releases/latest)
manually if the old feed has no update. On load the old default switches to
`https://api.github.com/repos/Stxrqzy/anipresence/releases/latest`. Custom URLs
and the automatic-check setting are preserved. The stable public registry root
ships with the desktop, independent of backups. Refreshing the community
catalogue does not install packages or replace local projects.

## Extensions in 4.0.1

The database remains schema 5. On an account's first use, the integration
manager compares the complete canonical SHA-256 of each 4.0.0 native descriptor
against `native_v400.py`. It swaps the 16 retained descriptors in place and
removes only the five [retired defaults](../SUPPORTED_SITES.md) in the same
transaction. Missing packages remain uninstalled. Account settings, enabled
flags, install dates, development projects, custom domains and watch history are
preserved. Modified records do not become trusted. Schema-2 backups can carry
historical descriptors for migration, never to authorize old implementations.
Use a pre-upgrade profile copy if returning to 4.0.0.

Navigation version 3 uses page 7 for Extensions. Version 2's retired Reading
selection still resets to Overview. This does not alter the reading archive.

## Reading archive migration v1

Implementation: `src/core/migrations/reading_v1.py`.

**4.0.0 uses schema 5.** Version 3.6.2 uses schema 4. Before upgrading,
exit the tray process and copy the complete `%APPDATA%\AniPresence` directory.
Keep the upgraded database and its `legacy` folder together. Validation uses
disposable profiles; see [verification evidence](STATUS.md).

## Transaction

The migration opens an existing private SQLite database, requires rollback
journal (`DELETE`) mode, attaches a separate default
`legacy/reading-v1.sqlite3`, and uses `BEGIN IMMEDIATE` with both databases set
to `synchronous=FULL`. SQLite's multi-database rollback-journal transaction
commits archive rows, active rewrites/deletions, a receipt and schema version 5
together. WAL is refused rather than falsely promising multi-file atomicity.

All accounts are migrated in the same transaction. Keyset batches bound document
processing and avoid deleting through an active SELECT cursor. Every changed
row is archived in full, including the original raw JSON, revision, owner and
timestamp. Reading sessions retain exact decimal/special positions and privacy
flags. Archive metadata and rows are bound by a SHA-256 receipt in the active DB.

Reading identities and typed references are used for classification. A mention
of manga in an anime title or private note does not classify that record as
reading. Mixed collections, routes, legacy guides/evidence and undo batches
retain anime entries. Media-type smart-collection predicates become equivalent
constant groups; NOT/OR behavior is preserved.

Pending reading and reading bulk-library operations move to the archive; anime
outbox rows and the entire `anime_sync` table remain intact. No API client is
used. The active `reading_sessions` table is removed.

Missing/malformed source data, an occupied archive destination, unsupported
schema or an I/O exception aborts without committing active-data changes. A
transaction rollback leaves an empty archive retryable. A repeated successful
call verifies the receipt/archive and returns `already_applied`.

## Recovery

`recover_legacy(source, archive, new_destination)` copies the current database
into a **new** file and restores original archived rows there. It verifies the
archive first and reconstructs only known session columns; archived SQL is never
executed. It does not modify the active database or overwrite an existing file.
Post-migration edits to affected rows are replaced by pre-migration originals
only in this recovery copy. Unaffected current anime rows remain in the copy.

This copy includes historical pending reading jobs. It is for recovery/export;
opening it in an older application with synchronization enabled would resume
that older application's queue behavior.

For example, with the desktop closed, run this from the 4.0 source checkout
against a **copy** of the profile. Use a new output directory. The preference
archive only exists if fields were changed.

```powershell
python -c "from src.core.migrations.reading_v1 import recover_legacy; recover_legacy('copy/private.sqlite3', 'copy/legacy/reading-v1.sqlite3', 'recovered/private.sqlite3')"
python -c "from src.core.migrations.preferences_v1 import recover_preferences; recover_preferences('copy/config.json', 'copy/legacy/preferences-v1.json', 'recovered/config.json')"
```

For a full downgrade, restore the complete pre-upgrade profile with the older
application closed. Keep your newer profile separately. Do not combine a
schema-5 database with a 3.x installation.

## Startup ordering

- Controller tracking/presence, the Reading
  page, Home/palette surfaces, analytics/recaps and browser telemetry have been
  removed; shared storage ownership uses `Controller.private_path`.
  Organization/decision/search, bulk-library synchronization, catalogue/franchise,
  identities and bookmark editors are now anime-only. Dedicated reading services,
  reader adapters and position models have been removed from the active runtime.
  New private stores no longer create reading tables or expose reading write/ack
  APIs; configuration no longer declares reading flags/default dashboard sections.
- `migrations/startup.prepare_profile` verifies/migrates the database first, then
  archives configuration, before `main.py` constructs `ConfigManager` or workers.
  Each phase can resume after interruption. `ConfigManager` also prepares its file
  before loading/decrypting credentials; `Controller` verifies the database before
  service construction. Direct `PrivateStore` use upgrades old schemas first.
- Missing, malformed or tampered archival data stops startup and displays the
  failure. Corrupt configuration is retained rather than overwritten with defaults.
  Clean profiles need no empty legacy archive.

Deterministic tests cover multiple accounts, exact labels, mixed records,
predicate semantics, pending deletes, rollback checkpoints, tampering, keyset
batches, source-version/session-column variants and new-destination recovery.
Additional tests start the real source entry point with isolated Classic, Modern
and Cinema preferences, check that all three open Cinema, assert archival before
worker start, capture the window and shut down cleanly. External HTTP is
disabled in these smoke tests. For installer checks see [verification](STATUS.md).

## Configuration preferences

`preferences_v1.archive_preferences(config_path)` archives only changed reading
flags, selected-page/sidebar references and dashboard sections/layouts. It writes
`legacy/preferences-v1.json` completely before replacing the configuration.
The archive binds before/after hashes and original changed fields; credential
envelopes and plaintext credential fields are neither decrypted nor archived.
Anime accounts, themes, fonts, artwork, input settings and unknown unrelated
configuration fields survive.

Configuration replacement uses a flushed temporary file and atomic rename.
An interruption after archival can resume from the original configuration; an
interruption after replacement is recognized as already applied. An accidental
concurrent configuration write is refused before replacement. This is a
restartable file protocol, **not** a claim that JSON and SQLite commit in one
transaction. Startup must require both migration receipts before starting workers.
Files with no legacy preference changes do not need a receipt. Explicitly named
configuration files use distinct receipt names so files sharing a directory do
not collide.
`recover_preferences` restores archived fields into a new file, retaining the
supplied current credential envelope and unrelated anime preferences.

## Legacy backups

`backup_v2.split_legacy_backup(schema_1_manifest)` validates the old backup and
returns an anime-only schema-2 manifest plus a separately checksummed legacy
archive object. Changed/removed documents retain original revisions, owners,
timestamps and positions; sessions and reading UI preferences leave the active
manifest. Anime histories, accounts, collections, bookmarks and journals remain.

`recover_legacy_backup(active, legacy)` reconstructs the exact source manifest,
including document order, and verifies its source digest. Both APIs operate on
copies in memory, with no profile writes or remote mutations.

Schema-1 validation lives in `migrations/backup_v1.py`, with frozen legacy
model/document validators. Mixed bookmark, collection, guide/evidence and dashboard
validation does not require live reading models or services. The active schema-2
validator lives separately in `core/backup_schema.py`.

### Active application import/export

`core.backup.read_backup` returns a `BackupContents` value containing the anime
manifest and optional separate recovery object. Native schema-2 archives may
contain only `backup.json`; a manifest with a recovery reference must include its
matching recovery member. Schema-1 files are converted in memory during inspection.

Before inserting any active record or writing preferences/history,
`restore_backup` saves and verifies the complete converted bundle under
`legacy/imports/<archive-sha256>.anipresence`. It inserts only anime documents and
histories. Existing records and sync jobs win, credentials are not restored, and
legacy reading sessions never enter the active tables. The UI reports the recovery
path. If subsequent restore writes fail, new anime records/history files roll back;
the verified recovery copy remains available. Repeated imports reuse the same
verified archive without overwriting a different file.

Recovery verifies both the original manifest digest/order and its canonical
conversion. Altering an active half of an archived mixed record cannot evade
validation merely because recovery would replace it with the archived original.
Anime bookmarks with old page/volume fields archive their originals before those
fields are removed; anime timestamp, episode/special label, note and tags survive.

Profile exports snapshot current schema-5 anime data. They also carry verified
converted recovery bundles under exact
`legacy/recovery-<zip-sha256>.anipresence` member names, referenced by the manifest's
`recovery_archives` list. These include previously imported archives and
backup-eligible original documents/sessions/preferences from local migration.
Pending jobs, trust receipts and credentials are excluded from portable recovery
bundles. The complete local SQLite migration archive still retains historical
pending jobs for explicit offline recovery.

Import saves these bundles under `legacy/imports/` without applying their contents.
Subsequent exports retain them independently of newer anime edits. Each recovery
member must be a single converted schema-1 backup, never another profile bundle;
all nested expanded bytes share the overall 200 MB budget. Member names, digest
references and ordering must match exactly. The standalone recovery command can
be run on any of the saved converted bundles to produce its schema-1 manifest.

### Offline file conversion and recovery

```powershell
python -m src.core.migrations.backup_file convert old.anipresence anime-only.anipresence
python -m src.core.migrations.backup_file recover anime-only.anipresence recovered-v3.anipresence
```

Both commands require a new output path and leave the source untouched. The
converted ZIP contains exactly `backup.json` (active schema 2) and
`legacy/reading-v1.json` (recovery data). A fully written, flushed, verified staging
file is exposed with a same-volume no-overwrite hard link. Interruption never
exposes a partial output; a concurrent destination file wins.

Reads are bounded to 100 MB per member/200 MB total expanded data because a mixed
document can occur cleaned in the active manifest and unchanged in the archive.
Duplicate members/JSON keys, unexpected paths, encryption and symbolic links are
refused. Recovery verifies the exact original manifest digest and order. Neither
command opens a live profile, creates sync jobs or contacts AniList.

The extension runtime now rejects the legacy `reading-query` capability, and the
shipped registry contains anime extensions only. The old descriptor survives as
a migration test fixture; existing installed records remain available to the
profile archiver rather than being silently deleted by the extension manager.
