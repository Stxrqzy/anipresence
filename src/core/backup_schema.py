"""Anime-only portable backup schema; recovery archives are separate members."""
import json
import math
import re

from .media import MediaKey

PREFERENCE_TYPES = {}
for kind, names in (
        (str, "theme artwork_theme accent font_family ui_layout navigation_layout sidebar_mode performance_profile touch_mode "
              "hotkey_toggle hotkey_pause hotkey_clear hotkey_next hotkey_bookmark hotkey_incognito"),
        (bool, "compact sidebar_hidden tv_mode controller_navigation dashboard_migrated spoiler_protection "
               "spoiler_synopsis spoiler_episode_titles spoiler_episode_images spoiler_episode_descriptions "
               "smooth_animations glass_effects spoiler_arc_names spoiler_arc_artwork spoiler_arc_descriptions"),
        (dict, "dashboard_layouts spoiler_profiles taste_profiles franchise_orders mini_companion incognito_profiles episode_views shortcuts"),
        (list, "sidebar_order sidebar_hidden_pages dashboard_order dashboard_hidden"),
        (int, "day_start night_start text_scale interface_radius panel_opacity "
              "tmdb_arc_airing_hours tmdb_arc_completed_days tmdb_arc_negative_hours")):
    PREFERENCE_TYPES.update(dict.fromkeys(names.split(), kind))

COLLECTIONS = {
    "journal", "bookmarks", "collections", "guides", "guides_revisions", "guide_progress",
    "queue", "queue_controls", "library_meta", "workspace", "franchise_routes", "notifications",
    "evidence", "library_filters", "taste", "arcs", "integrations", "playback", "viewing_cycles", "reactions", "soundtracks",
}
HISTORY_NAME = re.compile(r"(?:watchlog|recent)(?:-[\w]+)?\.json", re.UNICODE)
FIELDS = {"schema", "app_version", "created", "preferences", "accounts", "documents", "histories",
          "legacy_archive", "recovery_archives"}


def anime_reference(value):
    """Check a typed identity, including queue/episode suffixes."""
    if not isinstance(value, str):
        return
    value = value.removeprefix("library:")
    if value.startswith("anilist:"):
        key = MediaKey.parse(":".join(value.split(":")[:3]))
        if key.kind.value != "ANIME":
            raise ValueError("Backup records must reference anime")


def anime_record(body):
    if body.get("media_type", "ANIME") != "ANIME":
        raise ValueError("Backup records must contain anime")
    for field in ("media", "media_key", "target", "identity", "queue_id"):
        anime_reference(body.get(field))


def anime_rule(rule):
    if rule.get("group"):
        for child in rule["rules"]:
            anime_rule(child)
    elif rule.get("field") == "media_type":
        raise ValueError("Convert legacy media-type conditions before import")


