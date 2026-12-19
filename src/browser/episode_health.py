"""Read public episode metadata in a disposable, extension-free Chromium process."""
import json
import os
import re
import subprocess
import tempfile
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import NamedTuple

from websocket import WebSocketException, WebSocketTimeoutException, create_connection

from .cdp import ChromeClient
from .detectors import PageContext
from .sites import extension_directory


class Sample(NamedTuple):
    url: str
    series: str
    episode: int


# Application-owned destinations only. Never use a package URL, fixture, search
# result, user history or a link selected by a website at runtime.
SAMPLES = {
    "official-watchcartoononline": Sample("https://www.watchcartoononline.com/detail/4178", "Attack on Titan", 1),
    "reanime": Sample("https://reanime.cz/watch/tian-ying-uc7xvw?ep=1", "Tian Ying", 1),
    "animex": Sample("https://animex.one/watch/the-summer-hikaru-died-177689-episode-1", "The Summer Hikaru Died", 1),
    "official-anipm": Sample("https://ani.pm/anime/monster-1561/episode-5", "Monster", 5),
    "official-bilibili": Sample("https://www.bilibili.tv/en/play/34558/340091", "KonoSuba", 1),
    "official-miruro": Sample("https://miruro.cx/watch?id=16498&ep=1", "Attack on Titan", 1),
    "official-wcofun": Sample("https://www.wcoflix.tv/attack-on-titan-episode-1-english-subbed", "Attack on Titan", 1),
}


class Skipped(Exception):
    """Only fixed, user-facing reasons may cross the browser boundary."""


class Cancelled(Exception):
    pass


_READ = r"""
    const title = document.title.slice(0, 1000);
    const body = (document.body?.innerText || '').slice(0, 32000);
    const selection = document.querySelector('#youarewatching')?.textContent.trim();
    const ordinal = document.querySelector('.ytw-title__n')?.textContent.trim();
    const heading = document.querySelector('h1.ytw-title')?.textContent.trim();
    const episode = location.hostname === 'www.watchcartoononline.com'
        ? selection?.match(/^Episode\s+(\d{1,4})$/i)?.[1]
        : location.hostname === 'ani.pm'
        ? (ordinal?.match(/^(\d{1,4})\.?$/)?.[1] || heading?.match(/^Episode\s+(\d{1,4})\b/i)?.[1])
        : null;
    return {url:location.href.slice(0, 4096), title, body, episode:Number(episode)||null,
            ready:document.readyState !== 'loading', data:AniPresenceSDK.collect(plans)};
"""


def _context(sample, info):
    if info["url"] != sample.url:
        raise Skipped("Redirected away from the reviewed episode.")
    title = info["title"]
    text = (title + "\n" + info["body"]).casefold()
    if re.search(r"just a moment|attention required|verify (?:that )?you are human|captcha|access denied|"
                 r"checking your browser|security verification|verifying whether", text):
        raise Skipped("Site requires verification or denied access.")
    if re.search(r"(?:sign in|log ?in|subscribe|upgrade|join now) to (?:watch|continue|view|unlock)|"
                 r"(?:premium|subscription|membership|login) required|premium only|start your free trial", text):
        raise Skipped("Sign-in or subscription required.")
    if re.search(r"(?:not available|unavailable|blocked) in your (?:region|area|country|location)|"
                 r"region (?:restricted|locked)", text):
        raise Skipped("Unavailable in this region.")
    if re.search(r"currently unavailable|(?:page|episode|video|anime) (?:is )?(?:not found|unavailable)|"
                 r"404 not found|has been removed", text):
        raise Skipped("Episode unavailable.")
    # A watch URL alone can satisfy several real adapters even on a 200 error page.
    label = rf"\b(?:episode|ep|e)\.?\s*0*{sample.episode}(?![\d.])"
    if (not info["ready"] or not info["body"].strip() or sample.series.casefold() not in title.casefold()
            or not (re.search(label, title, re.IGNORECASE) or info["episode"] == sample.episode
                    or re.search(label, info["body"][:1000], re.IGNORECASE))):
        raise Skipped("Could not verify the public episode on this page.")
    return PageContext(sample.url, title, episode=info["episode"], extension_data=info["data"])


