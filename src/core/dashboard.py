"""Validated account layouts; no UI objects or network work in hidden sections."""
from .private_store import account_key

SECTIONS = {
    "hero": "Now Playing", "watching": "Continue Watching", "reading": "Continue Reading",
    "queue": "Smart Queue", "upcoming": "Upcoming Episodes", "chapters": "Upcoming Chapters",
    "recommendations": "Personalized Recommendations", "activity": "Recent Activity",
    "collections": "Pinned Collections",
    "statistics": "Watching & Reading Statistics", "backlog": "Backlog Suggestions",
    "journals": "Recent Journals", "bookmarks": "Scene Bookmarks", "trending": "Currently Trending",
    "shortcuts": "Shortcuts",
}
PRESETS = {
    "balanced": ["hero", "watching", "reading", "queue", "upcoming", "collections", "shortcuts"],
    "watching-focused": ["hero", "watching", "queue", "upcoming", "statistics"],
    "reading-focused": ["reading", "queue", "chapters", "journals", "collections", "statistics"],
    "discovery-focused": ["recommendations", "trending", "backlog", "collections", "shortcuts"],
    "minimal": ["hero", "queue"],
}


def preset(name="balanced"):
    if name not in PRESETS:
        raise ValueError("Unknown dashboard preset")
    shown = PRESETS[name]
    return {"order": list(dict.fromkeys([*shown, *SECTIONS])), "hidden": [k for k in SECTIONS if k not in shown],
            "pinned": [], "sizes": {}, "densities": {}}


def validate_layout(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid dashboard layout")
    result = {}
    for field in ("order", "hidden", "pinned"):
        rows = value.get(field, [])
        if isinstance(rows, list):
            rows = [key for key in rows if key != "guides"]
        if not isinstance(rows, list) or len(rows) > 100 or any(key not in SECTIONS for key in rows):
            raise ValueError("Invalid dashboard sections")
        result[field] = list(dict.fromkeys(rows))
    result["order"] = list(dict.fromkeys([*result["order"], *SECTIONS]))
    for field, allowed in (("sizes", {"small", "medium", "large"}), ("densities", {"comfortable", "compact"})):
        rows = value.get(field, {})
        if isinstance(rows, dict):
            rows = {key: item for key, item in rows.items() if key != "guides"}
        if not isinstance(rows, dict) or any(key not in SECTIONS or item not in allowed for key, item in rows.items()):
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
            value["order"] = list(dict.fromkeys([*(k for k in cfg.data.dashboard_order if k in SECTIONS), *SECTIONS]))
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
