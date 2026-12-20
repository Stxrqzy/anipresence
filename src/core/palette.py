"""Account-local command history and bounded, privacy-conscious workspace search."""
from .media import MediaKey

SCOPES = ("anime", "queue", "settings", "collections")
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
    queue = store.list("queue", 500)
    media = {MediaKey(e.get("media_type") or "ANIME", e["anilist_id"]).key: e
             for e in anime if e.get("anilist_id") and e.get("media_type", "ANIME") == "ANIME"} if queue else {}
    rows = []
    for record in queue:
        body = record["body"]
        try:
            key = MediaKey.parse(body.get("media") or body.get("media_key"))
        except (ValueError, TypeError, AttributeError):
            continue
        entry = media.get(key.key) or {"anilist_id": key.anilist_id, "media_type": key.kind.value,
                                       "title": body.get("title") or f"Title #{key.anilist_id}"}
        rows.append(dict(entry, search_scope="queue", search_source="Queue · "+(body.get("unit") or "Whole title"),
                         workspace_kind="queue", workspace_id=record["identity"], unit=body.get("unit", "")))
    for record in store.list("collections", 500):
        body = record["body"]
        rows.append({"title": body.get("name") or body.get("title"), "search_source": "Collections",
                     "search_scope": "collections", "workspace_kind": "collections", "workspace_id": record["identity"]})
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


def recent_searches(store):
    body = (store.get("workspace", "recent-searches") or {}).get("body", {})
    return [s for s in body.get("terms", []) if isinstance(s, str) and 0 < len(s) <= 100][:6]


def remember_search(store, query):
    """Only save completed anime searches. Empty input explicitly clears history."""
    terms = ([query] + [s for s in recent_searches(store) if s.casefold() != query.casefold()]
             if query else [])
    store.put("workspace", "recent-searches", {"terms": terms[:6]})
