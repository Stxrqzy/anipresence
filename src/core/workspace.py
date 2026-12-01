"""Build shared local workspace snapshots for Home and organization views."""
from .organization import Organization, library_snapshot, generate_queue, backlog, normalize


def build_workspace(store, anime, history=(), *, hide_adult=True, corrections=None, saved_orders=None,
                    sections=None):
    sections = set({"queue", "backlog", "collections", "reading"} if sections is None else sections)
    service = Organization(store)
    needs_entries = bool(sections & {"queue", "backlog", "collections", "reading", "journals", "bookmarks"})
    if not needs_entries:
        return {"entries": []}
    # Reading rows are already account-bound by the supplied store. Avoid hashing its owner twice.
    reading = list(service.mapping("reading").values())
    completed = set()
    if "queue" in sections:
        with store.connect() as db:
            completed = set(tuple(row) for row in db.execute("""SELECT DISTINCT media,chapter,volume
                FROM reading_sessions WHERE owner=? AND completed=1""", (store.owner,)))
    for entry in reading:
        entry["chapter_completed"] = (f"anilist:MANGA:{entry['anilist_id']}",
                                      entry.get("chapter", ""), entry.get("volume", "")) in completed
    entries = library_snapshot(anime, reading, service.mapping("library_meta"))
    entries = [e for e in entries if not (hide_adult and e.get("is_adult"))]
    result = {"entries": entries, "rules": service.rules()}
    if "queue" in sections:
        rules = result["rules"]
        manual = list(service.mapping("queue").values())
        for entry in entries:
            if entry.get("queued") and entry["media_type"] == "MANGA":
                unit = entry.get("chapter") or str(int(entry.get("progress") or 0)+1)
                manual.append(dict(entry, unit=unit, queue_id=entry["media_key"]+":"+unit,
                                   minutes=rules["reading_minutes"], time_estimated=True))
        known = {e["anilist_id"]: e for e in entries if e["media_type"] == "ANIME"}
        routes = service.mapping("franchise_routes")
        franchise = []
        for root, order in (saved_orders or {}).items():
            cached = {e["anilist_id"]: normalize(e) for e in routes.get(root, {}).get("entries", [])
                      if e.get("anilist_id") and not (hide_adult and e.get("is_adult"))}
            franchise.append([known.get(identity) or cached.get(identity) for identity in order])
        result["queue"] = generate_queue(entries, history, manual, rules, service.mapping("queue_controls"),
                                         corrections=corrections, franchise=franchise)
        if hide_adult:
            result["queue"] = [e for e in result["queue"] if not e.get("is_adult")]
    if "backlog" in sections:
        result["backlog"] = backlog(entries, inactive_days=result["rules"]["inactive_days"])
    if "collections" in sections:
        result["collections"] = service.documents("collections")
    return result
