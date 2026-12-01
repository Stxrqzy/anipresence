"""Expiring, at-most-once desktop actions bound to an account and player document."""
import math
import threading
import time
import uuid
from collections import OrderedDict


class PlayerCommands:
    TTL = 15

    def __init__(self):
        self.lock = threading.RLock()
        self.jobs = OrderedDict()

    def submit(self, binding, target, action, position=None, duration=None):
        if action not in {"togglePause", "seekTo"}:
            raise ValueError("Unsupported player action")
        if action == "seekTo" and (any(type(v) not in (float, int) or not math.isfinite(v) for v in (position, duration))
                                  or not 0 <= position < duration):
            raise ValueError("Timestamp is outside this video's duration")
        with self.lock:
            if sum(row["status"] == "pending" and time.monotonic()-row["at"] < self.TTL for row in self.jobs.values()) >= 16:
                raise ValueError("Player command queue is full")
            identity = uuid.uuid4().hex
            self.jobs[identity] = {"binding": binding, "target": dict(target), "action": action,
                                   "position": position, "duration": duration, "status": "pending", "at": time.monotonic()}
            while len(self.jobs) > 64:
                self.jobs.popitem(last=False)
        return identity

    def pending(self, binding, targets):
        with self.lock:
            return [dict(row["target"], id=identity, command=row["action"], position=row["position"], duration=row["duration"])
                    for identity, row in self.jobs.items() if row["binding"] == binding and row["status"] == "pending"
                    and time.monotonic()-row["at"] < self.TTL and row["target"] in targets]

    def confirm(self, identity, binding, targets):
        with self.lock:
            row = self.jobs.get(identity)
            if (not row or row["status"] != "pending" or row["binding"] != binding or row["target"] not in targets
                    or time.monotonic()-row["at"] >= self.TTL):
                raise ValueError("Account, player or pending command changed")
            row["status"] = "claimed"
            return {"status": "ready"}

    def finish(self, identity, status, error=""):
        with self.lock:
            row = self.jobs.get(identity)
            if row and row["status"] == "claimed" and status in {"done", "error"}:
                row.update(status=status, error=str(error)[:300])
            return self.result(identity)

    def result(self, identity):
        with self.lock:
            row = self.jobs.get(identity)
            if not row:
                return {"status": "error", "error": "Command unavailable"}
            if row["status"] in {"pending", "claimed"} and time.monotonic()-row["at"] >= self.TTL:
                return {"status": "error", "error": "Player did not acknowledge the command"}
            return {"status": row["status"], "error": row.get("error", "")}
