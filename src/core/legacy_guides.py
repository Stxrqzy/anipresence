"""Validate archived guide data from older versions during additive backup restore."""
import json
import re
from decimal import Decimal, InvalidOperation

from .media import MediaKey
from .reading import safe_reading_url

MAX_GUIDE_BYTES = 500_000


def validate_guide(value):
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise ValueError("Unsupported guide schema")
    result = {"schema": 1}
    for key, limit in (("title", 200), ("description", 10000), ("author", 200), ("source", 2000)):
        text = value.get(key, "")
        if not isinstance(text, str) or len(text) > limit:
            raise ValueError(f"Invalid guide {key}")
        result[key] = text.strip()
    if not result["title"] or result["source"] and not safe_reading_url(result["source"]):
        raise ValueError("A guide needs a title and a valid optional source URL")
    rows = value.get("entries", [])
    if not isinstance(rows, list) or len(rows) > 500:
        raise ValueError("A guide can contain at most 500 entries")
    clean, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid guide row")
        identity = row.get("id")
        if not isinstance(identity, str) or not re.fullmatch(r"[a-f0-9]{32}", identity) or identity in seen:
            raise ValueError("Guide entry IDs must be unique")
        seen.add(identity)
        media = MediaKey.parse(row.get("media", ""))
        item = {"id": identity, "media": media.key, "optional": row.get("optional") is True}
        for key, limit in (("title", 200), ("section", 100), ("note", 2000), ("start", 80), ("end", 80)):
            text = row.get(key, "")
            if not isinstance(text, str) or len(text) > limit or any(ord(c) < 32 and c not in "\n\t" for c in text):
                raise ValueError(f"Invalid guide entry {key}")
            item[key] = text.strip()
        if not item["title"]:
            raise ValueError("Each guide entry needs a title")
        start, end = item["start"], item["end"]
        if bool(start) != bool(end):
            raise ValueError("Set both range bounds, or leave both blank for the whole title")
        if start:
            try:
                a, b = Decimal(start), Decimal(end)
            except InvalidOperation:
                if start != end or media.kind.value == "ANIME":
                    raise ValueError("Special chapter labels must refer to one chapter")
            else:
                if not a.is_finite() or not b.is_finite() or not 0 <= a <= b <= 1000000:
                    raise ValueError("Invalid guide range")
                if media.kind.value == "ANIME" and (a != int(a) or b != int(b) or a < 1):
                    raise ValueError("Anime ranges need positive whole episode numbers")
        clean.append(item)
    result["entries"] = clean
    parent = value.get("forked_from")
    if parent is not None:
        if not isinstance(parent, str) or len(parent) > 200:
            raise ValueError("Invalid fork reference")
        result["forked_from"] = parent
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
    if len(encoded.encode("utf-8")) > MAX_GUIDE_BYTES:
        raise ValueError("Guide is too large")
    return result


def decode_guide(raw):
    if len(raw) > MAX_GUIDE_BYTES:
        raise ValueError("Guide is too large")
    try:
        return validate_guide(json.loads(raw))
    except (UnicodeError, json.JSONDecodeError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid guide file") from exc
