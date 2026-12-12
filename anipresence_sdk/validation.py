"""Shared CLI/Studio/runtime validation. No schema or reference network fetches."""
import copy
import ipaddress
import json
import math
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

MAX_JSON = 128_000
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\Z")
# Deliberately bounded CSS subset: tag/id/class, safe attribute equality,
# descendants, children and comma alternatives. No :has/:not/pseudo functions.
SELECTOR = re.compile(r"""[a-zA-Z0-9_.#* >,\[\]="'\-\s]+\Z""")
ATTRIBUTES = {"content", "title", "aria-label", "data-episode-number", "data-anime-title", "datetime",
              "class", "id", "name", "property", "itemprop", "type", "aria-current"}
BLOCKED_TAGS = re.compile(r"\b(?:input|textarea|form|script|style|iframe|object|embed)\b", re.I)


class ValidationError(ValueError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def read_json(raw, limit=MAX_JSON):
    if not isinstance(raw, (bytes, str)) or len(raw if isinstance(raw, bytes) else raw.encode("utf-8")) > limit:
        raise ValidationError("JSON exceeds the resource limit")
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValidationError("Duplicate JSON key: "+key)
            result[key] = value
        return result
    try:
        return json.loads(raw, object_pairs_hook=unique,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValidationError("Non-finite JSON number")))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValidationError("Invalid JSON: "+str(exc)[:200]) from exc


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})", value):
        raise ValidationError("Expected major.minor.patch")
    return tuple(map(int, value.split(".")))


@lru_cache(maxsize=2)
def schema(name):
    from jsonschema import Draft202012Validator
    value = read_json((Path(__file__).parent / "schemas" / (name+".schema.json")).read_bytes())
    Draft202012Validator.check_schema(value)
    return Draft202012Validator(value)


def _validate(name, value):
    try:
        if len(canonical(value)) > MAX_JSON:
            raise ValidationError("Extension metadata exceeds the resource limit")
        errors = sorted(schema(name).iter_errors(value), key=lambda error: str(list(error.path)))
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValidationError("Invalid "+name+": "+str(exc)[:300]) from exc
    if errors:
        error = errors[0]
        raise ValidationError(name+"."+ ".".join(map(str, error.path))+": "+error.message[:300])


def domain(value):
    if (not isinstance(value, str) or len(value) > 253 or not DOMAIN.fullmatch(value)
            or value.endswith((".localhost", ".local", ".internal", ".invalid", ".test"))):
        raise ValidationError("Permissions require explicit lowercase public DNS domains")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return value
    raise ValidationError("IP addresses are not extension domains")


def selector(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 200 or not SELECTOR.fullmatch(value)
            or value.count(",") > 7 or BLOCKED_TAGS.search(value)):
        raise ValidationError("Use bounded CSS without pseudo selectors, scripts or form controls")
    import soupsieve
    try:
        soupsieve.compile(value)
    except Exception as exc:
        raise ValidationError("Invalid CSS selector") from exc
    for attribute in re.findall(r"\[\s*([\w-]+)", value):
        if attribute not in ATTRIBUTES:
            raise ValidationError("Selector attribute is outside the metadata allowlist")
    return value


@lru_cache(maxsize=256)
def pattern(value):
    import regex
    if not isinstance(value, str) or not 1 <= len(value) <= 512:
        raise ValidationError("Patterns must contain 1–512 characters")
    # Block recursive/fuzzy/callout syntax; all matching still has a deadline.
    if any(token in value for token in ("(?R", "(?0", "(?&", "(?P>", "{e<", "{i<", "{d<", "{s<")):
        raise ValidationError("Recursive and fuzzy patterns are unsupported")
    if re.search(r"[)}]\s*[?+*]?\s*\{", value):
        raise ValidationError("Counted repetition of groups/repetitions is unsupported")
    # Large numeric repetitions cost memory even before a matching timeout.
    if any(int(number) > 4096 for number in re.findall(r"\{(\d+)(?:,\d*)?\}", value)):
        raise ValidationError("Pattern repetition exceeds the resource limit")
    if any(int(number) > 4096 for number in re.findall(r"\{\d*,(\d+)\}", value)):
        raise ValidationError("Pattern repetition exceeds the resource limit")
    if sum(map(int, re.findall(r"\d+", "".join(re.findall(r"\{[\d,]+\}", value))))) > 4096:
        raise ValidationError("Combined pattern repetitions exceed the resource limit")
    try:
        return regex.compile(value, regex.VERSION1)
    except regex.error as exc:
        raise ValidationError("Invalid extraction pattern") from exc


