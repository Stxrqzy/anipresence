"""Validated declarative collections; unknown fields never satisfy comparisons."""
import re
import uuid

from .organization import number, is_anime_entry

FIELDS = {
    "media_type": "text", "status": "text", "genres": "list", "tags": "list",
    "season_year": "number", "season": "text", "studios": "list", "creators": "list",
    "score": "number", "mean_score": "number", "total": "number", "completion": "number",
    "last_activity": "number", "media_status": "text", "favorite": "bool",
    "remaining_minutes": "number", "local_tags": "list", "priority": "number",
}
OPERATORS = {"eq", "ne", "contains", "lt", "lte", "gt", "gte", "exists"}


def validate_rule(rule, depth=0, count=None):
    count = [0] if count is None else count
    count[0] += 1
    if not isinstance(rule, dict) or depth > 5 or count[0] > 100:
        raise ValueError("Use up to 100 conditions nested at most five levels")
    group = rule.get("group")
    if group is not None:
        children = rule.get("rules")
        if group not in {"all", "any", "not"} or not isinstance(children, list):
            raise ValueError("Invalid condition group")
        if group == "not" and len(children) != 1:
            raise ValueError("Exclusion requires exactly one condition group")
        return {"group": group, "rules": [validate_rule(child, depth+1, count) for child in children]}
    field, op, value = rule.get("field"), rule.get("op"), rule.get("value")
    if field not in FIELDS or op not in OPERATORS:
        raise ValueError("Unknown collection field or operator")
    kind = FIELDS[field]
    if op == "exists":
        if type(value) is not bool:
            raise ValueError("Exists requires true or false")
    elif kind == "number":
        if type(value) not in (int, float) or number(value) is None or op == "contains":
            raise ValueError("This condition requires a finite number")
    elif kind == "bool":
        if type(value) is not bool or op not in {"eq", "ne"}:
            raise ValueError("This condition requires true or false")
    elif not isinstance(value, str) or len(value) > 200 or op not in {"eq", "ne", "contains"}:
        raise ValueError("This condition requires short text")
    return {"field": field, "op": op, "value": value}


def matches(entry, rule):
    group = rule.get("group")
    if group:
        if group == "not":
            return not matches(entry, rule["rules"][0])
        return (all if group == "all" else any)(matches(entry, child) for child in rule["rules"])
    actual, expected, op = entry.get(rule["field"]), rule["value"], rule["op"]
    if op == "exists":
        return (actual is not None) == expected
    if actual is None:
        return False
    if FIELDS[rule["field"]] == "number":
        actual = number(actual)
        if actual is None:
            return False
    elif isinstance(actual, str):
        actual, expected = actual.casefold(), expected.casefold()
    elif isinstance(actual, list):
        values = [str(item).casefold() for item in actual]
        return expected.casefold() not in values if op == "ne" else expected.casefold() in values
    if op == "contains":
        return expected in actual
    return {"eq": lambda: actual == expected, "ne": lambda: actual != expected,
            "lt": lambda: actual < expected, "lte": lambda: actual <= expected,
            "gt": lambda: actual > expected, "gte": lambda: actual >= expected}[op]()


def validate_collection(body):
    if not isinstance(body, dict):
        raise ValueError("Invalid collection")
    clean = {}
    for field, limit in (("name", 120), ("description", 2000), ("icon", 8), ("color", 7)):
        value = body.get(field, "")
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError("Invalid collection "+field)
        clean[field] = value.strip()
    if not clean["name"] or clean["color"] and not re.fullmatch("#[0-9a-fA-F]{6}", clean["color"]):
        raise ValueError("Name and valid optional hex color required")
    mode, sort = body.get("mode", "smart"), body.get("sort", "title")
    if mode not in {"smart", "manual"} or sort not in {"title", *FIELDS}:
        raise ValueError("Invalid collection mode or sort")
    from .media import MediaKey
    members = body.get("members", [])
    if not isinstance(members, list) or len(members) > 10000:
        raise ValueError("Collection is too large")
    clean.update(mode=mode, sort=sort, descending=body.get("descending") is True,
                 pinned=body.get("pinned") is True,
                 rule=validate_rule(body.get("rule", {"group": "all", "rules": []})),
                 members=list(dict.fromkeys(MediaKey.parse(key).key for key in members)))
    return clean


def collection_entries(body, entries):
    # Transitional read-only projection; archival owns persisted legacy removal.
    body = dict(body, members=[key for key in body.get("members", []) if is_anime_entry({"media_key": key})])
    body = validate_collection(body)
    members = set(body["members"])
    rows = [entry for entry in entries if is_anime_entry(entry) and
            (entry["media_key"] in members if body["mode"] == "manual" else matches(entry, body["rule"]))]
    key = body["sort"]
    present, missing = [e for e in rows if e.get(key) is not None], [e for e in rows if e.get(key) is None]
    present.sort(key=lambda e: (str(e.get(key)).casefold() if key == "title" or FIELDS.get(key) in {"text", "list"}
                               else e[key], e["media_key"]), reverse=body["descending"])
    return present+missing


class Collections:
    def __init__(self, store):
        self.store = store

    def save(self, body, identity=None, expected=0):
        identity = identity or uuid.uuid4().hex
        if not re.fullmatch("[a-f0-9]{32}", identity):
            raise ValueError("Invalid collection identity")
        self.store.put("collections", identity, validate_collection(body), expected=expected)
        return identity
