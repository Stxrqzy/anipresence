"""Optional real Chromium extension smoke test using an isolated profile and local media.

    python scripts/check_browser_overlay.py --browser "path/to/msedge.exe"

Never opens the user's browser profile or reads its extension credentials.
"""
import argparse
import base64
import io
import json
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from websocket import create_connection
from src.browser.extension import ExtensionBridge
from src.core.overlay import OverlayProtocol
from src.core.player_commands import PlayerCommands


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    raw = io.BytesIO()
    with wave.open(raw, "wb") as audio:
        audio.setnchannels(1); audio.setsampwidth(1); audio.setframerate(8000)
        audio.writeframes(b"\x80"*8000*120)
    sound = raw.getvalue()
    player_port = 0

    class Page(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path == "/audio.wav":
                content, mime = sound, "audio/wav"
            elif self.path == "/player":
                content = b'<video id="video" autoplay muted controls src="/audio.wav" style="width:480px;height:280px"></video>'
                mime = "text/html"
            else:
                content = (f'<title>AniPresence local overlay fixture</title><h1>Local extension test fixture</h1>'
                           f'<iframe src="http://localhost:{player_port}/player" allow="autoplay; fullscreen" '
                           'style="width:520px;height:320px;border:0"></iframe>').encode()
                mime = "text/html"
            total = len(content)
            match = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", "")) if mime == "audio/wav" else None
            if match:
                start = min(int(match[1]), total-1)
                end = min(int(match[2]) if match[2] else total-1, total-1)
                content = content[start:end+1]
                self.send_response(206); self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
            else:
                self.send_response(200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content))); self.end_headers()
            try:
                self.wfile.write(content)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass  # Reloading/seeking legitimately cancels an in-flight media request.

    player = ThreadingHTTPServer(("127.0.0.1", 0), Page); player_port = player.server_address[1]
    page = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    for server in (player, page):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{page.server_address[1]}/fixture"
    protocol = OverlayProtocol(); commands = []
    desktop = PlayerCommands()
    binding = (1, 20, 1)
    bridge = ExtensionBridge(0, secrets.token_hex(32))
    interval = {"start": 1, "end": 10, "duration": 120, "category": "op", "id": "fixture", "source": url}
    show_overlay = True

    def states(tabs):
        protocol.publish({tab: {"url": url, "media": "anilist:ANIME:20", "title": "Local test fixture",
                               "unit": "1", "kind": "ANIME", "document": payload.get("documentID", ""),
                               "skip": interval, "autoSkip": False, "autoAllowed": True,
                                "overlayVisible": show_overlay, "duration": 120,
                                "playerID": payload.get("video", {}).get("playerID"),
                               "position": payload.get("video", {}).get("currentTime", 0),
                               "paused": payload.get("video", {}).get("paused", True)}
                          for tab, payload in tabs if payload.get("url") == url}, 1)
        return protocol.states(tabs)

    def perform(job):
        commands.append(job["command"])
        if job["command"] == "togglePause":
            return {"playerAction": "togglePause"}
        if job["command"] == "skip":
            return {"playerAction": "seek", "interval": interval}
        return {"message": "Fixture acknowledged"}

    def command(request):
        if request.get("command") == "desktopConfirm":
            return desktop.confirm(request["id"], binding, desktop_targets())
        if request.get("command") == "desktopResult":
            return desktop.finish(request["id"], request.get("status"), request.get("error", ""))
        protocol.submit(request); protocol.drain(1, perform)
        return protocol.submit(request)

    def desktop_targets():
        return [{"tab": str(tab), "url": payload["url"], "document": payload["documentID"],
                 "playerID": payload["video"]["playerID"],
                 "playerDocument": payload["playerDocument"], "playerURL": payload["playerURL"]}
                for tab, payload in bridge.live_tabs() if payload.get("url") == url and payload.get("playerDocument")]
    bridge.desktop_actions_provider = lambda: desktop.pending(binding, desktop_targets())
    bridge.overlay_provider = states; bridge.command_provider = command; bridge.start()
    process = None; sockets = []; counter = 0; extension_id = None

    def wait(predicate, label, timeout=25):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            result = predicate()
            if result:
                return result
            threading.Event().wait(.1)
        raise AssertionError("Timed out: "+label)

    def call(ws, method, params=None):
        nonlocal counter
        counter += 1; identity = counter
        ws.send(json.dumps({"id": identity, "method": method, "params": params or {}}))
        while True:
            response = json.loads(ws.recv())
            if response.get("id") == identity:
                if response.get("error"):
                    raise AssertionError(response["error"])
                return response.get("result") or {}

    def evaluate(ws, expression):
        result = call(ws, "Runtime.evaluate", {"expression": expression, "returnByValue": True,
                                              "awaitPromise": True, "userGesture": True})
        if result.get("exceptionDetails"):
            raise AssertionError(result["exceptionDetails"])
        return result.get("result", {}).get("value")

    def find_button(ws, caption):
        root = call(ws, "DOM.getDocument", {"depth": -1, "pierce": True})["root"]
        def visit(node):
            if (node.get("nodeName") == "BUTTON" and "disabled" not in node.get("attributes", [])
                    and any(c.get("nodeValue") == caption for c in node.get("children", []))):
                return node["nodeId"]
            for child in [*node.get("children", []), *node.get("shadowRoots", [])]:
                found = visit(child)
                if found:
                    return found
            return None
        return visit(root)

    def click(ws, caption):
        node = wait(lambda: find_button(ws, caption), caption)
        call(ws, "DOM.scrollIntoViewIfNeeded", {"nodeId": node})
        quad = call(ws, "DOM.getBoxModel", {"nodeId": node})["model"]["content"]
        x, y = sum(quad[::2])/4, sum(quad[1::2])/4
        for kind in ("mousePressed", "mouseReleased"):
            call(ws, "Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})

    try:
        with tempfile.TemporaryDirectory(prefix="overlay-profile-", dir=args.output) as temporary:
            folder = Path(temporary); extension = folder / "extension"; profile = folder / "profile"
            shutil.copytree(ROOT / "browser-extension", extension, ignore=shutil.ignore_patterns("settings.json"))
            (extension / "settings.json").write_text(json.dumps({"bridgePort": bridge.bound_port, "bridgeToken": bridge.token}))
            chrome = Path(args.browser).name.lower() == "chrome.exe"
            extension_flags = [] if chrome else [f"--disable-extensions-except={extension}", f"--load-extension={extension}"]
            process = subprocess.Popen([args.browser, "--headless=new", "--no-first-run", "--no-default-browser-check",
                f"--user-data-dir={profile}", "--remote-debugging-port=0", "--autoplay-policy=no-user-gesture-required",
                "--enable-unsafe-extension-debugging",
                *extension_flags, "--window-size=1100,800", url],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                port_file = profile / "DevToolsActivePort"
                wait(port_file.exists, "isolated browser debugging port")
                port = int(port_file.read_text().splitlines()[0])
                def targets():
                    with urlopen(f"http://127.0.0.1:{port}/json", timeout=3) as response:
                        return json.load(response)
                # Recent branded Chrome builds ignore --load-extension; use the
                # explicitly enabled CDP unpacked-extension API in this test profile.
                if chrome:
                    with urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3) as response:
                        browser_target = json.load(response)
                    browser_ws = create_connection(browser_target["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
                    sockets.append(browser_ws)
                    loaded = call(browser_ws, "Extensions.loadUnpacked", {"path": str(extension)})
                    extension_id = loaded["id"]
                    print(json.dumps({"test_extension_id": extension_id}))
                target = wait(lambda: next((t for t in targets() if t["type"] == "page" and t["url"] == url), None), "fixture page")
                ws = create_connection(target["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
                sockets.append(ws)
                call(ws, "Page.reload")
                wait(lambda: bridge.live_tabs(), "real extension report")
                wait(lambda: any(p.get("video", {}).get("currentTime", 0) > .25 and not p["video"].get("paused")
                                 for _, p in bridge.live_tabs()), "playing cross-origin player report")
                click(ws, "Details")
                wait(lambda: "openDetails" in commands, "authenticated details command")
                assert all("reading" not in payload for _, payload in bridge.live_tabs())
                click(ws, "Play / pause")
                wait(lambda: "togglePause" in commands, "authenticated player command")
                player_target = wait(lambda: next((t for t in targets() if t["type"] == "iframe" and "/player" in t["url"]), None),
                                     "cross-origin player CDP target")
                player_ws = create_connection(player_target["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
                sockets.append(player_ws)
                wait(lambda: evaluate(player_ws, "document.querySelector('video').paused"), "paused iframe video")
                evaluate(player_ws, "document.querySelector('video').currentTime=5")
                wait(lambda: evaluate(player_ws, "document.querySelector('video').currentTime>=5 && !document.querySelector('video').seeking"),
                     "fixture seek before interval command")
                click(ws, "Skip interval")
                wait(lambda: evaluate(player_ws, "document.querySelector('video').currentTime>=10"), "validated interval seek")
                target = wait(lambda: next(iter(desktop_targets()), None), "desktop player capability")
                identity = desktop.submit(binding, target, "seekTo", 35, 120)
                wait(lambda: desktop.result(identity)["status"] in {"done", "error"}, "desktop timestamp acknowledgement")
                assert desktop.result(identity)["status"] == "done", desktop.result(identity)
                assert evaluate(player_ws, "Math.abs(document.querySelector('video').currentTime-35)<2")
                identity = desktop.submit(binding, target, "togglePause")
                wait(lambda: desktop.result(identity)["status"] in {"done", "error"}, "desktop play acknowledgement")
                assert desktop.result(identity)["status"] == "done", desktop.result(identity)
                assert not evaluate(player_ws, "document.querySelector('video').paused")
                evaluate(ws, "document.documentElement.requestFullscreen().then(()=>true)")
                wait(lambda: evaluate(ws, "!!document.fullscreenElement"), "document fullscreen")
                click(ws, "Details")
                wait(lambda: commands.count("openDetails") == 2, "fullscreen details")
                screenshot = call(ws, "Page.captureScreenshot", {"format": "png"})["data"]
                (args.output / "overlay-fullscreen.png").write_bytes(base64.b64decode(screenshot))
                evaluate(ws, "document.exitFullscreen().then(()=>true)")
                show_overlay = False
                wait(lambda: evaluate(ws, """Array.from(document.documentElement.children).some(
                     e=>e.hidden && e.style.zIndex==='2147483647' && !e.getClientRects().length)"""),
                     "desktop hides on-page overlay")
                def extension_worker():
                    for t in targets():
                        if t["type"] != "service_worker" or not t["url"].endswith("/background.js"):
                            continue
                        if extension_id and t["url"] != f"chrome-extension://{extension_id}/background.js":
                            continue
                        connection = create_connection(t["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
                        if evaluate(connection, "chrome.runtime.getManifest().name") == "AniPresence Bridge":
                            sockets.append(connection)
                            return connection
                        connection.close()
                worker = wait(extension_worker, "extension worker")
                family = "Chrome" if chrome else "Edge"
                assert bridge.diagnostics()["browsers"] == [family]
                assert all(tab.startswith(family + ":") for tab, _ in bridge.live_tabs())
                panel_url = evaluate(worker, "chrome.runtime.getURL('panel.html')")
                def panel_target(exclude=None):
                    return next((t for t in targets() if t["url"] == panel_url and t["id"] != exclude), None)
                def panel_socket(item):
                    connection = create_connection(item["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
                    sockets.append(connection)
                    # Chrome exposes the side-panel document before it has a viewport.
                    wait(lambda: evaluate(connection, "innerWidth > 0 && innerHeight > 0 && "
                                         "document.querySelector('#title')?.textContent === 'Local test fixture'"),
                         "authenticated panel state")
                    assert evaluate(connection, "document.querySelector('#browser').textContent") == family + " Bridge"
                    return connection
                evaluate(worker, "chrome.action.openPopup().then(()=>true)")
                popup = wait(panel_target, "browser action popup")
                popup_ws = panel_socket(popup)
                wait(lambda: evaluate(popup_ws, "innerWidth >= 360 && document.body.scrollWidth <= innerWidth"),
                     "toolbar popup fits its content")
                screenshot = call(popup_ws, "Page.captureScreenshot", {"format": "png"})["data"]
                (args.output / "popup.png").write_bytes(base64.b64decode(screenshot))
                click(popup_ws, "Open details")
                wait(lambda: commands.count("openDetails") == 3, "popup details with overlay disabled")
                wait(lambda: evaluate(popup_ws, "document.querySelector('#notice').textContent === 'Done'"),
                     "popup command acknowledgement")
                click(popup_ws, "Side panel")
                wait(lambda: evaluate(worker, "chrome.runtime.getContexts({}).then(xs=>xs.some(x=>x.contextType==='SIDE_PANEL'))"),
                     "browser side panel context")
                sidebar_ws = panel_socket(wait(lambda: panel_target(popup["id"]), "extension side panel"))
                screenshot = call(sidebar_ws, "Page.captureScreenshot", {"format": "png"})["data"]
                (args.output / "side-panel.png").write_bytes(base64.b64decode(screenshot))
                click(sidebar_ws, "Pause")
                wait(lambda: evaluate(player_ws, "document.querySelector('video').paused"), "side panel paused player")
                print(json.dumps({"browser": Path(args.browser).name, "commands": commands,
                                  "iframe_playback": True, "validated_seek": True, "document_fullscreen": True,
                                  "popup_details": True, "side_panel_playback": True,
                                   "anime_only_reports": True, "desktop_timestamp_restore": True, "desktop_playback": True}))
            except Exception:
                print(json.dumps({"commands": commands, "video_reports": [p.get("video") for _, p in bridge.live_tabs()]}))
                if "port" in locals():
                    discovered = targets()
                    print(json.dumps({"targets": [{"type": t["type"], "url": t.get("url")} for t in discovered]}))
                    if extension_id:
                        try:
                            info = call(browser_ws, "Target.createTarget", {"url": "chrome://extensions/"})
                            info_target = wait(lambda: next((t for t in targets() if t["id"] == info["targetId"]), None),
                                               "extension diagnostics")
                            info_ws = create_connection(info_target["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
                            sockets.append(info_ws)
                            probe = f"""new Promise(resolve=>chrome.developerPrivate.getExtensionsInfo(
                              {{includeDisabled:true,includeTerminated:true}},
                              items=>{{const item=items.find(x=>x.id==={json.dumps(extension_id)});
                                resolve(item ? {{state:item.state, disableReasons:item.disableReasons,
                                  runtimeErrors:item.runtimeErrors, manifestErrors:item.manifestErrors}} : null)}}))"""
                            print(json.dumps({"extension_state": evaluate(info_ws, probe)}))
                        except Exception as diagnostic_error:
                            print(json.dumps({"extension_diagnostic_error": str(diagnostic_error)}))
                    for target in discovered:
                        if (target["type"] == "service_worker" and target.get("url", "").endswith("/background.js")
                                and (extension_id is None or target["url"].startswith(f"chrome-extension://{extension_id}/"))):
                            worker = create_connection(target["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
                            sockets.append(worker)
                            probe = f"""(async()=>({{
                              tabs: lastPerTab.size,
                              permission: await chrome.permissions.contains({{origins:['http://127.0.0.1:{bridge.bound_port}/*']}}),
                              ping: await fetch('http://127.0.0.1:{bridge.bound_port}/ping',
                                {{headers:{{'X-AniPresence-Token':(await getConfig()).bridgeToken}}}})
                                .then(r=>r.status).catch(e=>String(e))
                            }}))()"""
                            try:
                                print(json.dumps({"worker": evaluate(worker, probe)}))
                            except Exception as diagnostic_error:
                                print(json.dumps({"worker_diagnostic_error": str(diagnostic_error)}))
                if "ws" in locals():
                    try:
                        root = call(ws, "DOM.getDocument", {"depth": -1, "pierce": True})
                        (args.output / "failure-dom.json").write_text(json.dumps(root), encoding="utf-8")
                    except Exception:
                        pass
                raise
            finally:
                for ws in sockets:
                    ws.close()
                if process.poll() is None:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                   capture_output=True, timeout=15)
                    process.wait(timeout=15)
    finally:
        bridge.stop(); page.shutdown(); player.shutdown()


if __name__ == "__main__":
    main()