class _Browser:
    def __init__(self, socket, stopped):
        self.socket = socket
        self.stopped = stopped
        self.serial = 0
        self.session = None

    def _send(self, method, params, session=None):
        self.serial += 1
        msg = {"method": method, "params": params, "id": self.serial}
        if session:
            msg["sessionId"] = session
        self.socket.send(json.dumps(msg))
        return self.serial

    def _call(self, method, **params):
        number = self._send(method, params, self.session)
        while time.monotonic() < self.deadline:
            if self.stopped():
                raise Cancelled
            try:
                msg = json.loads(self.socket.recv())
            except WebSocketTimeoutException:
                continue
            if msg.get("id") == number:
                if "error" in msg:
                    raise Skipped("Browser could not inspect the page.")
                return msg["result"]
            if self.session and msg.get("sessionId") == self.session and msg.get("method") == "Fetch.requestPaused":
                self._request(msg["params"])
        raise Skipped("Episode page timed out.")

    def _request(self, event):
        """Allow the one reviewed GET. Reject redirects before following them."""
        request = event["request"]
        args = {"requestId": event["requestId"]}
        if (event["resourceType"] == "Document" and request["url"] == self.sample.url
                and request["method"] == "GET" and not event.get("redirectedRequestId")):
            if not self.requested:
                self.requested = True
                self._send("Fetch.continueRequest", dict(args, interceptResponse=True), self.session)
                return
            status = event.get("responseStatusCode", 0)
            if status != 200:
                if 300 <= status < 400:
                    raise Skipped("Redirect blocked; the public episode may have moved.")
                if status in (401, 402, 403, 412, 429, 451):
                    raise Skipped(f"Site restricted access (HTTP {status}).")
                raise Skipped(f"Episode unavailable (HTTP {status})." if status else "Site could not be reached.")
            headers = event["responseHeaders"]
            if not any(h["name"].lower() == "content-type" and h["value"].split(";")[0].strip().lower() == "text/html"
                       for h in headers):
                raise Skipped("Site did not return an HTML episode page.")
            # Block frames, media, connections, popups and downloads. AnimeX
            # hydrates its episode list from inline data and hashed JS bundles.
            policy = "default-src 'none'; base-uri 'none'; form-action 'none'; sandbox"
            if self.dynamic:
                policy += " allow-scripts allow-same-origin; script-src 'self' 'unsafe-inline'"
            headers.append({"name": "Content-Security-Policy", "value": policy})
            # At response stage omitting `body` preserves the server's actual
            # response. Only tighten its policy, never replace the page.
            self._send("Fetch.fulfillRequest", dict(args, responseCode=200, responseHeaders=headers), self.session)
            self.accepted = True
        elif (self.dynamic and event["resourceType"] == "Script" and request["method"] == "GET"
              and not event.get("redirectedRequestId") and re.fullmatch(
                  r"https://animex\.one/_app/immutable/(?:entry|nodes|chunks)/[\w.-]+\.js", request["url"])):
            self._send("Fetch.continueRequest", args, self.session)
        else:
            self._send("Fetch.failRequest", dict(args, errorReason="BlockedByClient"), self.session)

    def read(self, identity, plans):
        self.sample = SAMPLES[identity]
        self.dynamic = identity == "animex"
        self.requested = self.accepted = False
        self.deadline = time.monotonic() + (12 if self.dynamic else 7)
        if self.stopped():
            raise Cancelled
        target = self._call("Target.createTarget", url="about:blank", background=True)["targetId"]
        try:
            self.session = self._call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
            self._call("Fetch.enable", patterns=[{"urlPattern": "*"}])
            nav = self._call("Page.navigate", url=self.sample.url)
            if nav.get("errorText") or not self.accepted:
                raise Skipped("Site could not be reached securely.")
            world = self._call("Page.createIsolatedWorld", frameId=nav["frameId"], worldName="episode-health")
            sdk = (extension_directory() / "sdk.js").read_text(encoding="utf-8")
            script = "(() => {\n" + sdk + "\nconst plans = " + json.dumps(plans) + ";\n" + _READ + "})()"
            settle = time.monotonic() + 4
            while True:
                reply = self._call("Runtime.evaluate", expression=script, returnByValue=True,
                                   contextId=world["executionContextId"], timeout=1000)
                info = reply["result"].get("value")
                if not info:
                    raise Skipped("Browser could not read the episode page.")
                if info["ready"] and not (self.dynamic and time.monotonic() < settle
                                          and "currently unavailable" in info["body"].casefold()):
                    return _context(self.sample, info)
                time.sleep(.1)
        finally:
            self.session = None
            self._close("Target.closeTarget", targetId=target)

    def _close(self, method, **params):
        # Cleanup has its own deadline and must run even when stopped().
        number = self._send(method, params)
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            try:
                message = json.loads(self.socket.recv())
            except WebSocketTimeoutException:
                continue
            if message.get("id") == number:
                return