def _validate(value):
    if not isinstance(value, dict) or value.get("schema") != 2 or set(value)-FIELDS:
        raise ValueError("Unsupported anime backup schema or fields")
    if "created" in value and (type(value["created"]) not in (float, int) or
                               not math.isfinite(value["created"]) or value["created"] < 0):
        raise ValueError("Invalid backup timestamp")
    if "app_version" in value and (not isinstance(value["app_version"], str) or len(value["app_version"]) > 80):
        raise ValueError("Invalid backup version")
    prefs = value.get("preferences")
    if not isinstance(prefs, dict) or set(prefs)-PREFERENCE_TYPES.keys():
        raise ValueError("Unsupported or credential-bearing backup preferences")
    for key, setting in prefs.items():
        if type(setting) is not PREFERENCE_TYPES[key]:
            raise ValueError("Invalid preference: "+key)
    if prefs.get("navigation_layout", "sidebar") not in ("sidebar", "top"):
        raise ValueError("Invalid navigation layout")
    from ..config import DISPLAY_RANGES
    for key, choices in DISPLAY_RANGES.items():
        if key in prefs and prefs[key] not in choices:
            raise ValueError("Invalid display preference: "+key)
    if "day_start" in prefs and prefs["day_start"] == prefs.get("night_start"):
        raise ValueError("Day and night must start at different times")
    from .dashboard import validate_layout
    for layout in prefs.get("dashboard_layouts", {}).values():
        validate_layout(layout)
        for field in ("order", "hidden", "pinned", "sizes", "densities"):
            if any(name in {"reading", "chapters"} for name in layout.get(field, [])):
                raise ValueError("Legacy dashboard sections require conversion")
    if any(7 in prefs.get(field, []) for field in ("sidebar_order", "sidebar_hidden_pages")):
        raise ValueError("Legacy navigation requires conversion")
    if any(name in {"reading", "chapters"} for field in ("dashboard_order", "dashboard_hidden")
           for name in prefs.get(field, [])):
        raise ValueError("Legacy dashboard sections require conversion")
    if any(not isinstance(level, str) or level not in {"off", "standard", "strict"}
           for level in prefs.get("spoiler_profiles", {}).values()):
        raise ValueError("Invalid spoiler settings")
    accounts = value.get("accounts")
    if (not isinstance(accounts, list) or len(accounts) > 500
            or any(not isinstance(a, str) or len(a) > 100 or any(ord(c) < 32 for c in a) for a in accounts)):
        raise ValueError("Invalid backup accounts")
    documents = value.get("documents")
    if not isinstance(documents, list) or len(documents) > 500000:
        raise ValueError("Invalid backup records")
    seen = set()
    for row in documents:
        if not isinstance(row, dict):
            raise ValueError("Invalid document")
        owner, collection, identity, body = (row.get(k) for k in ("owner", "collection", "identity", "body"))
        if (not isinstance(owner, str) or not (owner == "local" or re.fullmatch(r"[a-f0-9]{64}", owner))
                or not isinstance(collection, str) or collection not in COLLECTIONS
                or not isinstance(identity, str) or not 1 <= len(identity) <= 200 or not isinstance(body, dict)
                or type(row.get("revision")) is not int or row["revision"] < 1
                or type(row.get("updated")) not in (int, float) or not math.isfinite(row["updated"])):
            raise ValueError("Invalid document boundary")
        key = owner, collection, identity
        if key in seen:
            raise ValueError("Duplicate document")
        seen.add(key)
        if len(json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()) > 512000:
            raise ValueError("Document is too large")
        anime_reference(identity)
        anime_record(body)
        if collection == "soundtracks":
            from .anime_hub import soundtrack_key
            if identity != soundtrack_key(body):
                raise ValueError("Invalid soundtrack identity")
        elif collection == "reactions":
            from .timeline import validate_reaction
            if identity != validate_reaction(body, legacy=True):
                raise ValueError("Invalid reaction identity")
        elif collection == "playback":
            from .timeline import validate_record, Timeline
            validate_record(body)
            if identity != Timeline.key(MediaKey.parse(body["media"]), body["cycle"], body["unit"]):
                raise ValueError("Invalid playback identity")
        elif collection == "viewing_cycles":
            cycles = body.get("cycles")
            if (body.get("media") != identity or not isinstance(cycles, list) or not 1 <= len(cycles) <= 500
                    or any(not isinstance(c, dict) or not isinstance(c.get("id"), str)
                           or not re.fullmatch(r"first|[a-f0-9]{32}", c["id"])
                           or type(c.get("started")) not in (int, float) or not math.isfinite(c["started"])
                           or c["started"] < 0 for c in cycles)
                    or len({c["id"] for c in cycles}) != len(cycles) or body.get("current") not in {c["id"] for c in cycles}):
                raise ValueError("Invalid viewing cycles")
        elif collection == "arcs":
            from .migrations.documents_v1 import validate_arc_correction
            validate_arc_correction(identity, body)
        elif collection == "integrations":
            from .integrations import validate
            from .migrations.native_v400 import historical
            package = body.get("package")
            if not historical(package):
                package = validate(package)
            if identity != package["id"] or type(body.get("enabled")) is not bool:
                raise ValueError("Invalid installed extension")
            if body.get("previous") and not historical(body["previous"]):
                validate(body["previous"])
        elif collection == "bookmarks":
            from .bookmarks import validate_bookmark
            validate_bookmark(body)
        elif collection == "collections":
            from .collections import validate_collection
            clean = validate_collection(body)
            for member in clean["members"]:
                anime_reference(member)
            anime_rule(clean["rule"])
        elif collection in {"guides", "guides_revisions", "franchise_routes"}:
            entries = body.get("entries", [])
            if not isinstance(entries, list) or len(entries) > 10000:
                raise ValueError("Invalid anime route")
            for entry in entries:
                if not isinstance(entry, dict):
                    raise ValueError("Invalid anime route entry")
                anime_record(entry)
            if collection != "franchise_routes":
                from .migrations.legacy_guides import validate_guide
                validate_guide(body)
        elif collection == "evidence":
            from .migrations.legacy_evidence import validate_span
            spans = body.get("spans", [])
            if not isinstance(spans, list) or len(spans) > 1000:
                raise ValueError("Invalid retained evidence")
            for span in spans:
                validate_span(span)
                anime_record(span)
                if span["kind"] == "adaptation":
                    raise ValueError("Legacy adaptations require archival")
        elif collection == "taste" and identity != "ANIME":
            raise ValueError("Invalid anime taste profile")
        elif collection == "library_filters" and body.get("kind", "ANIME") != "ANIME":
            raise ValueError("Invalid anime library filter")
        elif collection == "notifications" and body.get("action") == "reading":
            raise ValueError("Legacy notification requires archival")
        elif collection == "workspace":
            if identity == "queue" and "reading_minutes" in body:
                raise ValueError("Legacy queue rules require conversion")
            if identity == "palette" and any(isinstance(command, str) and
                    command.strip().lower().split(" ", 1)[0] == "reading" for command in body.get("commands", [])):
                raise ValueError("Legacy command history requires conversion")
    histories = value.get("histories")
    if not isinstance(histories, dict) or len(histories) > 1000:
        raise ValueError("Invalid history bundle")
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
    if "legacy_archive" in value:
        archive = value["legacy_archive"]
        if (not isinstance(archive, dict) or set(archive) != {"migration", "sha256"}
                or archive["migration"] != "anime-only-backup-v1"
                or not isinstance(archive["sha256"], str) or not re.fullmatch("[a-f0-9]{64}", archive["sha256"])):
            raise ValueError("Invalid recovery archive reference")
    if "recovery_archives" in value:
        digests = value["recovery_archives"]
        if (not isinstance(digests, list) or len(digests) > 1000
                or any(not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest) for digest in digests)
                or len(set(digests)) != len(digests) or "legacy_archive" in value):
            raise ValueError("Invalid supplemental recovery archives")
    return value


def validate_backup(value):
    try:
        return _validate(value)
    except (TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed anime backup data") from exc
