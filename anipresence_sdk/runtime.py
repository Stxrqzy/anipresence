"""Bounded extraction from explicit page snapshots, with no I/O capabilities."""
import copy
import hashlib
import math
import re
import time
from urllib.parse import parse_qs, unquote, urlsplit, urlunsplit

from .validation import ValidationError, canonical, pattern, settings, validate

MAX_CONTEXT = 512_000
MAX_TEXT = 4096
EVALUATION_SECONDS = .050
REGEX_SECONDS = .005


def safe_url(value, domains):
    if not isinstance(value, str) or len(value) > 4096:
        return None
    try:
        url = urlsplit(value)
        if (url.scheme not in {"http", "https"} or url.hostname not in domains
                or url.username or url.password or url.port not in (None, 80, 443)):
            return None
        return url
    except ValueError:
        return None


def finite(value, minimum=0, maximum=864000):
    return type(value) in (int, float) and math.isfinite(value) and minimum <= value <= maximum


def episode_label(value):
    """Preserve decimal and special labels; never coerce them to AniList progress."""
    value = " ".join(str(value).split())
    if not 1 <= len(value) <= 80 or any(ord(character) < 32 for character in value):
        return None
    return value


class Runtime:
    def __init__(self, manifest, rules, values=None):
        self.manifest, self.rules = validate(manifest, rules)
        self.settings = settings(self.manifest, values)
        self.domains = frozenset(self.manifest["permissions"]["domains"])
        self.capabilities = frozenset(self.manifest["permissions"]["capabilities"])
        self.plan_id = hashlib.sha256(canonical([self.manifest, self.rules])).hexdigest()

    def collection_plan(self):
        """Only public extraction instructions cross into a content script."""
        selectors, paths = {}, set()
        for field in ("title", "episode", "episode_title", "anilist_id"):
            for item in self.rules.get(field, []):
                if item["source"] == "selector":
                    selectors.setdefault(item["key"], set()).add(item.get("attribute", "text"))
                if item["source"] == "metadata":
                    paths.add(item["key"])
        return {"id": self.manifest["id"], "version": self.manifest["version"],
                "plan": self.plan_id,
                "domains": sorted(self.domains),
                "embedded_domains": self.manifest["permissions"].get("embedded_domains", []),
                "selectors": {key: sorted(value) for key, value in selectors.items()},
                "metadata_paths": sorted(paths),
                "players": self.rules.get("players", ["video"]) if "player.read" in self.capabilities else []}

    def evaluate(self, context):
        return self._evaluate(context, None)

    def explain(self, context):
        """Evaluate once, with bounded rule diagnostics free of page or rule values."""
        diagnostics = []
        result = self._evaluate(context, diagnostics)
        return {"result": result, "diagnostics": diagnostics}

    def _evaluate(self, context, diagnostics):
        def note(message):
            if diagnostics is not None:
                diagnostics.append(message)

        if not isinstance(context, dict):
            raise ValidationError("Expected a page context")
        try:
            if len(canonical(context)) > MAX_CONTEXT:
                raise ValidationError("Page context exceeds the resource limit")
        except (ValueError, TypeError, RecursionError) as exc:
            raise ValidationError("Invalid or oversized page context") from exc
        url = safe_url(context.get("url"), self.domains)
        if not url:
            note("Domain: URL is invalid or outside the declared sites.")
            return None
        # URL fragments are never needed for network credentials. Rules may read
        # explicit query values, but the result's source URL has no query/fragment.
        base = {"url": context["url"], "path": url.path,
                "title": str(context.get("title") or "")[:MAX_TEXT]}
        deadline = time.monotonic()+EVALUATION_SECONDS
        def budget():
            remaining = deadline-time.monotonic()
            if remaining <= 0:
                raise ValidationError("Extraction exceeded its time budget")
            return min(REGEX_SECONDS, remaining)
        try:
            for index, item in enumerate(self.rules.get("when", []), 1):
                actual, expected, op = base[item["source"]], item["value"], item["op"]
                budget()
                match = (actual == expected if op == "equals" else
                         actual.startswith(expected) if op == "starts_with" else
                         expected in actual if op == "contains" else
                         bool(pattern(expected).search(actual[:MAX_TEXT], timeout=budget())))
                if match == item.get("negate", False):
                    note(f"Page condition {index} ({item['source']} · {op}) blocked detection. Check the watch page and filter.")
                    return None
            result = {}
            for field in ("title", "episode", "episode_title", "anilist_id"):
                for index, item in enumerate(self.rules.get(field, []), 1):
                    budget()
                    label = f"{field} rule {index} ({item['source']}): " if diagnostics is not None else ""
                    value = self._source(item, context, base, url)
                    if value is None:
                        if diagnostics is not None and item["source"] == "selector":
                            rows = context.get("selectors")
                            rows = rows.get(item["key"]) if isinstance(rows, dict) else None
                            note(label + ("not collected; check the active plan." if not isinstance(rows, list)
                                          else "no public elements matched." if not rows
                                          else "matched, but the requested attribute or text was empty."))
                        else:
                            note(label + ("missing, removed or duplicated query value." if item["source"] == "query"
                                          else "no value found."))
                        continue
                    value = str(value)[:MAX_TEXT]
                    for transform in item.get("transforms", []):
                        value = self._transform(value, transform, budget)
                        if value is None:
                            note(label + transform["op"] + " did not match the source format.")
                            break
                    if value is None:
                        continue
                    if not value.strip():
                        note(label + "empty after extraction.")
                        continue
                    value = value.strip()
                    if field == "anilist_id":
                        if not value.isascii() or not value.isdigit() or not 0 < int(value) < 2**31:
                            note(label + "expected a positive numeric AniList ID.")
                            continue
                        value = int(value)
                    elif field == "episode":
                        value = episode_label(value)
                        if value is None:
                            note(label + "expected a label of 1–80 characters.")
                            continue
                    else:
                        value = " ".join(value.split())[:300 if field == "title" else 128]
                    result[field] = value
                    note(label + "matched.")
                    break
            if not result.get("title") and not result.get("anilist_id"):
                note("No match: provide a title or AniList ID.")
                return None
            result.update(schema=1, extension_id=self.manifest["id"], extension_version=self.manifest["version"],
                          confidence=self.rules["confidence"],
                          source_url=urlunsplit((url.scheme, url.netloc, url.path, "", "")))
            if "player.read" in self.capabilities:
                result["player"] = self._player(context, url.hostname)
                if not result["player"]:
                    note("Player: no usable video. Check the video selector, embedded domain and finite playback times.")
            return result
        except TimeoutError as exc:
            raise ValidationError("Extraction pattern exceeded its time budget") from exc

    def _source(self, item, context, base, url):
        source = item["source"]
        if source in base:
            return base[source]
        if source == "constant":
            return item["value"]
        if source == "setting":
            return self.settings[item["key"]]
        if source == "query":
            try:
                values = parse_qs(url.query, max_num_fields=64).get(item["key"], [])
            except ValueError:
                return None
            return values[0] if len(values) == 1 else None
        if source == "selector":
            selected = context.get("selectors")
            if not isinstance(selected, dict):
                return None
            rows = selected.get(item["key"])
            if not isinstance(rows, list):
                return None
            for row in rows[:8]:
                if not isinstance(row, dict):
                    continue
                attributes = row.get("attributes")
                value = (attributes.get(item["attribute"]) if isinstance(attributes, dict) else None) if "attribute" in item else row.get("text")
                if isinstance(value, (str, int, float)) and not isinstance(value, bool) and str(value).strip():
                    return value
            return None
        if source == "metadata":
            value = context.get("metadata", {})
            for part in item["key"].split("."):
                if isinstance(value, dict):
                    value = value.get(part)
                elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
                    value = value[int(part)]
                else:
                    return None
            return value if type(value) in (str, int, float) else None
        return None

    @staticmethod
    def _transform(value, transform, budget):
        op = transform["op"]
        budget()
        if op == "trim":
            return value.strip()
        if op == "collapse_space":
            return " ".join(value.split())
        if op == "lower":
            return value.lower()
        if op == "upper":
            return value.upper()
        if op == "slug":
            return " ".join(unquote(value).replace("-", " ").replace("_", " ").split())
        if op == "strip_prefix":
            return value.removeprefix(transform["value"])
        if op == "strip_suffix":
            return value.removesuffix(transform["value"])
        if op == "regex":
            match = pattern(transform["pattern"]).search(value, timeout=budget())
            return match.group(transform.get("group", 0)) if match else None
        if op == "replace":
            # Literal replacement avoids replacement-language backreferences.
            return pattern(transform["pattern"]).sub(lambda _: transform["replacement"], value,
                                                      count=32, timeout=budget())[:MAX_TEXT]
        if op == "number":
            # Decimal labels remain lossless (12.50 stays 12.50).
            return value if re.fullmatch(r"\d{1,6}(?:\.\d{1,4})?", value) else None
        raise ValidationError("Unknown transform")

    def _player(self, context, top_host):
        candidates = context.get("players", [])
        if not isinstance(candidates, list):
            return None
        allowed = {top_host, *self.manifest["permissions"].get("embedded_domains", [])}
        valid = []
        for player in candidates[:16]:
            if not isinstance(player, dict):
                continue
            if not safe_url(player.get("frame_url", context["url"]), allowed):
                continue
            if not finite(player.get("position")) or not finite(player.get("duration")):
                continue
            if player["position"] > player["duration"] or player["duration"] <= 0:
                continue
            rate = player.get("rate", 1)
            if not finite(rate, .1, 16) or type(player.get("paused")) is not bool:
                continue
            clean = {key: player[key] for key in ("position", "duration", "paused")}
            clean.update(rate=rate, id=str(player.get("id", ""))[:100],
                         seeking=player.get("seeking") is True, ended=player.get("ended") is True)
            if finite(player.get("sampled_at"), 0, 1e10):
                clean["sampled_at"] = player["sampled_at"]
            for field, limit in (("seek_generation", 2**31), ("ready_state", 4)):
                if type(player.get(field)) is int and 0 <= player[field] <= limit:
                    clean[field] = player[field]
            valid.append(clean)
        return copy.deepcopy(max(valid, key=lambda item: (not item["paused"], item["duration"]))) if valid else None


