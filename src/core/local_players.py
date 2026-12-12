"""Opt-in native player readers. Only a sanitized title enters anime matching."""
import json
import math
import os
import re
import time
from pathlib import PureWindowsPath

from ..browser.detectors import Detection, VideoState

MPV_PIPE = r"\\.\pipe\anipresence-mpv"
VLC_STATUS = "http://127.0.0.1:8080/requests/status.json"
FIELDS = ("filename", "time-pos", "duration", "pause", "speed", "seeking")


def parse_filename(value):
    """Use the basename only. Ambiguous movies and ordinary files need a manual match."""
    if not isinstance(value, str) or len(value) > 4096 or "://" in value:
        return None
    name = PureWindowsPath(value).name
    name = re.sub(r"(?i)\.(?:mkv|mp4|webm|avi|m4v|mov|ts)$", "", name)
    name = re.sub(r"\[[^\]]{0,150}\]", " ", name).replace("_", " ").strip()
    match = re.fullmatch(
        r"(?i)(.{1,180}?)\s*(?:[-–—]\s*|[. ]+)(?:s(\d{1,2})[. ]*e|ep(?:isode)?[. ]*)?"
        r"(\d{1,4}(?:\.\d{1,3})?|(?:OVA|OAD|SP|Special)[. ]*\d{0,3})(?:v\d+)?(?:\s+[-–—].*|\s*\([^)]*\))?", name)
    if not match:
        return None
    title, season, label = match.groups()
    title = " ".join(title.replace(".", " ").strip(" -").split())
    if not title or any(ord(c) < 32 for c in title) or any(c in title for c in ("\\", "/", ":", "@", "?")):
        return None
    if season and int(season) > 1:
        title += f" Season {int(season)}"
    if label.isdecimal():
        if not 0 < int(label) < 1900 or int(label) in (480, 720, 1080):
            return None
        label = int(label)
    return title, label


def detection(player, name, position, duration, paused, rate=1, seeking=False):
    item = parse_filename(name)
    if not item or type(paused) is not bool or type(seeking) is not bool:
        return None
    if not all(type(n) in (int, float) and math.isfinite(n) for n in (position, duration, rate)):
        return None
    if not 0 <= position < duration <= 86400 or not .1 <= rate <= 16:
        return None
    title, episode = item
    return Detection(player, "", raw_title=title, cleaned_title=title, episode=episode,
                     source="local", video=VideoState(True, position, duration, paused,
                         ready_state=3, playback_rate=rate, seeking=seeking, src=player))


def vlc(password):
    if not password:
        return None
    import requests
    with requests.Session() as session:
        session.trust_env = False
        with session.get(VLC_STATUS, auth=("", password), allow_redirects=False,
                         timeout=(.25, .4), stream=True) as response:
            if response.status_code != 200:
                return None
            payload = response.raw.read(65537)
            if len(payload) > 65536:
                return None
            data = json.loads(payload)
    if data.get("state") not in ("playing", "paused"):
        return None
    meta = data.get("information", {}).get("category", {}).get("meta", {})
    return detection("VLC", meta.get("filename") or meta.get("title"), data.get("time"),
                     data.get("length"), data["state"] == "paused", data.get("rate", 1))


def mpv():
    if os.name != "nt":
        return None
    import ctypes
    import msvcrt
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    set_state = kernel.SetNamedPipeHandleState
    set_state.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p]
    with open(MPV_PIPE, "r+b", buffering=0) as pipe:
        # PIPE_NOWAIT: never wait on a player that stops responding.
        mode = wintypes.DWORD(1)
        if not set_state(msvcrt.get_osfhandle(pipe.fileno()), ctypes.byref(mode), None, None):
            return None
        requests = b"".join((json.dumps({"command": ["get_property", field], "request_id": i})+"\n").encode()
                            for i, field in enumerate(FIELDS, 1))
        if pipe.write(requests) != len(requests):
            return None
        data, buffer, total = {}, b"", 0
        deadline = time.monotonic()+.4
        while len(data) < len(FIELDS) and time.monotonic() < deadline and total <= 65536:
            try:
                chunk = pipe.read(4096)
            except OSError as exc:
                if getattr(exc, "winerror", None) != 232:
                    raise
                chunk = None
            if not chunk:
                time.sleep(.01)
                continue
            total += len(chunk)
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                reply = json.loads(line)
                index = reply.get("request_id")
                if type(index) is int and 1 <= index <= len(FIELDS) and reply.get("error") == "success":
                    data[FIELDS[index-1]] = reply.get("data")
        if len(data) == len(FIELDS):
            return detection("mpv", *(data[field] for field in FIELDS))


def active(config):
    paused = None
    for enabled, read in ((config.mpv_enabled, mpv), (config.vlc_enabled, lambda: vlc(config.vlc_password))):
        if enabled:
            try:
                current = read()
                if current and not current.video.paused:
                    return current
                if current and not paused:
                    paused = current
            except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError):
                continue
    return paused
