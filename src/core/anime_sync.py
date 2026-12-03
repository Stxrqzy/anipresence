"""Durable account-owned anime progress intent, separate from measured history."""
import json
import math
import time

from .private_store import PrivateStore, RevisionConflict, privacy_atomic


class AnimeSyncQueue:
    def __init__(self, path, account):
        if not account.strip():
            raise ValueError("Automatic synchronization requires a named account")
        self.store = PrivateStore(path, account)
        self.account = account.strip()

    @privacy_atomic
    def enqueue(self, identity, episode, total, title, observed_at, session_start, expected=None):
        if not self.store.allowed("sync"):
            return False
        if (type(identity) is not int or identity <= 0 or type(episode) is not int
                or not 1 <= episode <= 100000 or not all(math.isfinite(t) and t >= 0 for t in (observed_at, session_start))):
            raise ValueError("Invalid completed episode")
        body = {"episode": episode, "total": total, "title": str(title)[:300],
                "observed_at": observed_at, "session_start": session_start, "expected": expected}
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM anime_sync WHERE owner=? AND identity=?",
                             (self.store.owner, identity)).fetchone()
            if row:
                previous = json.loads(row["body"])
                # Polling the same episode must not reset failures or revive a cancelled intent.
                if previous["episode"] >= episode and session_start <= previous["session_start"]:
                    return False
                if row["state"] == "done" and previous["episode"] >= episode:
                    return False
                if row["state"] == "pending":
                    if previous["episode"] >= episode:
                        return False
                    body["expected"] = previous.get("expected")
            revision = row["revision"]+1 if row else 1
            db.execute("INSERT OR REPLACE INTO anime_sync VALUES(?,?,?,?, 'pending',0,0,'')",
                       (self.store.owner, identity, revision, self.store._encode(body)))
            return True

    def rows(self, due=False, now=None):
        with self.store.connect() as db:
            rows = db.execute("""SELECT * FROM anime_sync WHERE owner=? AND state IN ('pending','conflict')
                """ + ("AND state='pending' AND retry_at<=? " if due else "") +
                "ORDER BY retry_at,identity LIMIT 500",
                (self.store.owner, time.time() if now is None else now) if due else (self.store.owner,)).fetchall()
            return [dict(row, body=json.loads(row["body"])) for row in rows]

    def current(self, operation, lease):
        if not self.store.allowed("sync"):
            return False
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            locked = db.execute("UPDATE sync_leases SET expires=? WHERE owner=? AND token=? AND expires>?",
                                (time.time()+180, self.store.owner, lease, time.time())).rowcount
            return bool(locked and db.execute("""SELECT 1 FROM anime_sync
                WHERE owner=? AND identity=? AND revision=? AND state='pending'""",
                (self.store.owner, operation["identity"], operation["revision"])).fetchone())

    @privacy_atomic
    def finish(self, operation, state="done", error="", remote=None):
        if not self.store.allowed("sync"):
            return
        if state not in {"done", "conflict", "cancelled"}:
            raise ValueError("Invalid synchronization state")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if state == "done" and remote and remote.get("updatedAt"):
                row = db.execute("SELECT body,revision FROM anime_sync WHERE owner=? AND identity=?",
                                 (self.store.owner, operation["identity"])).fetchone()
                if row and row["revision"] != operation["revision"]:
                    body = json.loads(row["body"])
                    if body.get("expected") == operation["body"].get("expected"):
                        body["expected"] = {key: remote.get(key) for key in ("progress", "status", "updatedAt")}
                        db.execute("UPDATE anime_sync SET body=? WHERE owner=? AND identity=? AND revision=?",
                                   (self.store._encode(body), self.store.owner, operation["identity"], row["revision"]))
            db.execute("UPDATE anime_sync SET state=?,error=? WHERE owner=? AND identity=? AND revision=?",
                       (state, error[:500], self.store.owner, operation["identity"], operation["revision"]))

    def retry(self, operation):
        # Never persist provider exception text: it can contain credentials or a request.
        with self.store.connect() as db:
            db.execute("""UPDATE anime_sync SET attempts=attempts+1,
                retry_at=?+min(3600,30*(1 << min(attempts,7))),error='AniList unavailable; retry queued.'
                WHERE owner=? AND identity=? AND revision=? AND state='pending'""",
                (time.time(), self.store.owner, operation["identity"], operation["revision"]))

    def cancel(self, identity, expected=None):
        with self.store.connect() as db:
            result = db.execute("""UPDATE anime_sync SET state='cancelled',revision=revision+1,error=''
                WHERE owner=? AND identity=?""" + (" AND revision=?" if expected is not None else ""),
                (self.store.owner, identity, expected) if expected is not None else (self.store.owner, identity))
            if expected is not None and not result.rowcount:
                raise RevisionConflict("This pending update changed. Reload before cancelling.")
