import json
import zipfile

import pytest

from scripts.build_browser import build, FILES


@pytest.mark.parametrize("browser", ["chromium", "firefox"])
def test_browser_package_has_shared_controls_without_credentials(tmp_path, browser):
    target = tmp_path / (browser+".zip")
    manifest = build(target, browser)
    with zipfile.ZipFile(target) as archive:
        assert set(archive.namelist()) == {"manifest.json", *FILES}
        assert "settings.json" not in archive.namelist()
        assert json.loads(archive.read("manifest.json")) == manifest
        assert manifest["action"]["default_popup"] == "panel.html"
        if browser == "firefox":
            assert manifest["background"] == {"scripts": ["background.js"]}
            assert "sidePanel" not in manifest["permissions"]
            assert manifest["sidebar_action"]["default_panel"] == "panel.html"
        else:
            assert manifest["background"]["service_worker"] == "background.js"
    with pytest.raises(FileExistsError):
        build(target, browser)
