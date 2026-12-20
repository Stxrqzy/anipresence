"""Frozen schema-1 validation that does not import live reading services/models."""
import json
import math
import re

from .models_v1 import MediaKey, ReadingPosition
from ..urls import safe_source_url

SECTIONS = {"hero", "watching", "reading", "queue", "upcoming", "chapters", "recommendations",
            "activity", "collections", "statistics", "backlog", "journals", "bookmarks", "trending", "shortcuts"}
FIELDS = {
    "media_type": "text", "status": "text", "genres": "list", "tags": "list",
    "season_year": "number", "season": "text", "studios": "list", "creators": "list",
    "score": "number", "mean_score": "number", "total": "number", "completion": "number",
    "last_activity": "number", "media_status": "text", "favorite": "bool",
    "remaining_minutes": "number", "local_tags": "list", "priority": "number",
}
OPERATORS = {"eq", "ne", "contains", "lt", "lte", "gt", "gte", "exists"}


def validate_arc_correction(identity, document):
    """Retain private corrections in backups without loading a metadata provider."""
    if not isinstance(document, dict) or document.get("schema") != 1:
        raise ValueError("Expected arc schema 1")
    if (type(document.get("anilist_id")) is not int or document["anilist_id"] <= 0
            or identity != str(document["anilist_id"])):
        raise ValueError("Invalid arc correction identity")
    if document.get("numbering") != "anilist-entry":
        raise ValueError("Ranges must use this AniList entry's episode numbers")
    source = document.get("source")
    if not isinstance(source, dict) or any(not isinstance(source.get(k), str) or not source[k].strip()
                                          for k in ("url", "license", "attribution", "accessed")):
        raise ValueError("Source URL, license, attribution and access date are required")
    if len(json.dumps(document)) > 200000:
        raise ValueError("Arc document is too large")
    arcs = document.get("arcs")
    if not isinstance(arcs, list) or len(arcs) > 256:
        raise ValueError("Expected at most 256 arcs")
    used, ids = set(), set()
    for arc in arcs:
        if not isinstance(arc, dict):
            raise ValueError("Invalid arc")
        for field in ("id", "name", "saga"):
            if not isinstance(arc.get(field), str) or not 1 <= len(arc[field]) <= 160:
                raise ValueError(f"Invalid arc {field}")
        if arc["id"] in ids:
            raise ValueError("Duplicate arc ID")
        ids.add(arc["id"])
        ranges = arc.get("ranges")
        if not isinstance(ranges, list) or not 1 <= len(ranges) <= 32:
            raise ValueError("An arc requires 1–32 episode ranges")
        for pair in ranges:
            if (not isinstance(pair, list) or len(pair) != 2 or any(type(n) is not int for n in pair)
                    or not 1 <= pair[0] <= pair[1] <= 100000):
                raise ValueError("Invalid episode range")
            numbers = range(pair[0], pair[1]+1)
            if not used.isdisjoint(numbers):
                raise ValueError("Overlapping ranges would assign an episode twice")
            used.update(numbers)


