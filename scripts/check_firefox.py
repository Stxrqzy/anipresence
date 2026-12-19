"""Firefox temporary add-on smoke test using an isolated WebDriver profile."""
import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import wave
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial

import requests
from build_browser import build

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.browser.extension import ExtensionBridge


def check(browser, driver, directory):
    public = directory / "public"
    public.mkdir()
    with wave.open(str(public / "test.wav"), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(1)
        audio.setframerate(8000)
        audio.writeframes(b"\x80"*8000*90)
    (public / "index.html").write_text('<title>Local fixture</title><video muted autoplay src="test.wav"></video>')
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    site = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(public)))
    url = f"http://127.0.0.1:{site.server_port}/"
    threading.Thread(target=site.serve_forever, daemon=True).start()
    bridge = ExtensionBridge(0, secrets.token_hex(32))
    bridge.start()
    session = requests.Session()
    session.trust_env = False
    endpoint = None
    process = subprocess.Popen([str(driver), "--host", "127.0.0.1", "--port", str(port)],
                               cwd=directory, env=dict(os.environ, TEMP=str(directory), TMP=str(directory),
                               APPDATA=str(directory), LOCALAPPDATA=str(directory)),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def post(path, data):
        response = session.post(base+path, json=data, timeout=45)
        value = response.json()["value"]
        if not response.ok:
            raise RuntimeError(value.get("message", response.status_code))
        return value

    try:
        package = directory / "test.xpi"
        build(package, "firefox")
        # Provision the random test token only inside the disposable copy.
        with zipfile.ZipFile(package, "a") as archive:
            archive.writestr("settings.json", json.dumps(dict(bridgePort=bridge.bound_port, bridgeToken=bridge.token)))
        for _ in range(100):
            try:
                if session.get(base+"/status", timeout=1).ok:
                    break
            except requests.ConnectionError:
                time.sleep(.1)
        info = post("/session", {"capabilities": {"alwaysMatch": {"browserName": "firefox",
            "moz:firefoxOptions": {"binary": str(browser), "args": ["-headless"],
            "prefs": {"media.autoplay.default": 0, "app.update.auto": False}}}}})
        endpoint = "/session/"+info["sessionId"]
        addon = post(endpoint+"/moz/addon/install", {"path": str(package), "temporary": True})
        assert addon == "bridge@anipresence.local"
        post(endpoint+"/url", {"url": url})
        deadline = time.monotonic()+25
        while time.monotonic() < deadline:
            for tab, report in bridge.live_tabs():
                video = report.get("video") or {}
                if report.get("url") == url and video.get("currentTime", 0) > 1:
                    assert report["documentID"] and video["hasVideo"] and "reading" not in report
                    assert tab.startswith("Firefox:") and report["browser"] == "Firefox"
                    post(endpoint+"/url", {"url": "about:blank"})
                    print(json.dumps({"firefox": info["capabilities"]["browserVersion"], "addon": addon,
                                      "authenticated_report": True, "duration": video["duration"]}))
                    return
            time.sleep(.25)
        raise AssertionError(f"No advancing Firefox playback report: {bridge.diagnostics()}")
    finally:
        try:
            if endpoint:
                session.delete(base+endpoint, timeout=60).raise_for_status()
        finally:
            process.terminate()
            process.wait(timeout=10)
            bridge.stop()
            site.shutdown()
            site.server_close()
            session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("browser", type=Path)
    parser.add_argument("driver", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="anipresence-firefox-") as tmp:
        check(args.browser.resolve(strict=True), args.driver.resolve(strict=True), Path(tmp))
