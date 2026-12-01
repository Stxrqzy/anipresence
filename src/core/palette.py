"""Account-local command history and bounded, privacy-conscious workspace search."""
from .media import MediaKey
from .organization import Organization

SCOPES = {"anime", "reading", "queue", "collections", "journals", "bookmarks", "settings"}
SETTINGS = [
    ("account", "AniList accounts and synchronization"),
    ("diagnostics", "Browser extension and detection diagnostics"),
    ("notifications", "Notifications and quiet hours"),
    ("dashboard", "Home sections, presets and layout"),
    ("sidebar", "Sidebar visibility"),
    ("tv", "TV and keyboard accessibility"),
]


def parse_query(query):
    query = query.strip()
    first, _, rest = query.partition(" ")
    if first.startswith("@") and first[1:].casefold() in SCOPES:
        return first[1:].casefold(), rest.strip()
    return "", query


def workspace_entries(store, anime=(), hide_adult=True):
    from .bookmarks import Bookmarks
    Bookmarks(store)
    service = Organization(store)
    reading = list(service.mapping("reading").values())
    media = {MediaKey(e.get("media_type") or "ANIME", e["anilist_id"]).key: e
             for e in [*anime, *[dict(e, media_type="MANGA") for e in reading]] if e.get("anilist_id")}
    rows = [dict(e, media_type="MANGA", search_source="Reading", search_scope="reading") for e in reading]
    for collection in ("queue", "collections", "journal", "bookmarks"):
        for record in store.list(collection, 500):
            body = record["body"]
            if collection in {"queue", "journal", "bookmarks"}:
                reference = body.get("media") or body.get("media_key")
                try:
                    key = MediaKey.parse(reference)
                except (ValueError, TypeError):
                    continue
                entry = media.get(key.key) or {"anilist_id": key.anilist_id, "media_type": key.kind.value,
                                             "title": body.get("title") or f"Title #{key.anilist_id}"}
                scope = "journals" if collection == "journal" else collection
                rows.append(dict(entry, search_scope=scope, search_source=scope.title()+" · "+(body.get("unit") or "Whole title"),
                                 workspace_kind=scope, workspace_id=record["identity"], unit=body.get("unit", "")))
            else:
                rows.append({"title": body.get("name") or body.get("title"), "search_source": collection.title(),
                             "search_scope": collection, "workspace_kind": collection, "workspace_id": record["identity"]})
    rows.extend({"title": title, "search_scope": "settings", "search_source": "Settings", "command": key}
                for key, title in SETTINGS)
    return [row for row in rows if not (hide_adult and row.get("is_adult"))]


def recent_commands(store):
    return (store.get("workspace", "palette") or {}).get("body", {}).get("commands", [])[:12]


def remember_command(store, command):
    old = store.get("workspace", "palette")
    recent = (old or {}).get("body", {}).get("commands", [])
    store.put("workspace", "palette", {"commands": list(dict.fromkeys([command, *recent]))[:12]},
              expected=old["revision"] if old else 0)