def validate_layout(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid legacy dashboard layout")
    for field in ("order", "hidden", "pinned"):
        rows = value.get(field, [])
        if (not isinstance(rows, list) or len(rows) > 100
                or any(not isinstance(key, str) or key not in SECTIONS | {"guides"} for key in rows)):
            raise ValueError("Invalid legacy dashboard sections")
    for field, allowed in (("sizes", {"small", "medium", "large"}), ("densities", {"comfortable", "compact"})):
        rows = value.get(field, {})
        if (not isinstance(rows, dict)
                or any(key != "guides" and (key not in SECTIONS or not isinstance(item, str) or item not in allowed)
                       for key, item in rows.items())):
            raise ValueError("Invalid legacy dashboard display preference")


def validate_rule(rule, depth=0, count=None):
    count = [0] if count is None else count
    count[0] += 1
    if not isinstance(rule, dict) or depth > 5 or count[0] > 100:
        raise ValueError("Invalid legacy collection nesting")
    group = rule.get("group")
    if group is not None:
        children = rule.get("rules")
        if not isinstance(group, str) or group not in {"all", "any", "not"} or not isinstance(children, list):
            raise ValueError("Invalid legacy condition group")
        if group == "not" and len(children) != 1:
            raise ValueError("Exclusion requires exactly one condition group")
        for child in children:
            validate_rule(child, depth+1, count)
        return
    field, op, value = rule.get("field"), rule.get("op"), rule.get("value")
    if not isinstance(field, str) or field not in FIELDS or not isinstance(op, str) or op not in OPERATORS:
        raise ValueError("Unknown legacy collection field or operator")
    kind = FIELDS[field]
    if op == "exists":
        if type(value) is not bool:
            raise ValueError("Exists requires true or false")
    elif kind == "number":
        if type(value) not in (int, float) or not math.isfinite(value) or op == "contains":
            raise ValueError("This condition requires a finite number")
    elif kind == "bool":
        if type(value) is not bool or op not in {"eq", "ne"}:
            raise ValueError("This condition requires true or false")
    elif not isinstance(value, str) or len(value) > 200 or op not in {"eq", "ne", "contains"}:
        raise ValueError("This condition requires short text")


def validate_collection(body):
    for field, limit in (("name", 120), ("description", 2000), ("icon", 8), ("color", 7)):
        value = body.get(field, "")
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError("Invalid legacy collection "+field)
    if not body.get("name", "").strip() or body.get("color", "").strip() and not re.fullmatch("#[0-9a-fA-F]{6}", body["color"].strip()):
        raise ValueError("Collection needs a name and valid optional hex color")
    if body.get("mode", "smart") not in {"smart", "manual"} or body.get("sort", "title") not in {"title", *FIELDS}:
        raise ValueError("Invalid legacy collection mode or sort")
    members = body.get("members", [])
    if not isinstance(members, list) or len(members) > 10000:
        raise ValueError("Collection is too large")
    for key in members:
        MediaKey.parse(key)
    validate_rule(body.get("rule", {"group": "all", "rules": []}))


def validate_bookmark(value):
    media = MediaKey.parse(value.get("media", ""))
    ReadingPosition(value.get("unit", ""), value.get("volume", ""))
    for field, maximum in (("title", 300), ("note", 20000), ("page", 80), ("url", 2000)):
        text = value.get(field, "")
        if not isinstance(text, str) or len(text) > maximum:
            raise ValueError("Invalid legacy bookmark "+field)
    if value.get("url", "").strip() and not safe_source_url(value["url"].strip()):
        raise ValueError("Invalid legacy bookmark source URL")
    timestamp = value.get("timestamp")
    if timestamp is not None and (media.kind.value != "ANIME" or type(timestamp) not in (float, int)
                                  or not math.isfinite(timestamp) or not 0 <= timestamp <= 86400):
        raise ValueError("Invalid legacy playback timestamp")
    tags = value.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 20 or any(not isinstance(t, str) or len(t) > 60 for t in tags):
        raise ValueError("Invalid legacy bookmark tags")


def validate_integration(package):
    from ..integrations import validate
    if not isinstance(package, dict) or package.get("kind") != "reading-query":
        return validate(package)
    # Validate the common descriptor fields through the retained anime-title
    # schema; legacy reading rules are data-only and validated separately below.
    validate(dict(package, kind="anime-title",
                  rules={"path_prefix": "/", "title_separator": " | ", "require_episode": True}))
    rules = package.get("rules")
    if not isinstance(rules, dict) or set(rules) != {"identity_query", "chapter_query", "path_suffix"}:
        raise ValueError("Invalid archived reading rules")
    if any(not isinstance(rules[k], str) or not re.fullmatch(r"[a-z_]{1,40}", rules[k])
           for k in ("identity_query", "chapter_query")) or rules["identity_query"] == rules["chapter_query"]:
        raise ValueError("Invalid archived reading query fields")
    if not isinstance(rules["path_suffix"], str) or not re.fullmatch(r"/[a-z/-]{1,80}", rules["path_suffix"]):
        raise ValueError("Invalid archived reading path")
    return package
