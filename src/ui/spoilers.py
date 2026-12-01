"""Presentation adapter; progress lookup is cached instead of scanning per paint."""
from ..core.spoilers import SpoilerPolicy


def policy(owner):
    return SpoilerPolicy(owner.cfg.data, owner.controller.active_anilist_account)


def reference(owner, entry):
    if entry.get("media_type") == "MANGA":
        return entry
    library = owner._library_modern.entries
    stamp = (owner.controller._account_generation, id(library), owner.controller.watchlog.revision)
    if getattr(owner, "_spoiler_reference_stamp", None) != stamp:
        owner._spoiler_reference_stamp = stamp
        owner._spoiler_references = {e["anilist_id"]: e for e in library if e.get("anilist_id")}
    saved = owner._spoiler_references.get(entry.get("anilist_id")) or {}
    return dict(entry, **{key: saved[key] for key in ("progress", "status") if key in saved})


def present(owner, entry, *, revealed=False):
    safe = policy(owner).sanitize(reference(owner, entry), revealed=revealed)
    return safe
