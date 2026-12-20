"""Validated account layouts; no UI objects or network work in hidden sections."""
from .private_store import account_key

SECTIONS = {
    "hero": "Now Playing", "watching": "Continue Watching",
    "queue": "Smart Queue", "upcoming": "Upcoming Episodes",
    "recommendations": "Personalized Recommendations", "activity": "Recent Activity",
    "collections": "Pinned Collections",
    "statistics": "Watching Statistics", "backlog": "Backlog Suggestions",
    "trending": "Currently Trending",
    "shortcuts": "Shortcuts",
}
PRESETS = {
    "balanced": ["hero", "watching", "queue", "upcoming", "collections", "shortcuts"],
    "watching-focused": ["hero", "watching", "queue", "upcoming", "statistics"],
    "discovery-focused": ["recommendations", "trending", "backlog", "collections", "shortcuts"],
    "minimal": ["hero", "queue"],
}


# Keep published schema-1 layout bytes stable. Retired slots never reach the UI.
PORTABLE_SECTIONS = (*list(SECTIONS)[:-2], "journals", "bookmarks", "trending", "shortcuts")


def preset(name="balanced", *, portable=False):
    if name not in PRESETS:
        raise ValueError("Unknown dashboard preset")
    shown = PRESETS[name]
    if name == "balanced" and not portable:
        # Saved layouts and published portable presets keep their exact visibility.
        shown = [*shown[:2], "recommendations", "trending", *shown[2:]]
    sections = PORTABLE_SECTIONS if portable else SECTIONS
    return {"order": list(dict.fromkeys([*shown, *sections])), "hidden": [k for k in sections if k not in shown],
            "pinned": [], "sizes": {}, "densities": {}}


def validate_layout(value, *, portable=False):
    if not isinstance(value, dict):
        raise ValueError("Invalid dashboard layout")
    sections = PORTABLE_SECTIONS if portable else SECTIONS
    retired = {"guides", "reading", "chapters"}
    if not portable:
        retired.update(("journals", "bookmarks"))
    result = {}
    for field in ("order", "hidden", "pinned"):
        rows = value.get(field, [])
        if isinstance(rows, list):
            rows = [key for key in rows if key not in retired]
        if not isinstance(rows, list) or len(rows) > 100 or any(key not in sections for key in rows):
            raise ValueError("Invalid dashboard sections")
        result[field] = list(dict.fromkeys(rows))
    result["order"] = list(dict.fromkeys([*result["order"], *sections]))
    for field, allowed in (("sizes", {"small", "medium", "large"}), ("densities", {"comfortable", "compact"})):
        rows = value.get(field, {})
        if isinstance(rows, dict):
            rows = {key: item for key, item in rows.items() if key not in retired}
        if not isinstance(rows, dict) or any(key not in sections or item not in allowed for key, item in rows.items()):
            raise ValueError("Invalid dashboard display preference")
        result[field] = dict(rows)
    return result


def layout_for(cfg, account):
    layouts = cfg.data.dashboard_layouts
    key = account_key(account)
    if key not in layouts:
        value = preset()
        if not cfg.data.dashboard_migrated:
            # The active account owns the old global layout; other accounts start fresh.
            order = [k for k in cfg.data.dashboard_order if k in SECTIONS]
            # Older global layouts did not opt into catalogue requests. Only
            # enable the new shelves if listed, before appending missing slots.
            value["hidden"].extend(k for k in ("recommendations", "trending") if k not in order)
            value["order"] = list(dict.fromkeys([*order, *SECTIONS]))
            value["hidden"] = list(dict.fromkeys([*(k for k in cfg.data.dashboard_hidden if k in SECTIONS),
                                                *value["hidden"]]))
        layouts = dict(layouts, **{key: value})
        cfg.set(dashboard_layouts=layouts, dashboard_migrated=True)
    return validate_layout(layouts[key])


def save_layout(cfg, account, value):
    value = validate_layout(value)
    layouts = dict(cfg.data.dashboard_layouts, **{account_key(account): value})
    cfg.set(dashboard_layouts=layouts, dashboard_migrated=True,
            dashboard_order=value["order"], dashboard_hidden=value["hidden"])
