"""Account-owned bulk changes, optimistic local undo, and durable remote intent."""
import json
import time
import uuid

from .media import MediaKey
from .private_store import RevisionConflict, privacy_atomic
from .organization import number
from ..anime.anilist import AniListConflict, AniListError

STATUSES = {"CURRENT", "REPEATING", "PLANNING", "COMPLETED", "PAUSED", "DROPPED"}
REMOTE_FIELDS = {"status", "score", "remove"}


def local_metadata(value):
    allowed = {"local_tags", "favorite", "priority", "snoozed_until", "excluded"}
    if not isinstance(value, dict) or set(value)-allowed:
        raise ValueError("Invalid local library fields")
    result = dict(value)
    if "local_tags" in result:
        tags = result["local_tags"]
        if not isinstance(tags, list) or len(tags) > 30 or any(not isinstance(t, str) or len(t) > 60 for t in tags):
            raise ValueError("Use up to 30 short local tags")
        result["local_tags"] = sorted(set(t.strip() for t in tags if t.strip()))
    for key in ("favorite", "excluded"):
        if key in result and type(result[key]) is not bool:
            raise ValueError("Invalid local flag")
    if "priority" in result and (type(result["priority"]) is not int or not 0 <= result["priority"] <= 5):
        raise ValueError("Priority must be between 0 and 5")
    if "snoozed_until" in result and (number(result["snoozed_until"]) is None or result["snoozed_until"] < 0):
        raise ValueError("Invalid snooze date")
    return result


def remote_fields(value):
    if not isinstance(value, dict) or not value or set(value)-REMOTE_FIELDS:
        raise ValueError("Invalid library changes")
    if "status" in value and value["status"] not in STATUSES:
        raise ValueError("Invalid library status")
    if "score" in value and (type(value["score"]) is not int or number(value["score"]) is None
                             or not 0 <= value["score"] <= 100):
        raise ValueError("Use an AniList score between 0 and 100")
    if "remove" in value and (value != {"remove": True}):
        raise ValueError("Removal cannot be combined with other edits")
    return dict(value)


def remote_snapshot(entry):
    return {"progress": int(entry.get("progress") or 0),
            "status": entry.get("list_status") or entry.get("status"),
            "score": entry.get("score") or 0,
            "updatedAt": entry.get("remote_updated") or entry.get("updated_at") or 0}


