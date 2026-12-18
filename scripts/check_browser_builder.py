"""Optional Chrome/Playwright smoke test with a synthetic HTTPS page and isolated profile.

Install Playwright for Python and Google Chrome, then run this script. Only the
test browser loads the unpacked Bridge; no existing browser or desktop data is used.
"""
import base64
import io
import json
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import wave

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from anipresence_sdk.packages import read_folder
from anipresence_sdk.templates import create
from anipresence_sdk.testing import run
from src import __version__
from src.browser.extension import ExtensionBridge
from src.browser.sites import BRIDGE_VERSION
from src.core.extension_developer import ExtensionDeveloper
from src.core.integrations import IntegrationManager, IntegrationRuntime


def fixture():
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(1)
        audio.setframerate(8000)
        audio.writeframes(b"\x80" * 8000 * 60)
    sound = base64.b64encode(stream.getvalue()).decode("ascii")
    return f"""<!doctype html><title>Example Anime Episode 12.50</title>
        <h1>Example Anime</h1>
        <div data-episode-number="12.50" aria-label="Episode 12.50">Current episode</div>
        <form><input value="private-input"></form>
        <video class="main" muted autoplay src="data:audio/wav;base64,{sound}"></video>"""


def exercise(folder, bridge, browser):
    project, database = folder / "project", folder / "private.sqlite3"
    create(project, "html5", "developer-example")
    manager = IntegrationManager(database, "Alice", app_version=__version__)
    identity = manager.import_development(project)["id"]
    manager.developer_mode(True)
    manager.action(identity, "enable")
    runtime = IntegrationRuntime(database, __version__, BRIDGE_VERSION)
    runtime.refresh("Alice")
    plan = runtime.sdk[identity].plan_id
    controller = SimpleNamespace(
        _history_lock=threading.RLock(), _account_generation=1, stop_event=threading.Event(),
        privacy=SimpleNamespace(active=lambda: False), cfg=SimpleNamespace(data=SimpleNamespace(detection_enabled=True)),
        integrations=runtime, active_anilist_account="Alice", _current=None, extension=bridge)
    service = ExtensionDeveloper(controller)
    bridge.extension_plans_provider = runtime.collection_plans
    bridge.developer_actions_provider = service.actions
    bridge.developer_result_provider = service.accept
    extension = folder / "extension"
    shutil.copytree(ROOT / "browser-extension", extension, ignore=shutil.ignore_patterns("settings.json"))
    (extension / "settings.json").write_text(json.dumps({"bridgePort": bridge.bound_port, "bridgeToken": bridge.token}))
    session = browser.browser.new_browser_cdp_session()
    session.send("Extensions.loadUnpacked", {"path": str(extension)})
    page = browser.new_page()
    page.route("https://anime.example.com/**", lambda route: route.fulfill(content_type="text/html", body=fixture()))
    page.goto("https://anime.example.com/watch/one?private-query#private-fragment")
    page.wait_for_function("document.querySelector('video').currentTime > 0")

    def wait(check, message):
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            if result := check():
                return result
            page.wait_for_timeout(100)
        raise AssertionError(message)

    target, = wait(lambda: service.targets(identity, plan, 1), "No authorized tab")
    args = identity, plan, target["tab"], 1
    assert target["url"] == "https://anime.example.com/watch/one"
    picker = """() => Array.from(document.documentElement.children).some(
        e => e.style.pointerEvents === 'none' && e.style.zIndex === '2147483647' && !e.hidden)"""
    for field, attribute, selector, value in [
        ("title", "text", "h1", "Example Anime"),
        ("episode", "aria-label", "[data-episode-number]", "Episode 12.50"),
        ("players", "text", "video", ""),
    ]:
        request = service.start_picker(*args, binding=target["binding"], field=field, attribute=attribute)
        page.wait_for_function(picker)
        if field == "title":
            page.locator("input").click()
            page.locator(selector).evaluate("element => element.click()")
            assert page.evaluate(picker) and service.result(request)["status"] == "waiting"
        page.locator(selector).click()
        wait(lambda: service.result(request)["status"] != "waiting", "No picker result")
        selection = service.result(request)
        assert selection["status"] == "picked" and selection["text"] == value and selection["matches"] == 1
        assert selection["field"] == field and selection["attribute"] == attribute
        if field == "players":
            assert selection["player_id"]
        assert not service.actions()
        print("Picked", field, selection["selector"])
    capture = service.capture(*args, binding=target["binding"])
    data = json.dumps(capture["fixture"]).encode()
    assert b"private-" not in data
    expected = capture["fixture"]["expected"]
    assert expected["title"] == "Example Anime" and expected["episode"] == "12.50"
    assert expected["player"]["position"] > 0
    files = read_folder(project)
    files["fixtures/captured.json"] = data
    report = run(files)
    assert report["passed"] and report["count"] == 3
    print("Verified document-bound selection, private-field exclusions and fixture replay.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ap-builder-") as temp, sync_playwright() as playwright:
        folder = Path(temp)
        bridge = ExtensionBridge(0, secrets.token_hex(32))
        bridge.start()
        try:
            with playwright.chromium.launch_persistent_context(
                folder / "profile", channel="chrome", headless=True,
                ignore_default_args=["--disable-extensions"],
                args=["--enable-unsafe-extension-debugging", "--autoplay-policy=no-user-gesture-required"],
            ) as browser:
                exercise(folder, bridge, browser)
        finally:
            bridge.stop()
