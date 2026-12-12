"""Independent private scene records; saving/restoring never changes progress."""
import json
import math
import time
import uuid
from .media import MediaKey, unit_label
from .urls import safe_source_url


def validate_bookmark(value):
    media = MediaKey.parse(value.get("media", ""))
    if "volume" in value or "page" in value:
        raise ValueError("Legacy bookmark positions require archival")
    result = {"media": media.key, "unit": unit_label(value.get("unit", ""))}
    for field, maximum in (("title", 300), ("note", 20000), ("url", 2000)):
        text = value.get(field, "")
        if not isinstance(text, str) or len(text) > maximum:
            raise ValueError(f"Invalid bookmark {field}")
        result[field] = text.strip()
    if result["url"] and not safe_source_url(result["url"]):
        raise ValueError("Bookmark needs an HTTP(S) source URL without credentials")
    timestamp = value.get("timestamp")
    if timestamp is not None and (media.kind.value != "ANIME" or type(timestamp) not in (float, int)
                                  or not math.isfinite(timestamp) or not 0 <= timestamp <= 86400):
        raise ValueError("Invalid anime playback timestamp")
    result["timestamp"] = timestamp
    tags = value.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 20 or any(not isinstance(t, str) or len(t) > 60 for t in tags):
        raise ValueError("Use up to 20 short tags")
    result["tags"] = list(dict.fromkeys(t.strip() for t in tags if t.strip()))
    result["spoiler"] = value.get("spoiler", True) is True
    return result


class Bookmarks:
    def __init__(self, store):
        self.store = store
        self.migrate_journal_timestamps()

    def migrate_journal_timestamps(self):
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM documents WHERE owner=? AND collection='workspace' AND identity='bookmark_migration'",
                          (self.store.owner,)).fetchone():
                return
            rows = db.execute("SELECT identity,updated,body FROM documents WHERE owner=? AND collection='journal'",
                              (self.store.owner,)).fetchall()
            for row in rows:
                body = json.loads(row["body"])
                if body.get("bookmark") is None:
                    continue
                try:
                    media = MediaKey.parse(body["media"])
                    value = validate_bookmark({"media": media.key, "unit": body.get("unit", ""),
                        "title": f"Title #{media.anilist_id}", "timestamp": body["bookmark"],
                        "note": body.get("note", ""), "tags": body.get("tags", []), "spoiler": body.get("spoiler", True)})
                except (ValueError, KeyError):
                    continue
                value.update(created=row["updated"], migrated_from_journal=row["identity"])
                identity = uuid.uuid5(uuid.NAMESPACE_URL, self.store.owner+":"+row["identity"]).hex
                db.execute("INSERT OR IGNORE INTO documents VALUES(?, 'bookmarks', ?, 1, ?, ?)",
                           (self.store.owner, identity, row["updated"], self.store._encode(value)))
            db.execute("INSERT INTO documents VALUES(?, 'workspace', 'bookmark_migration', 1, ?, ?)",
                       (self.store.owner, time.time(), '{"version":1}'))

    def save(self, value, identity=None, expected=0):
        identity = identity or uuid.uuid4().hex
        if len(identity) != 32 or any(c not in "0123456789abcdef" for c in identity):
            raise ValueError("Invalid bookmark identity")
        body = validate_bookmark(value)
        old = self.store.get("bookmarks", identity)
        body["created"] = old["body"]["created"] if old else time.time()
        revision = self.store.put("bookmarks", identity, body, expected=expected)
        return {"identity": identity, "revision": revision, "body": body}

    def records(self, media="", query="", limit=200):
        clauses, params = ["owner=?", "collection='bookmarks'",
                           "json_extract(body,'$.media') LIKE 'anilist:ANIME:%'"], [self.store.owner]
        if media:
            clauses.append("json_extract(body,'$.media')=?"); params.append(MediaKey.parse(media).key)
        # Search title/unit/tags, never private spoiler note bodies.
        if query:
            clauses.append("instr(casefold(json_extract(body,'$.title')||' '||json_extract(body,'$.unit')||' '||json_extract(body,'$.tags')),?)>0")
            params.append(query.casefold())
        with self.store.connect() as db:
            db.create_function("casefold", 1, lambda text: text.casefold() if isinstance(text, str) else "")
            rows = db.execute("SELECT identity,revision,body FROM documents WHERE "+" AND ".join(clauses)+
                              " ORDER BY updated DESC,identity LIMIT ?", (*params, min(500, max(1, limit)))).fetchall()
        return [dict(row, body=json.loads(row["body"])) for row in rows]
