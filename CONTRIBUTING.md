# Contributing to AniPresence

Use this repository for desktop, Bridge, SDK, Marketplace, documentation and bundled
detector work. [Report a bug](https://github.com/Stxrqzy/anipresence/issues/new)
with app and Bridge versions, Windows/browser versions, minimal steps, expected
behavior and the actual result. Remove account data and private URLs.
For security issues see [SECURITY.md](SECURITY.md).

## Community extensions and designs

- [Request a website](https://github.com/Stxrqzy/anipresence-extensions/issues/new?template=extension-request.yml)
  or [report a broken extension](https://github.com/Stxrqzy/anipresence-extensions/issues/new?template=broken-extension.yml).
- Use [Developer Studio or the SDK](https://stxrqzy.github.io/anipresence/1.0.0/)
  and the [official template](https://github.com/Stxrqzy/anipresence-extension-template).
  Submit declarative packages to the [registry](https://github.com/Stxrqzy/anipresence-extensions),
  following the [submission guide](docs/community/SETUP.md).
- Keep fixtures synthetic or explicitly sanitized. Declare exact domains,
  minimum capabilities and permission changes. Document live verification
  separately from tests. Do not submit credentials, private pages or media.
- For a [theme, Discord preset or dashboard layout](docs/v4/CREATIVE.md),
  export an `.apcontent` file and follow the registry's
  [creative contribution instructions](https://github.com/Stxrqzy/anipresence-extensions/blob/main/CONTRIBUTING.md).
  Keep publisher verification and signing with the registry maintainers.

## Desktop changes

Use Python 3.11+ and a virtual environment on Windows. Branch from `main`,
keep the change focused, add regression coverage and describe what you tested.
Include screenshots for UI changes and check compact and wide Cinema windows. Preserve user
settings, account boundaries, backups and offline operation.

```powershell
python -m pip install -r requirements.txt pytest
python -m pip install .
python scripts/sync_sites.py --check
python -m pytest tests --ignore=tests/test_ui_effects.py -q
python scripts/check_ui.py
```

The UI runner isolates native Qt windows in separate processes. For registry
changes run `python scripts/check_marketplace.py` with internet access. It uses
a temporary profile. For SDK docs build `python scripts/build_sdk_docs.py --output site`
into a new directory. Run `node --test` from `companion/` for Companion changes.

For browser integration, run `python scripts/check_browser_overlay.py --browser
"C:\Program Files\Google\Chrome\Application\chrome.exe" --output new-check-browser`.
Install `playwright` in your test environment and run
`python scripts/check_browser_builder.py` for the Chrome picker. Both checks
use disposable profiles and synthetic media. `python scripts/check_protocol.py`
uses the live signed registry and a temporary desktop account. It exercises
direct link arguments and single-instance activation without changing Windows
registration. See [Marketplace build, verification and deployment](marketplace/README.md)
for the separate Worker tests.

## Windows packaging

Install PyInstaller and Inno Setup 6. Set `ISCC` to the compiler path if needed.
Run `.\scripts\build.ps1`. The script reads the desktop version from
`src/__init__.py`, compiles setup and writes `installer/update.json` with the
main repository's release URL and SHA-256. Check the application with
`python scripts/check_package.py --directory dist/AniPresence --output new-check`.
For a release, also extract the installer into a clean directory and check
the extracted application with `--compare-bundle dist/AniPresence`.
Point `--previous-directory`, `--v400-directory` and `--v401-directory` at
the extracted 3.6.2, 4.0.0 and 4.0.1 application folders to test archival,
detector migration and the release-feed switch through a restart.
Use `--v413-directory` to verify the Cinema transition, custom site migration,
detector inventory and protected credentials through a 4.1.3 upgrade and restart.
Never include pairing files or profiles in release artifacts.
