"""Allowlisted, query-free snapshots for local inspection and portable fixtures."""
import copy
from urllib.parse import urlunsplit

from .runtime import MAX_CONTEXT, MAX_TEXT, finite, safe_url
from .validation import ValidationError, canonical


def snapshot(runtime, context):
    """Project a browser report onto this runtime's declared collection plan."""
    try:
        if not isinstance(context, dict) or len(canonical(context)) > MAX_CONTEXT:
            raise ValueError()
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValidationError("Invalid or oversized snapshot") from exc
    url = safe_url(context.get("url"), runtime.domains)
    if not url:
        raise ValidationError("Snapshot URL is outside this extension's domains")
    clean = {"url": urlunsplit((url.scheme, url.netloc, url.path, "", "")),
             "title": context.get("title", "")[:MAX_TEXT] if isinstance(context.get("title", ""), str) else "",
             "selectors": {}, "metadata": {}, "players": []}
    plan = runtime.collection_plan()
    raw_selectors = context.get("selectors", {})
    if isinstance(raw_selectors, dict):
        for selector, attributes in plan["selectors"].items():
            rows = raw_selectors.get(selector)
            if not isinstance(rows, list):
                continue
            selected = []
            for row in rows[:8]:
                if not isinstance(row, dict):
                    continue
                text = row.get("text")
                source = row.get("attributes", {})
                selected.append({
                    "text": text[:MAX_TEXT] if "text" in attributes and isinstance(text, str) else "",
                    "attributes": {key: source[key][:MAX_TEXT] for key in attributes if key != "text"
                                   and isinstance(source, dict) and isinstance(source.get(key), str)}})
            clean["selectors"][selector] = selected
    for path in plan["metadata_paths"]:
        value = context.get("metadata", {})
        parts = path.split(".")
        for part in parts:
            value = value.get(part) if isinstance(value, dict) else None
        if type(value) not in (str, int, float):
            continue
        target = clean["metadata"]
        for part in parts[:-1]:
            if part in target and not isinstance(target[part], dict):
                break
            target = target.setdefault(part, {})
        else:
            target[parts[-1]] = str(value)[:MAX_TEXT]
    players = context.get("players", [])
    allowed = {url.hostname, *plan["embedded_domains"]}
    if plan["players"] and isinstance(players, list):
        for player in players[:16]:
            if not isinstance(player, dict):
                continue
            frame = safe_url(player.get("frame_url", context["url"]), allowed)
            if (not frame or not finite(player.get("position")) or not finite(player.get("duration"), .001)
                    or player["position"] > player["duration"] or type(player.get("paused")) is not bool
                    or not finite(player.get("rate", 1), .1, 16)):
                continue
            clean["players"].append({
                "id": str(player.get("id", ""))[:100],
                "frame_url": urlunsplit((frame.scheme, frame.netloc, frame.path, "", "")),
                "position": player["position"], "duration": player["duration"], "paused": player["paused"],
                "rate": player.get("rate", 1), "ended": player.get("ended") is True,
                "seeking": player.get("seeking") is True})
    return clean


def fixture(runtime, context):
    """Expectations describe the redacted snapshot, not an unrecorded live page."""
    clean = snapshot(runtime, context)
    return {"schema": 2, "context": clean, "settings": copy.deepcopy(runtime.settings),
            "expected": runtime.evaluate(clean)}