@contextmanager
def _profile():
    profile = tempfile.TemporaryDirectory(prefix="anipresence-health-")
    try:
        yield profile.name
    finally:
        # Windows can release Chromium child-process file locks after its
        # parent has exited. Retry only our own freshly allocated directory.
        deadline = time.monotonic() + 5
        while True:
            try:
                profile.cleanup()
                break
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.1)


def _windows_job(process):
    """Keep all Chrome children tied to this run, even if the desktop exits."""
    import ctypes as c

    class BasicLimits(c.Structure):
        _fields_ = [("times", c.c_int64 * 2), ("flags", c.c_uint32),
                    ("working_set", c.c_size_t * 2), ("active", c.c_uint32),
                    ("affinity", c.c_size_t), ("priority", c.c_uint32), ("scheduling", c.c_uint32)]

    class ExtendedLimits(c.Structure):
        _fields_ = [("basic", BasicLimits), ("io", c.c_uint64 * 6), ("memory", c.c_size_t * 4)]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = c.c_void_p
    job = c.c_void_p(kernel.CreateJobObjectW(None, None))
    if not job:
        raise c.WinError(c.get_last_error())
    limits = ExtendedLimits()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (not kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits))
            or not kernel.AssignProcessToJobObject(job, c.c_void_p(int(process._handle)))):
        error = c.WinError(c.get_last_error())
        kernel.CloseHandle(job)
        raise error
    return lambda: kernel.CloseHandle(job)


@contextmanager
def browser(stopped, tracking_port):
    """Connect only to the endpoint written in our new, random profile."""
    exe = ChromeClient().find_chrome() or ChromeClient(browser="edge").find_chrome()
    if not exe:
        raise Skipped("Install Chrome or Edge for automatic checks.")
    if stopped():
        raise Cancelled
    with _profile() as folder:
        process = subprocess.Popen([
            exe, "--headless=new", "--incognito", "--disable-extensions", "--remote-debugging-port=0",
            "--remote-debugging-address=127.0.0.1", f"--user-data-dir={folder}", "--no-first-run",
            "--no-default-browser-check", "--disable-background-networking", "--disable-sync",
            "--disable-component-update", "--mute-audio", "--autoplay-policy=user-gesture-required", "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        client = None
        close_job = None
        try:
            if os.name == "nt":
                close_job = _windows_job(process)
            deadline = time.monotonic() + 6
            while process.poll() is None and time.monotonic() < deadline:
                if stopped():
                    raise Cancelled
                try:
                    port, path = (Path(folder) / "DevToolsActivePort").read_text().splitlines()
                    if (1 <= int(port) <= 65535 and int(port) != int(tracking_port)
                            and re.fullmatch(r"/devtools/browser/[a-fA-F0-9-]+", path)):
                        break
                except (OSError, ValueError):
                    pass
                time.sleep(.05)
            else:
                raise Skipped("Temporary browser did not start.")
            socket = create_connection(f"ws://127.0.0.1:{port}{path}", timeout=1, suppress_origin=True,
                                       http_no_proxy=["127.0.0.1"])
            client = _Browser(socket, stopped)
            socket.settimeout(.25)
            client.deadline = time.monotonic() + 2
            client._call("Browser.setDownloadBehavior", behavior="deny")
            yield client
        finally:
            if client:
                with suppress(OSError, WebSocketException, ValueError):
                    client._close("Browser.close")
                with suppress(OSError, WebSocketException):
                    client.socket.shutdown()
            with suppress(subprocess.TimeoutExpired):
                process.wait(timeout=1 if client else .1)
            if close_job:
                close_job()
            elif process.poll() is None:
                process.kill()
            process.wait(timeout=15)
