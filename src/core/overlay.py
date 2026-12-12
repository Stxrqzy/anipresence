"""Bounded, expiring overlay sessions and replay-safe command acknowledgements."""
import copy
import hashlib
import json
import secrets
import threading
import time
from collections import OrderedDict, deque


class OverlayProtocol:
    COMMANDS = {"togglePause", "bookmark", "openDetails", "hide", "theme", "position", "skip", "autoSkip"}
    TTL = 20

    def __init__(self):
        self.lock = threading.RLock()
        self.sessions = {}
        self.receipts = OrderedDict()
        self.queue = deque(maxlen=64)

    def publish(self, states, generation):
        now = time.monotonic()
        with self.lock:
            fresh = {}
            for tab, state in states.items():
                binding = (generation, state["url"], state["media"], state.get("unit", ""),
                           state.get("document", ""), state.get("playerID", ""))
                previous = self.sessions.get(str(tab))
                token = previous["token"] if previous and previous["binding"] == binding and now-previous["at"] <= self.TTL else secrets.token_hex(24)
                fresh[str(tab)] = {"token": token, "binding": binding, "at": now, "state": copy.deepcopy(state)}
            self.sessions = fresh

    def states(self, tabs):
        with self.lock:
            now = time.monotonic()
            return {str(tab): dict(session["state"], session=session["token"], expiresIn=self.TTL)
                    for tab, payload in tabs for session in [self.sessions.get(str(tab))]
                    if session and now-session["at"] <= self.TTL and payload.get("url") == session["state"]["url"]
                    and (payload.get("documentID") or "") == session["state"].get("document", "")}

    def submit(self, request):
        if not isinstance(request, dict):
            raise ValueError("Invalid command")
        identity = request.get("id")
        if (not isinstance(identity, str) or not 1 <= len(identity) <= 80
                or request.get("command") not in self.COMMANDS
                or not isinstance(request.get("tab"), str) or not isinstance(request.get("session"), str)):
            raise ValueError("Invalid command")
        canonical = {key: request.get(key) for key in ("id", "command", "tab", "session")}
        canonical["automatic"] = request.get("automatic") is True
        fingerprint = hashlib.sha256(json.dumps(canonical, sort_keys=True).encode()).hexdigest()
        with self.lock:
            previous = self.receipts.get(identity)
            if previous:
                if previous["fingerprint"] != fingerprint:
                    raise ValueError("Command ID was reused with different data")
                return copy.deepcopy(previous["result"])
            session = self.sessions.get(request["tab"])
            if (not session or not secrets.compare_digest(session["token"], request["session"])
                    or time.monotonic()-session["at"] > self.TTL):
                raise ValueError("Overlay session expired")
            if len(self.queue) >= self.queue.maxlen:
                raise ValueError("Command queue is full")
            job = dict(canonical, binding=session["binding"], state=copy.deepcopy(session["state"]))
            self.queue.append(job)
            result = {"id": identity, "status": "pending"}
            self.receipts[identity] = {"fingerprint": fingerprint, "result": result}
            while len(self.receipts) > 512:
                self.receipts.popitem(last=False)
            return dict(result)

    def drain(self, generation, perform):
        with self.lock:
            jobs = list(self.queue); self.queue.clear()
        for job in jobs:
            try:
                with self.lock:
                    session = self.sessions.get(job["tab"])
                    if (job["binding"][0] != generation or not session
                            or session["binding"] != job["binding"] or session["token"] != job["session"]
                            or time.monotonic()-session["at"] > self.TTL):
                        raise ValueError("Account or browser session changed")
                response = perform(job) or {}
                result = dict(response, id=job["id"], status="done")
            except Exception as exc:
                result = {"id": job["id"], "status": "error", "error": str(exc)[:300]}
            with self.lock:
                if job["id"] in self.receipts:
                    self.receipts[job["id"]]["result"] = result
