"""Build shared local workspace snapshots for Home and organization views."""
from .organization import Organization, library_snapshot, generate_queue, backlog


def build_workspace(store, anime, history=(), *, hide_adult=True, corrections=None, sections=None):
    supported = {"queue", "backlog", "collections"}
    sections = supported if sections is None else supported.intersection(sections)
    if not sections:
        return {"entries": []}
    service = Organization(store)
    entries = library_snapshot(anime, service.mapping("library_meta"))
    entries = [e for e in entries if not (hide_adult and e.get("is_adult"))]
    result = {"entries": entries, "rules": service.rules()}
    if "backlog" in sections:
        result["backlog"] = backlog(entries, inactive_days=result["rules"]["inactive_days"])
    if "queue" in sections:
        rules = result["rules"]
        manual = list(service.mapping("queue").values())
        result["queue"] = generate_queue(entries, history, manual, rules, service.mapping("queue_controls"),
                                         corrections=corrections, backlog_rows=result.get("backlog"))
        if hide_adult:
            result["queue"] = [e for e in result["queue"] if not e.get("is_adult")]
    if "collections" in sections:
        result["collections"] = service.documents("collections")
    return result
