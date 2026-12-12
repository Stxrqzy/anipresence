"""Frozen portable-backup schema 1; validation never opens a profile or network."""
import json
import math
import re

from .models_v1 import MediaKey, ReadingPosition
from .documents_v1 import validate_bookmark, validate_collection, validate_integration, validate_layout

PREFERENCE_TYPES = {}
for kind, names in (
        (str, "theme artwork_theme accent font_family ui_layout sidebar_mode performance_profile touch_mode "
              "hotkey_toggle hotkey_pause hotkey_clear hotkey_next hotkey_bookmark hotkey_incognito"),
        (bool, "compact sidebar_hidden tv_mode controller_navigation dashboard_migrated spoiler_protection "
               "spoiler_synopsis spoiler_episode_titles spoiler_episode_images spoiler_episode_descriptions "
               "smooth_animations glass_effects spoiler_arc_names spoiler_arc_artwork spoiler_arc_descriptions"),
        (dict, "dashboard_layouts spoiler_profiles taste_profiles franchise_orders mini_companion incognito_profiles episode_views"),
        (list, "sidebar_order sidebar_hidden_pages dashboard_order dashboard_hidden"),
        (int, "tmdb_arc_airing_hours tmdb_arc_completed_days tmdb_arc_negative_hours")):
    PREFERENCE_TYPES.update(dict.fromkeys(names.split(), kind))

COLLECTIONS = {
    "reading", "journal", "bookmarks", "collections", "guides", "guides_revisions", "guide_progress",
    "queue", "queue_controls", "library_meta", "workspace", "franchise_routes", "notifications",
    "evidence", "library_filters", "taste", "arcs", "integrations",
}
HISTORY_NAME = re.compile(r"(?:watchlog|recent)(?:-[\w]+)?\.json", re.UNICODE)


def valid_owner(owner):
    return owner == "local" or isinstance(owner, str) and bool(re.fullmatch(r"[a-f0-9]{64}", owner))


def _validate_backup(value):
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise ValueError("Unsupported legacy backup schema")
    prefs = value.get("preferences")
    if not isinstance(prefs, dict) or set(prefs)-PREFERENCE_TYPES.keys():
        raise ValueError("Unsupported or credential-bearing legacy backup preferences")
    for key, setting in prefs.items():
        if type(setting) is not PREFERENCE_TYPES[key]:
            raise ValueError("Invalid legacy preference: "+key)
    for layout in prefs.get("dashboard_layouts", {}).values():
        validate_layout(layout)
    if any(not isinstance(level, str) or level not in {"off", "standard", "strict"}
           for level in prefs.get("spoiler_profiles", {}).values()):
        raise ValueError("Invalid legacy spoiler settings")
    accounts = value.get("accounts")
    if (not isinstance(accounts, list) or len(accounts) > 500
            or any(not isinstance(a, str) or len(a) > 100 or any(ord(c) < 32 for c in a) for a in accounts)):
        raise ValueError("Invalid legacy backup accounts")
    documents, sessions, histories = value.get("documents"), value.get("reading_sessions"), value.get("histories")
    if not isinstance(documents, list) or not isinstance(sessions, list) or len(documents)+len(sessions) > 500000:
        raise ValueError("Invalid legacy backup records")
    seen = set()
    for row in documents:
        if not isinstance(row, dict):
            raise ValueError("Invalid legacy document")
        owner, collection, identity, body = (row.get(k) for k in ("owner", "collection", "identity", "body"))
        if (not valid_owner(owner) or not isinstance(collection, str) or collection not in COLLECTIONS
                or not isinstance(identity, str) or not 1 <= len(identity) <= 200 or not isinstance(body, dict)
                or type(row.get("revision")) is not int or row["revision"] < 1
                or type(row.get("updated")) not in (int, float) or not math.isfinite(row["updated"])):
            raise ValueError("Invalid legacy document boundary")
        key = owner, collection, identity
        if key in seen:
            raise ValueError("Duplicate legacy document")
        seen.add(key)
        if len(json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")) > 512000:
            raise ValueError("Legacy document is too large")
        if collection == "arcs":
            from ..arcs import validate
            validate(body)
            if identity != str(body["anilist_id"]):
                raise ValueError("Invalid arc correction identity")
        elif collection == "integrations":
            package = validate_integration(body.get("package"))
            if identity != package["id"] or type(body.get("enabled")) is not bool:
                raise ValueError("Invalid installed legacy integration")
            if body.get("previous"):
                validate_integration(body["previous"])
        elif collection == "bookmarks":
            validate_bookmark(body)
        elif collection == "collections":
            validate_collection(body)
        elif collection in {"guides", "guides_revisions"}:
            from .legacy_guides import validate_guide
            validate_guide(body)
        elif collection == "evidence":
            from .legacy_evidence import validate_span
            spans = body.get("spans", [])
            if not isinstance(spans, list) or len(spans) > 1000:
                raise ValueError("Invalid legacy evidence")
            for span in spans:
                validate_span(span)
        elif collection == "reading":
            MediaKey("MANGA", body.get("anilist_id")); ReadingPosition(body.get("chapter", ""), body.get("volume", ""))
    for row in sessions:
        if not isinstance(row, dict) or not valid_owner(row.get("owner")):
            raise ValueError("Invalid reading session owner")
        if any(row.get(key, 1) not in (0, 1) for key in ("history_visible", "statistics_visible")):
            raise ValueError("Invalid reading privacy flags")
        if MediaKey.parse(row.get("media", "")).kind.value != "MANGA":
            raise ValueError("Invalid reading session media")
        ReadingPosition(row.get("chapter", ""), row.get("volume", ""))
        if (not isinstance(row.get("session"), str) or not 1 <= len(row["session"]) <= 100
                or row.get("provenance") not in {"measured", "manual"} or row.get("completed") not in (0, 1)
                or any(type(row.get(k)) not in (float, int) or not math.isfinite(row[k]) for k in ("started", "ended", "seconds"))
                or not 0 <= row["seconds"] <= row["ended"]-row["started"] or row["started"] < 0):
            raise ValueError("Invalid reading session")
    if not isinstance(histories, dict) or len(histories) > 1000:
        raise ValueError("Invalid legacy history bundle")
    for name, data in histories.items():
        if not isinstance(name, str) or not HISTORY_NAME.fullmatch(name) or "/" in name or "\\" in name:
            raise ValueError("Invalid history filename")
        if name.startswith("recent"):
            if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
                raise ValueError("Invalid recent history")
        else:
            if not isinstance(data, dict):
                raise ValueError("Invalid watch history")
            for field in ("days", "titles", "activity", "sections", "local_episodes", "progress_edits"):
                if field in data and not isinstance(data[field], dict):
                    raise ValueError("Invalid watch history field")
            if any(type(n) not in (float, int) or not math.isfinite(n) or n < 0 for n in data.get("days", {}).values()):
                raise ValueError("Invalid playback time")
    return value


def validate_backup(value):
    try:
        return _validate_backup(value)
    except (TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed legacy backup data") from exc
