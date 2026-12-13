# AniPresence 4.0.2 · Community Marketplace

The Extensions page now connects to the official signed stable catalogue.
Open **Extensions → Discover**, choose the **Community** filter and refresh.
The launch catalogue is empty. All 17 bundled adapters remain available under
**Official** without a connection.

- **Installed** manages individual adapters, permissions, diagnostics and
  Test Detection. **Updates** supports manual checks, opt-in automatic updates,
  playback deferral and eligible rollbacks.
- **Community** opens the [SDK guide](https://stxrqzy.github.io/anipresence/1.0.0/),
  [developer template](https://github.com/Stxrqzy/anipresence-extension-template),
  [submission instructions](https://github.com/Stxrqzy/anipresence-extensions/blob/main/CONTRIBUTING.md)
  and forms for broken extensions and website requests.
- Developer Studio and `anipresence-ext prepare` export a local review folder.
  `anipresence-ext resources` lists the official links.
- The desktop checks the registry signature, expiry, sequence and package URL.
  Package approvals remain digest-specific. The stable catalogue is valid for
  30 days and requires manual maintainer renewal.

## Installing or upgrading

Download **AniPresence-Setup-4.0.2.exe** from this release, exit the old app
from the system tray, then run setup. The installer includes **Bridge 2.0.1**.
Reload Bridge and refresh existing tabs. Standalone Chromium and Firefox
archives are unsigned development builds without pairing settings.

Desktop updates now use **Stxrqzy/anipresence**. If your old version checks
the former release repository, install this version manually once. It changes
the previous default feed and preserves custom feeds and disabled checks.

Coming from 3.x? Back up `%APPDATA%\AniPresence` and read the
[migration guide](https://github.com/Stxrqzy/anipresence/blob/v4.0.2/docs/v4/MIGRATION.md).
Reading data is archived locally. From 4.0.0, five retired defaults are removed
only when their historical descriptors match. See the
[detector audit](https://github.com/Stxrqzy/anipresence/blob/v4.0.2/docs/SUPPORTED_SITES.md)
for service limitations. Fixture coverage does not certify live playback.