def fixture_context(url, html, *, players=None):
    """Parse a disposable HTML fixture offline; never fetch a URL or load assets."""
    from bs4 import BeautifulSoup
    if not isinstance(html, str) or len(html.encode("utf-8")) > MAX_CONTEXT:
        raise ValidationError("Fixture HTML exceeds the resource limit")
    soup = BeautifulSoup(html, "html.parser")
    return {"url": url, "title": soup.title.get_text()[:MAX_TEXT] if soup.title else "",
            "players": players or []}, soup


def collect_fixture(runtime, url, html, *, players=None):
    """Return only allowlisted extracted values, not HTML/cookies/form contents."""
    from .validation import read_json
    context, soup = fixture_context(url, html, players=players)
    plan = runtime.collection_plan()
    metadata = {}
    if plan["metadata_paths"]:
        script = soup.find("script", attrs={"type": "application/ld+json"})
        if script and script.string:
            try:
                metadata = read_json(str(script.string))
            except ValidationError:
                pass
    for node in soup.select("script,style,form,input,textarea,iframe,object,embed,[contenteditable]"):
        node.decompose()
    selectors = {}
    for selected, attributes in plan["selectors"].items():
        selectors[selected] = [
            {"text": node.get_text(" ", strip=True)[:MAX_TEXT] if "text" in attributes else "",
             "attributes": {key: str(node.get(key, ""))[:MAX_TEXT] for key in attributes if key != "text"}}
            for node in soup.select(selected, limit=8)]
    # Materialize only declared public structured fields into the fixture.
    filtered = {}
    for path in plan["metadata_paths"]:
        value = metadata
        for part in path.split("."):
            value = value.get(part) if isinstance(value, dict) else (
                value[int(part)] if isinstance(value, list) and part.isdigit() and int(part) < len(value) else None)
        if type(value) not in (str, int, float):
            continue
        target = filtered
        parts = path.split(".")
        for part in parts[:-1]:
            existing = target.get(part)
            if existing is not None and not isinstance(existing, dict):
                break
            target = target.setdefault(part, {})
        else:
            target[parts[-1]] = str(value)[:MAX_TEXT]
    context.update(selectors=selectors, metadata=filtered)
    return context
