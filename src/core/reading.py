"""Private reading library and durable, explicit AniList sync."""
import time
import hashlib
from urllib.parse import urlsplit

from .media import MediaKey, ReadingPosition
from .private_store import PrivateStore
from ..anime.reading import ReadingClient, STATUSES


def safe_reading_url(url):
    try:
        parsed = urlsplit(url)
        return (parsed.scheme in {"http", "https"} and bool(parsed.hostname)
                and not parsed.username and not parsed.password and len(url) <= 2000)
    except (TypeError, ValueError):
        return False


class ReadingLibrary:
    def __init__(self, path, account):
        self.store = PrivateStore(path, account)
        self.account = account

    def entries(self, limit=200, offset=0):
        return [dict(row["body"], revision=row["revision"])
                for row in self.store.list("reading", limit, offset)]

    def all_entries(self):
        """Read a consistent snapshot in bounded batches, including libraries over 500 titles."""
        import json
        with self.store.connect() as db:
            cursor = db.execute("SELECT body,revision FROM documents WHERE owner=? AND collection='reading' ORDER BY identity",
                                (self.store.owner,))
            while rows := cursor.fetchmany(200):
                for row in rows:
                    yield dict(json.loads(row["body"]), revision=row["revision"])

    def page(self, query="", status="", hide_adult=True, page=1, size=200):
        """Filter the complete local library before pagination, without loading it into Qt."""
        import json
        if status not in {"", "queue", "continue", *STATUSES}:
            raise ValueError("Unknown reading filter")
        size = max(1, min(200, int(size))); offset = (max(1, int(page))-1)*size
        clauses = ["owner=?", "collection='reading'"]
        params = [self.store.owner]
        if hide_adult:
            clauses.append("coalesce(json_extract(body,'$.is_adult'),0)=0")
        if status == "queue":
            clauses.append("json_extract(body,'$.queued')=1")
        elif status == "continue":
            clauses.append("json_extract(body,'$.list_status') IN ('CURRENT','REPEATING')")
        elif status:
            clauses.append("json_extract(body,'$.list_status')=?"); params.append(status)
        if query.strip():
            pattern = "%"+query.strip().casefold().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")+"%"
            clauses.append("""(casefold(json_extract(body,'$.title')) LIKE ? ESCAPE '\\'
                OR EXISTS (SELECT 1 FROM json_each(json_extract(body,'$.aliases'))
                           WHERE casefold(value) LIKE ? ESCAPE '\\'))""")
            params.extend([pattern, pattern])
        with self.store.connect() as db:
            db.create_function("casefold", 1, lambda value: value.casefold() if isinstance(value, str) else "", deterministic=True)
            rows = db.execute("SELECT body,revision FROM documents WHERE "+" AND ".join(clauses)
                              +" ORDER BY updated DESC,identity LIMIT ? OFFSET ?", (*params, size+1, offset)).fetchall()
        return {"entries": [dict(json.loads(row["body"]), revision=row["revision"]) for row in rows[:size]],
                "more": len(rows) > size}

    def save(self, entry, chapter="", volume="", status="CURRENT", note="", url="", queued=False,
              sync=False, expected=None):
        from .privacy import blocked
        if blocked(self.store.path, self.account, "history"):
            raise ValueError("Incognito prevents saving reading activity.")
        key = MediaKey("MANGA", entry["anilist_id"])
        position = ReadingPosition(chapter, volume)
        if status not in STATUSES or len(note) > 20000 or (url and not safe_reading_url(url)):
            raise ValueError("Invalid reading status, note or destination URL")
        previous = self.store.get("reading", key.key)
        body = dict(previous["body"] if previous else entry)
        body.pop("revision", None)
        body.update(media_type="MANGA", chapter=position.chapter, volume=position.volume, list_status=status,
                    note=note, url=url, queued=bool(queued), local_updated=time.time())
        intent = None
        if sync:
            if not self.account:
                raise ValueError("Select an AniList account before enabling reading sync")
            intent = {"status": status, "expected": {
                "progress": body.get("progress", 0), "progressVolumes": body.get("progress_volumes", 0),
                "updatedAt": body.get("remote_updated", 0)}}
            for field, label in (("progress", position.chapter), ("progressVolumes", position.volume)):
                integer = ReadingPosition.integer_progress(label)
                if integer is not None:
                    intent[field] = integer
        return self.store.put("reading", key.key, body, expected=expected, enqueue=intent, cancel_pending=not sync)

    def import_page(self, entries, current=lambda: True):
        for entry in entries:
            if not current():
                return
            key = MediaKey("MANGA", entry["anilist_id"]).key
            old = self.store.get("reading", key)
            body = dict(entry)
            if old:
                for field in ("chapter", "volume", "note", "url", "queued", "local_updated"):
                    if field in old["body"]:
                        body[field] = old["body"][field]
                if self.store.has_pending(key):
                    # The existing outbox retains its original preflight snapshot.
                    # A later explicit save can use this freshly observed server baseline.
                    body["list_status"] = old["body"].get("list_status", body.get("list_status"))
            else:
                body.update(chapter=str(entry.get("progress") or ""), volume=str(entry.get("progress_volumes") or ""))
            self.store.put("reading", key, body, expected=old["revision"] if old else 0)

    def complete(self, identity, chapter, volume="", repeat_id=None):
        """Explicit completion is not elapsed time or an inferred cumulative-progress event."""
        if not self.store.allowed("history") and not self.store.allowed("statistics"):
            raise ValueError("Incognito excludes completion records.")
        key, position = MediaKey("MANGA", identity), ReadingPosition(chapter, volume)
        if not position.chapter:
            raise ValueError("Enter the chapter or special identifier you finished")
        import json
        digest = hashlib.sha256(json.dumps([key.key, position.chapter, position.volume]).encode()).hexdigest()
        session = "reread:"+repeat_id if repeat_id else "completed:"+digest
        if repeat_id and not self.store.completed_position(key, position):
            raise ValueError("Confirm the first reading before recording a reread")
        now = time.time()
        self.store.record_session(session, key, position, now, now, 0, completed=True, provenance="manual")

    def sync(self, token, current=lambda: True):
        from .privacy import blocked
        if blocked(self.store.path, self.account, "sync"):
            return {"synced": 0, "errors": ["Incognito pauses reading synchronization."]}
        if not token or not self.account or not current():
            return {"synced": 0, "errors": []}
        lease = self.store.acquire_sync()
        if not lease:
            return {"synced": 0, "errors": [], "busy": True}
        client = None
        synced, errors = 0, []
        try:
            client = ReadingClient(access_token=token)
            for operation in self.store.pending(prefix="anilist:MANGA:"):
                if not current():
                    break
                key = MediaKey.parse(operation["identity"])
                try:
                    valid = lambda: current() and self.store.sync_current(lease, key.key, operation["revision"])
                    if not valid():
                        continue
                    result = client.sync_reading(key.anilist_id, operation["body"], self.account, valid)
                    self.store.finish_reading_sync(operation, result)
                    synced += 1
                except Exception as exc:
                    self.store.retry(key.key, operation["revision"], str(exc))
                    errors.append(str(exc))
        finally:
            if client:
                client._session.close()
            self.store.release_sync(lease)
        return {"synced": synced, "errors": errors}
