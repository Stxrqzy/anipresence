# AniPresence

AniPresence is a Windows app that detects anime playback, displays it on Discord,
tracks progress on AniList or MyAnimeList and helps you find what to watch next. Bring your
own browser or local player. AniPresence does not host or stream episodes.

[![Windows releases](https://img.shields.io/github/v/release/Stxrqzy/anipresence?label=Windows)](https://github.com/Stxrqzy/anipresence/releases/latest)
[![Community registry](https://img.shields.io/badge/registry-signed%20stable-237c59)](https://github.com/Stxrqzy/anipresence-extensions)
[![Developer template](https://img.shields.io/badge/extension-GitHub%20template-384452)](https://github.com/Stxrqzy/anipresence-extension-template)
[![SDK reference](https://img.shields.io/badge/SDK%20docs-1.0.0-2467aa)](https://stxrqzy.github.io/anipresence/1.0.0/)

**[Download the Windows installer](https://github.com/Stxrqzy/anipresence/releases/latest)** ·
[User guide](docs/v4/GUIDE.md) · [Supported sites](docs/SUPPORTED_SITES.md) ·
[What's new in 4.4.4](docs/RELEASE_4.4.4.md) · [Privacy](docs/v4/PRIVACY.md)

**[Browse the Marketplace](https://anipresence-marketplace.tnahexy.workers.dev/)** ·
[AI Assistant](docs/v4/ASSISTANT.md) · [Themes, presence and layouts](docs/v4/CREATIVE.md)

## Get started

1. Download the Windows installer from this repository's **Releases**.
   Exit the old app from the system tray and run the installer. It includes
   Python and AniPresence Bridge. Profiles live in `%APPDATA%\AniPresence`.
2. **Browser:** click the browser indicator and choose **Bridge folder**. In Chrome or
   Edge, open the extensions page, turn on **Developer mode**, choose **Load
   unpacked** and select that folder. Start AniPresence, test the connection
   in Bridge Options and reload existing video tabs. See the [Bridge guide](docs/v4/GUIDE.md#browser-playback)
   for pairing and temporary Firefox installation.
3. **Local files:** optionally enable [mpv or VLC](docs/v4/GUIDE.md#local-playback)
   under **Settings → Experience**. Configure mpv's local IPC pipe or VLC's
   password-protected loopback interface. Neither is required for browser playback.
4. Start an episode and check **Overview**. Correct an incorrect match before
   connecting tracking. Enable Discord, AniList and MyAnimeList independently.

**Upgrading?** Desktop releases now live in this public repository. If your
old updater can't find the current release, install it manually once. The previous default
feed migrates automatically; custom feeds and your automatic-check choice are
preserved. Back up your profile before upgrading from 3.x. The [migration guide](docs/v4/MIGRATION.md)
explains the reading archive, recovery and the retirement of five closed services.

## Discord Rich Presence

Run the Discord desktop client. Create an application in the
[Discord Developer Portal](https://discord.com/developers/applications), copy its
**Application ID** into **Settings → Detection & Discord** and enable presence.
Check Discord's activity privacy settings if others cannot see it.

Click the Discord indicator to check delivery and **Repair connection**.
AniPresence reconnects when Discord restarts. If you use both Discord and
Vencord, each reports its own connection and last successful delivery.

Customize title and episode text, artwork, timers, buttons, next-airing dates
and paused playback with the presence designer and preview. Use Incognito
to pause sharing. The [Vencord userplugin](vencord-plugin/anipresence/README.md)
is an optional alternative for users who already run Vencord.

## Navigation and Browse

Open **⋮ → Settings** in the header or press **Ctrl+6**. The same menu lets
you customize the dashboard and switch between the sidebar and top bar.
In **Browse**, open **Advanced** for recommendations, seasonal picks, the
airing schedule, minimum score and story search.

Type in the top bar or press **Ctrl+K** to search. Hover over a poster or
press **P** to preview it. Open an anime to browse episodes in groups of 50,
jump to a number or play an available trailer.

On **Overview**, scroll through the featured titles and recommendations.
The banner shows anime logos when available. Set up TMDB under **Settings →
Artwork & metadata** or use **••• → Choose title logo…** on the banner.
Choose **Edit widgets** to drag sections into place, then **Save** to keep
the layout for this account. In Settings, press **Ctrl+F** to find keyboard
shortcuts, theme controls and the dynamic anime background.

## AniList and watch history

- Enter a username for a public library or use **Settings → AniList account &
  sync → Connect AniList** for private access and two-way sync. For browser
  authorization, sign in and register an [AniList client](https://docs.anilist.co/guide/auth/)
  with callback `http://127.0.0.1:8794/callback`. Enter the client ID and, for
  authorization-code login, its client secret in Settings.
- Switch accounts, edit lists, manage collections and queues, and review pending
  syncs. Automatic advancement requires a matched numbered episode, **90%
  measured coverage and 90% playback position**. Seeking to the credits doesn't
  fill gaps. Specials, fractional labels and local rewatch cycles stay distinct.
- Explore watch time, activity history, statistics and Rewind. Export or restore
  portable account backups.

## MyAnimeList

Open **Settings → MyAnimeList account & sync** to register a desktop client.
Its client ID lets you choose MAL posters under **Artwork & metadata**.
Connect your account to edit status and episode counts in **Library → More →
MyAnimeList** or enable automatic progress updates. Each profile has its own
connection. [Setup and sync rules](docs/v4/GUIDE.md#myanimelist).

## Discovery and playback tools

**Discovery → For you** uses [Taste DNA 2.0](docs/v4/GEMINI.md) to rank
AniList candidates. Local ranking is the default. You can opt in to Gemini
per profile, tune the weights, hide tags or tell a recommendation why it
missed. Click the tray icon for playback, account switching and quick
controls. Right-click for the native menu.

Use **Bridge 2.2.3** and refresh watching tabs. The [Netflix guide](docs/v4/NETFLIX.md)
explains how to check the detected episode and resolve uncertain matches.

Browse anime, search and filter titles, explore recommendations, characters,
staff, themes and related series. Anime Universe includes Taste DNA,
airing Radar, soundtrack collections and optional achievements. Use reminders and
**Notifications** (**Ctrl+J**) to follow upcoming episodes, check premiere
countdowns and review weekly watch time. Optional TMDB metadata adds artwork.
Press **Ctrl+M** to open the floating mini-player for a compatible Bridge tab.

Bridge offers a toolbar popup, side panel/sidebar, an optional overlay, playback
controls, desktop details and AniSkip intervals where available. A matching browser
player is required for commands. [Cloud Companion 2.0](companion/README.md)
lets you pair multiple desktop accounts in one browser, switch between
libraries and load shared playback positions. Customize the unified desktop with
dashboard layouts, themes and accent colors, keyboard shortcuts, touch or TV controls.

Ask **AI Assistant** to compare titles or plan a session from your backlog.
Local answers use AniList and Taste DNA. Library only works offline; Gemini is
optional. [See what each mode shares and how to clear history](docs/v4/ASSISTANT.md).

## Supported integrations

**16 extensions ship with the desktop**: Crunchyroll, HIDIVE, Netflix, Hulu,
Prime Video, Disney+, Bilibili, RetroCrush, AnimePahe, Miruro, ani.pm,
KickAssAnime, WCOFun, WatchCartoonOnline and two unverified legacy detectors
(GoGoAnime and AnimeTwist). Compatible custom sites migrate to local extensions.

Detection depends on accessible metadata and the player. Enabled means the
adapter may run, not that live playback has been verified. See the
[domain matrix, evidence and limitations](docs/SUPPORTED_SITES.md).

## Community Marketplace

1. Browse [extensions](https://anipresence-marketplace.tnahexy.workers.dev/#/extensions),
   including AnimeX and ReAnime, or explore themes, presence presets and layouts.
   Built-in detectors have **Manage in app** instead of a package download.
2. Select **Install in AniPresence**. Verify the publisher, account and permissions
   in the desktop prompt. Alternatively, download the file and use **Extensions →
   Install Local**. Both paths verify the content independently of the website.
3. In **Installed**, enable, disable, configure, diagnose or uninstall an
   extension. **Test Detection** evaluates a current Bridge snapshot without
   posting to Discord or AniList. Review overlapping matches and adjust priority
   or host preference where needed.
4. **Updates** offers manual checks, optional automatic checks every six hours,
   playback deferral and rollback to an eligible previous version. Only **stable**
   is provisioned. Native detector code updates with the desktop app.

Use **[Health](docs/v4/HEALTH.md) → Run Health Check** to test supported
public episodes in temporary tabs. The app closes the tabs and explains
skipped checks. You can also restart a detector or save a sanitized report.
[Publishing and deployment](marketplace/README.md).

[Request website support](https://github.com/Stxrqzy/anipresence-extensions/issues/new?template=extension-request.yml) ·
[Report a community extension](https://github.com/Stxrqzy/anipresence-extensions/issues/new?template=broken-extension.yml) ·
[Report a bundled adapter or app issue](https://github.com/Stxrqzy/anipresence/issues/new)

## Build an extension

Start with **Extensions → Developer → [Open Developer Studio](docs/sdk/1.0.0/BUILDER.md)** or the
[official developer template](https://github.com/Stxrqzy/anipresence-extension-template).
Developer Studio maps fields visually, edits JSON, inspects collection plans, captures authorized
snapshots, picks elements, runs fixtures and packages `.apext` files. Imports
start disabled. Review permissions, enable development mode for the account,
then explicitly enable the project. Hot reload is optional.

For the CLI, use Python 3.11+ and Git:

```powershell
python -m pip install git+https://github.com/Stxrqzy/anipresence.git@v4.2.0
anipresence-ext init my-site --id my-site --template html5 --domain anime.example.com
anipresence-ext validate my-site
anipresence-ext test my-site
anipresence-ext prepare my-site --output review-folder
```

Replace the example domain, author, icon and rules. Add sanitized success and
no-match fixtures. Review `SUBMISSION.md`, then submit source via a pull request
to the [community registry](https://github.com/Stxrqzy/anipresence-extensions).
Preparation is local; it never uploads your project.

[SDK documentation](https://stxrqzy.github.io/anipresence/1.0.0/) ·
[Offline reference](docs/sdk/1.0.0/README.md) · [Submission and renewal](docs/community/SETUP.md) ·
[Contributing](CONTRIBUTING.md)

## Security and privacy

Bridge pairs with the desktop over loopback. Playback reports may include page
URLs, titles and progress. Use Incognito for private sessions and review app
settings before sharing presence or syncing. Network features contact their
respective providers. Windows protects stored credentials with user-scoped DPAPI;
keep profile files, pairing settings and private fixtures out of reports.

Community packages contain bounded declarative rules, not arbitrary executable
plugins. The client verifies Ed25519 signatures, sequence, expiry, exact download
location, package digest, permissions and revocations. The stable catalogue
requires manually approved renewal every 30 days. Bundled detectors and trusted
installed versions remain usable offline. See [SECURITY.md](SECURITY.md).

## Run from source

```powershell
git clone https://github.com/Stxrqzy/anipresence.git
cd anipresence
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

Load `browser-extension/` for a source checkout. See [developer checks and the
Windows build](CONTRIBUTING.md) and the [changelog](CHANGELOG.md).
