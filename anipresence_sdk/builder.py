"""No-code edits produce ordinary SDK 1 rules, never a second execution format."""
from .validation import ValidationError, validate

FIELDS = {"title": "Anime title", "episode": "Episode", "episode_title": "Episode title",
          "anilist_id": "AniList ID", "players": "Video player"}
READS = ("text", "data-episode-number", "data-anime-title", "aria-label", "title", "content", "datetime")
CLEANUP = {
    "Keep label": [],
    "First number (incl. decimals)": [{"op": "regex", "pattern": r"[0-9]+(?:\.[0-9]+)?"}],
    "Before “Episode”": [{"op": "regex", "pattern": r"(?i)^(.+?)\s+episode\b", "group": 1}],
    "After “Episode”": [{"op": "regex", "pattern": r"(?i)\bepisode\s*[:#-]?\s*([0-9]+(?:\.[0-9]+)?)", "group": 1}],
}


def map_pick(manifest, rules, pick, cleanup="Keep label"):
    """Add a first choice without losing hand-written fallbacks or widening access."""
    _, draft = validate(manifest, rules)
    field, key = pick["field"], pick["selector"]
    if field not in FIELDS or cleanup not in CLEANUP or pick["matches"] != 1:
        raise ValidationError("Pick a unique element for one supported field.")
    if field == "players":
        # Player selectors form a union, not ordered fallbacks. Leaving a broad
        # 'video' fallback would silently allow another player to win.
        draft["players"] = [key]
    else:
        rule = {"source": "selector", "key": key}
        if pick["attribute"] != "text":
            rule["attribute"] = pick["attribute"]
        if CLEANUP[cleanup]:
            rule["transforms"] = CLEANUP[cleanup]
        draft[field] = [rule] + [row for row in draft.get(field, []) if row != rule]
    return validate(manifest, draft)[1]


def preview(runtime, context, samples):
    """Overlay only the selected sample for rules not in the installed plan.

    A clicked sample is a single observation, not a standing DOM permission.
    Player picks narrow existing authorized reports; no fabricated clock.
    """
    from .snapshots import snapshot
    clean = snapshot(runtime, context)
    plan = runtime.collection_plan()
    for sample in samples:
        key = sample["selector"]
        if sample["field"] == "players":
            if plan["players"] == [key]:
                clean["players"] = [row for row in clean["players"] if row["id"] == sample["player_id"]]
            continue
        attribute = sample["attribute"]
        if attribute not in plan["selectors"].get(key, []):
            continue
        rows = clean["selectors"].setdefault(key, [])
        if not rows:
            rows.append({"text": "", "attributes": {}})
        if attribute == "text":
            rows[0]["text"] = sample["text"]
        else:
            rows[0]["attributes"][attribute] = sample["text"]
    report = runtime.explain(clean)
    if not report["result"] and clean["players"]:
        # A beginner may select the player before mapping the title. Show the
        # authorized clock separately; do not turn a no-match into a detection.
        from urllib.parse import urlsplit
        report["available_player"] = runtime._player(clean, urlsplit(clean["url"]).hostname)
    return report