def settings(manifest, values=None):
    definitions = manifest.get("settings", {})
    if values is None:
        values = {}
    if not isinstance(values, dict) or set(values)-set(definitions):
        raise ValidationError("Unknown extension settings")
    result = {}
    for key, definition in definitions.items():
        value = values.get(key, definition["default"])
        kind = definition["type"]
        valid = (isinstance(value, str) and len(value) <= 500 if kind == "string" else
                 type(value) is bool if kind == "boolean" else
                 type(value) in (int, float) and math.isfinite(value))
        if not valid or "enum" in definition and value not in definition["enum"]:
            raise ValidationError("Invalid setting: "+key)
        if kind == "number" and not definition.get("minimum", -math.inf) <= value <= definition.get("maximum", math.inf):
            raise ValidationError("Setting outside allowed range: "+key)
        result[key] = value
    return result


def validate(manifest, rules):
    _validate("manifest", manifest)
    _validate("rules", rules)
    compatibility = manifest["compatibility"]
    if version(compatibility["app_min"]) > version(compatibility["app_max"]):
        raise ValidationError("Inverted application compatibility interval")
    parts = urlsplit(manifest["homepage"])
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.port not in (None, 443):
        raise ValidationError("Homepage must be HTTPS without credentials")
    domain(parts.hostname)
    permissions = manifest["permissions"]
    for host in permissions["domains"]+permissions.get("embedded_domains", []):
        domain(host)
    capabilities = permissions["capabilities"]
    if "anime.detect" not in capabilities:
        raise ValidationError("An anime extension must declare anime.detect")
    settings(manifest)
    if rules.get("players") and "player.read" not in capabilities:
        raise ValidationError("Player selection requires player.read")
    for item in rules.get("players", []):
        selector(item)
    for condition in rules.get("when", []):
        if condition["op"] == "matches":
            pattern(condition["value"])
    for field in ("title", "episode", "episode_title", "anilist_id"):
        for extractor in rules.get(field, []):
            source = extractor["source"]
            expected = {"source", "transforms"}
            if source in {"query", "selector", "metadata", "setting"}:
                expected.add("key")
                if "key" not in extractor:
                    raise ValidationError(source+" extraction requires key")
            if source == "constant":
                expected.add("value")
                if "value" not in extractor:
                    raise ValidationError("Constant extraction requires value")
            if source == "selector":
                expected.add("attribute")
                selector(extractor["key"])
                if "document.read" not in capabilities:
                    raise ValidationError("Selectors require document.read")
            if source == "metadata":
                if "metadata.read" not in capabilities:
                    raise ValidationError("Structured metadata requires metadata.read")
                if not re.fullmatch(r"[a-zA-Z0-9_@-]+(?:\.[a-zA-Z0-9_@-]+){0,7}", extractor["key"]):
                    raise ValidationError("Metadata paths support up to eight explicit segments")
                if any(part in {"__proto__", "prototype", "constructor"} for part in extractor["key"].split(".")):
                    raise ValidationError("Reserved metadata path")
            if source == "setting" and extractor["key"] not in manifest.get("settings", {}):
                raise ValidationError("Unknown setting in rule")
            if set(extractor)-expected:
                raise ValidationError("Unexpected extractor fields for "+source)
            for transform in extractor.get("transforms", []):
                op = transform["op"]
                allowed = {"op"}
                required = set()
                if op in {"strip_prefix", "strip_suffix"}:
                    allowed.add("value"); required.add("value")
                if op in {"regex", "replace"}:
                    allowed.add("pattern"); required.add("pattern")
                    compiled = pattern(transform.get("pattern"))
                    if op == "regex":
                        allowed.add("group")
                        group = transform.get("group", 0)
                        if isinstance(group, int) and group > compiled.groups or isinstance(group, str) and group not in compiled.groupindex:
                            raise ValidationError("Pattern capture group does not exist")
                    else:
                        allowed.add("replacement"); required.add("replacement")
                if set(transform)-allowed or not required <= set(transform):
                    raise ValidationError("Invalid transform fields for "+op)
    return copy.deepcopy(manifest), copy.deepcopy(rules)


def compatible(manifest, app_version, bridge_version):
    value = manifest["compatibility"]
    return (version(value["app_min"]) <= version(app_version) <= version(value["app_max"])
            and version(bridge_version) >= version(value["bridge_min"]) and value["sdk"] == 1)


def permission_changes(before, after):
    """Added domains/capabilities always require review, even under the same ID."""
    return {field: sorted(set(after["permissions"].get(field, []))-set(before["permissions"].get(field, [])))
            for field in ("domains", "embedded_domains", "capabilities")}
