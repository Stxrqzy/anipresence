"""Package credential-free Chromium or Firefox extensions from the shared source."""
import argparse
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = ("background.js", "content.js", "sdk.js", "netflix.js", "picker.js", "site-registry.js",
         "sites.json", "options.html", "options.js", "panel.html", "panel.css", "panel.js")


def build(target, browser):
    source = ROOT / "browser-extension"
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    if browser == "firefox":
        manifest["permissions"].remove("sidePanel")
        manifest.pop("side_panel")
        manifest["background"] = {"scripts": ["background.js"]}
        manifest["sidebar_action"] = {"default_title": "AniPresence", "default_panel": "panel.html"}
        manifest["browser_specific_settings"] = {"gecko": {
            "id": "bridge@anipresence.local", "strict_min_version": "128.0",
        }}
    elif browser != "chromium":
        raise ValueError("Unsupported browser")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream, zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in [("manifest.json", json.dumps(manifest, indent=2).encode()),
                           *((name, (source / name).read_bytes()) for name in FILES)]:
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", choices=("chromium", "firefox"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    manifest = build(args.output, args.browser)
    print(json.dumps({"path": str(args.output), "version": manifest["version"], "browser": args.browser,
                      "signed": False}))