class LibraryEditor:
    def __init__(self, store, account):
        self.store, self.account = store, account

    def local_batch(self, keys, changes):
        changes = local_metadata(changes)
        keys = list(dict.fromkeys(MediaKey.parse(key).key for key in keys))
        if not 1 <= len(keys) <= 10000:
            raise ValueError("Select between one and 10,000 titles")
        undo = []
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for key in keys:
                row = db.execute("SELECT * FROM documents WHERE owner=? AND collection='library_meta' AND identity=?",
                                 (self.store.owner, key)).fetchone()
                before = json.loads(row["body"]) if row else {}
                revision = row["revision"]+1 if row else 1
                body = dict(before, **changes)
                db.execute("INSERT OR REPLACE INTO documents VALUES(?,'library_meta',?,?,?,?)",
                           (self.store.owner, key, revision, time.time(), self.store._encode(body)))
                undo.append({"identity": key, "expected": revision, "before": before})
            identity = uuid.uuid4().hex
            parts = [undo[index:index+100] for index in range(0, len(undo), 100)]
            for index, entries in enumerate(parts):
                db.execute("INSERT INTO documents VALUES(?,'library_undo_parts',?,1,?,?)",
                           (self.store.owner, identity+":"+str(index), time.time(),
                            self.store._encode({"entries": entries})))
            db.execute("INSERT INTO documents VALUES(?,'library_undo',?,1,?,?)",
                       (self.store.owner, identity, time.time(), self.store._encode({"parts": len(parts)})))
        return identity

    def undo_local(self, identity):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body FROM documents WHERE owner=? AND collection='library_undo' AND identity=?",
                             (self.store.owner, identity)).fetchone()
            if not row:
                raise RevisionConflict("This undo has already been used or is unavailable.")
            parts = json.loads(row["body"])["parts"]
            undo = []
            for index in range(parts):
                part = db.execute("SELECT body FROM documents WHERE owner=? AND collection='library_undo_parts' AND identity=?",
                                  (self.store.owner, identity+":"+str(index))).fetchone()
                if not part:
                    raise RevisionConflict("An undo segment is unavailable. Nothing was changed.")
                undo.extend(json.loads(part["body"])["entries"])
            for entry in undo:
                changed = db.execute("""UPDATE documents SET body=?,revision=revision+1,updated=?
                    WHERE owner=? AND collection='library_meta' AND identity=? AND revision=?""",
                    (self.store._encode(entry["before"]), time.time(), self.store.owner, entry["identity"], entry["expected"]))
                if not changed.rowcount:
                    raise RevisionConflict("A selected title changed since the batch. Nothing was undone.")
            db.execute("DELETE FROM documents WHERE owner=? AND collection='library_undo' AND identity=?",
                       (self.store.owner, identity))
            for index in range(parts):
                db.execute("DELETE FROM documents WHERE owner=? AND collection='library_undo_parts' AND identity=?",
                           (self.store.owner, identity+":"+str(index)))

    def stage(self, entries, changes, confirmed_removal=False):
        changes = remote_fields(changes)
        if not self.account or changes.get("remove") and not confirmed_removal:
            raise ValueError("Select an account and explicitly confirm removals")
        batch = uuid.uuid4().hex
        prepared = {}
        for entry in entries:
            key = MediaKey(entry.get("media_type", "ANIME"), int(entry["anilist_id"])).key
            expected = remote_snapshot(entry)
            if not expected["updatedAt"]:
                raise ValueError("Refresh AniList before bulk editing: a remote revision is missing.")
            prepared["library:"+key] = {"media": key, "changes": changes, "expected": expected,
                                       "title": str(entry.get("title") or "")[:300],
                                       "local_revision": entry.get("revision"),
                                       "batch": batch, "state": "pending", "created": time.time()}
        self._stage_prepared(prepared)
        return batch

    @privacy_atomic
    def _stage_prepared(self, prepared):
        if not self.store.allowed("sync"):
            raise ValueError("Incognito pauses library synchronization.")
        if not 1 <= len(prepared) <= 10000:
            raise ValueError("Select between one and 10,000 titles")
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for identity, body in prepared.items():
                if db.execute("SELECT 1 FROM outbox WHERE owner=? AND identity=?", (self.store.owner, identity)).fetchone():
                    raise RevisionConflict("One of these titles already has a pending change. Review it first.")
                row = db.execute("SELECT revision FROM documents WHERE owner=? AND collection='library_edits' AND identity=?",
                                 (self.store.owner, identity)).fetchone()
                revision = row["revision"]+1 if row else 1
                encoded = self.store._encode(body)
                db.execute("INSERT OR REPLACE INTO documents VALUES(?,'library_edits',?,?,?,?)",
                           (self.store.owner, identity, revision, time.time(), encoded))
                db.execute("INSERT INTO outbox(owner,identity,revision,body) VALUES(?,?,?,?)",
                           (self.store.owner, identity, revision, encoded))

    def settle(self, operation, state, remote=None):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            body = dict(operation["body"], state=state)
            if remote is not None:
                body["confirmed"] = remote
                media = MediaKey.parse(body["media"])
                if media.kind.value == "MANGA" and body.get("local_revision") and not remote.get("removed"):
                    row = db.execute("""SELECT body FROM documents WHERE owner=? AND collection='reading'
                        AND identity=? AND revision=?""",
                        (self.store.owner, media.key, body["local_revision"])).fetchone()
                    if row:
                        reading = json.loads(row["body"])
                        reading.update(list_status=remote.get("status"), score=remote.get("score", 0),
                                       progress=remote.get("progress", 0), remote_updated=remote.get("updatedAt", 0))
                        db.execute("""UPDATE documents SET body=?,revision=revision+1 WHERE owner=?
                            AND collection='reading' AND identity=? AND revision=?""",
                            (self.store._encode(reading), self.store.owner, media.key, body["local_revision"]))
            db.execute("""UPDATE documents SET body=? WHERE owner=? AND collection='library_edits'
                AND identity=? AND revision=?""",
                (self.store._encode(body), self.store.owner, operation["identity"], operation["revision"]))
            if state == "conflict":
                db.execute("UPDATE outbox SET retry_at=1e30,error='Review remote changes' WHERE owner=? AND identity=? AND revision=?",
                           (self.store.owner, operation["identity"], operation["revision"]))
            else:
                db.execute("DELETE FROM outbox WHERE owner=? AND identity=? AND revision=?",
                           (self.store.owner, operation["identity"], operation["revision"]))

    def undo_remote(self, row):
        return self.undo_remote_batch([row])

    def undo_remote_batch(self, rows):
        batch, prepared = uuid.uuid4().hex, {}
        for row in rows:
            body = row["body"]
            if body.get("state") != "done" or body["changes"].get("remove") or body.get("confirmed", {}).get("unchanged"):
                raise ValueError("Only confirmed score/status writes support remote Undo.")
            previous, confirmed = body["expected"], body.get("confirmed") or {}
            if not confirmed.get("updatedAt"):
                raise ValueError("The confirmed remote revision is unavailable; refresh before editing.")
            prepared[row["identity"]] = dict(body, changes={key: previous[key] for key in body["changes"]},
                expected={key: confirmed.get(key) for key in ("progress", "status", "score", "updatedAt")},
                state="pending", batch=batch, created=time.time(), local_revision=None)
        self._stage_prepared(prepared)
        return batch

    def sync(self, client, current=lambda: True, wait=lambda seconds: False, limit=20):
        lease = self.store.acquire_sync()
        if not lease:
            return {"done": [], "conflicts": 0, "failed": 0}
        result = {"done": [], "conflicts": 0, "failed": 0}
        try:
            for index, operation in enumerate(self.store.pending(prefix="library:")[:limit]):
                if index and wait(3) or not current():
                    break
                valid = lambda: current() and self.store.sync_current(lease, operation["identity"], operation["revision"])
                if not valid():
                    continue
                try:
                    remote = mutate(client, operation["body"], self.account, valid)
                    self.settle(operation, "done", remote)
                    result["done"].append(dict(operation["body"], confirmed=remote))
                except AniListConflict:
                    self.settle(operation, "conflict")
                    result["conflicts"] += 1
                except Exception:
                    self.store.retry(operation["identity"], operation["revision"], "AniList unavailable; retry queued.")
                    result["failed"] += 1
        finally:
            self.store.release_sync(lease)
        return result


