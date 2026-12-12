"""Build shared local workspace snapshots for Home and organization views."""
from .organization import Organization, library_snapshot, generate_queue, backlog, normalize, is_anime_entry


def build_workspace(store, anime, history=(), *, hide_adult=True, corrections=None, saved_orders=None,
                    sections=None):
    sections = set({"queue", "backlog", "collections"} if sections is None else sections)
    service = Organization(store)
    needs_entries = bool(sections & {"queue", "backlog", "collections", "journals", "bookmarks"})
    if not needs_entries:
        return {"entries": []}
    entries = library_snapshot(anime, service.mapping("library_meta"))
    entries = [e for e in entries if not (hide_adult and e.get("is_adult"))]
    result = {"entries": entries, "rules": service.rules()}
    if "backlog" in sections:
        result["backlog"] = backlog(entries, inactive_days=result["rules"]["inactive_days"])
    if "queue" in sections:
        rules = result["rules"]
        manual = list(service.mapping("queue").values())
        known = {e["anilist_id"]: e for e in entries if e["media_type"] == "ANIME"}
        routes = service.mapping("franchise_routes")
        franchise = []
        for root, order in (saved_orders or {}).items():
            cached = {e["anilist_id"]: normalize(e) for e in routes.get(root, {}).get("entries", [])
                      if is_anime_entry(e) and e.get("anilist_id") and not (hide_adult and e.get("is_adult"))}
            franchise.append([known.get(identity) or cached.get(identity) for identity in order])
        result["queue"] = generate_queue(entries, history, manual, rules, service.mapping("queue_controls"),
                                         corrections=corrections, franchise=franchise, backlog_rows=result.get("backlog"))
        if hide_adult:
            result["queue"] = [e for e in result["queue"] if not e.get("is_adult")]
    if "collections" in sections:
        result["collections"] = service.documents("collections")
    return result