def mutate(client, operation, account, current=lambda: True):
    media = MediaKey.parse(operation["media"])
    changes = remote_fields(operation["changes"])
    viewer = client.fetch_viewer()
    if viewer["name"].casefold() != account.casefold():
        raise AniListConflict("Connected account does not own this update")
    data = client._query("""query($id:Int,$type:MediaType){Media(id:$id,type:$type){
        mediaListEntry{id progress progressVolumes status score(format:POINT_100) updatedAt}}}""",
        {"id": media.anilist_id, "type": media.kind.value})
    raw = (data.get("Media") or {}).get("mediaListEntry")
    remote = raw or {}
    expected = operation["expected"]
    if changes.get("remove") and not raw:
        return {"removed": True}
    # Idempotent retry after a lost response: no mutation if all desired fields already match.
    if not changes.get("remove") and all(remote.get(k) == v for k, v in changes.items()):
        return dict(remote, unchanged=True)
    if any(remote.get(key) != value for key, value in expected.items()):
        raise AniListConflict("Library entry changed since this batch was prepared")
    if not current():
        raise AniListError("Account or pending change changed; deferred")
    if changes.get("remove"):
        result = client._query("mutation($id:Int){DeleteMediaListEntry(id:$id){deleted}}", {"id": remote["id"]})
        if not (result.get("DeleteMediaListEntry") or {}).get("deleted"):
            raise AniListError("AniList did not confirm removal")
        return {"removed": True}
    variables = {"mediaId": media.anilist_id}
    declarations, args = ["$mediaId:Int"], ["mediaId:$mediaId"]
    for key, value in changes.items():
        name, kind = ("scoreRaw", "Int") if key == "score" else ("status", "MediaListStatus")
        variables[name] = int(value) if key == "score" else value
        declarations.append(f"${name}:{kind}"); args.append(f"{name}:${name}")
    query = "mutation("+",".join(declarations)+"){SaveMediaListEntry("+",".join(args)+"){"
    query += "id progress progressVolumes status score(format:POINT_100) updatedAt}}"
    saved = client._query(query, variables).get("SaveMediaListEntry") or {}
    if any(saved.get(key) != value for key, value in changes.items()):
        raise AniListError("AniList did not confirm the library change")
    return saved
