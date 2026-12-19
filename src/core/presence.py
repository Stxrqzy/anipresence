"""One payload renderer shared by the live broadcaster and the designer."""
import string
import re
import time
from urllib.parse import urlsplit
from ..anime.titles import format_episode_progress, next_airing_label

PROFILES = {
    "watching": {"details": "{title}", "state": "{episode} · {episode_name} · {airing}"},
    "paused": {"details": "{title}", "state": "Paused · {episode}"},
    "rewatching": {"details": "{title}", "state": "Rewatching · {episode}"},
    "spoiler": {"details": "{title}", "state": "{status} · Spoiler-free"},
}
ARC_TOKENS = ("arc_name", "arc_episode", "arc_total", "arc_progress")
TOKENS = ("title", "episode", "episode_name", "site", "airing", "status", "progress", "total", *ARC_TOKENS)


def validate_template(value):
    if len(value) > 256:
        raise ValueError("Keep each template under 256 characters.")
    for _, field, spec, conversion in string.Formatter().parse(value):
        if field is not None and (field not in TOKENS or spec or conversion):
            raise ValueError("Use only the listed placeholders, for example {title} or {episode}.")


def artwork_url(value):
    try:
        url = urlsplit(value)
    except ValueError:
        return False
    return bool(value and len(value) <= 2048 and url.scheme == "https" and url.hostname
                and not url.username and not url.password)


def render_template(template, values):
    validate_template(template)
    # Optional arc clauses disappear as a unit, including labels such as
    # "Arc episode /" or "%" when no confident mapping/progress is available.
    if any("{"+token+"}" in template for token in ARC_TOKENS):
        clauses = re.split(r"\s*[·|\n]\s*|\s+[—–-]\s+", template)
        template = " · ".join(clause for clause in clauses
            if not any("{"+token+"}" in clause and values.get(token, "") == "" for token in ARC_TOKENS))
    rendered = template.format_map(values)
    return " · ".join(part.strip() for part in rendered.split("·") if part.strip())[:128]


def build_presence(data, config, design=None, now=None, mode=None):
    # Preserve existing limits on what upgraded accounts broadcast publicly.
    from .spoilers import SpoilerPolicy
    policy = SpoilerPolicy(config)
    data = policy.sanitize(data)
    now = int(time.time() if now is None else now)
    design = config.presence_design if design is None else design
    design = design or {}
    paused = bool(data.get("paused"))
    title = data.get("title") or "Anime"
    episode = format_episode_progress(data.get("episode"), data.get("episodes_total"))
    episode_name = data.get("episode_title", "") if config.presence_episode_names else ""
    airing = next_airing_label(data.get("next_airing_at"), data.get("next_airing_episode"), data.get("episode")) if (
        config.presence_airing_dates and data.get("next_airing_at") and not paused) else ""
    cover = data.get("cover_url") if config.presence_cover_art else None
    state = " · ".join(filter(None, (episode, episode_name, airing))) or "Watching"
    if paused and config.presence_paused_label:
        state = " · ".join(filter(None, ("Paused", episode, episode_name)))
    start = None if paused else int(data.get("session_start") or now)
    end = None
    if not paused and (data.get("duration") or 0) > 0:
        position = max(0, data.get("current_time") or 0)
        start = now-int(position)
        end = now+int(max(0, data["duration"]-position))
    buttons = []
    if data.get("url"): buttons.append({"label": "Watch Anime", "url": data["url"]})
    if data.get("anilist_url"): buttons.append({"label": "Open AniList", "url": data["anilist_url"]})
    details = title
    if design.get("enabled"):
        profile = "spoiler" if design.get("spoiler_free") else mode or (
            "paused" if paused else "rewatching" if data.get("rewatching") else "watching")
        spoiler = profile == "spoiler" or design.get("spoiler_free")
        if spoiler:
            episode = episode_name = airing = ""
            cover = None
            start = end = None
            buttons = [b for b in buttons if b["label"] == "Open AniList"]
        values = dict(title=title, episode=episode, episode_name=episode_name, site=data.get("website") or "",
                      airing=airing, status="Paused" if paused else "Rewatching" if data.get("rewatching") else "Watching",
                      progress="" if spoiler else str(data.get("episode") or ""),
                       total="" if spoiler else str(data.get("episodes_total") or ""))
        values.update({token: "" if spoiler or data.get(token) is None else str(data[token])
                       for token in ARC_TOKENS})
        defaults = PROFILES.get(profile, PROFILES["watching"])
        templates = (design.get("profiles") or {}).get(profile) or defaults
        if spoiler and templates == PROFILES["spoiler"]:
            templates = {"details": "{title}", "state": "{status}"}
        try:
            details = render_template(templates.get("details", defaults["details"]), values) or title
            state = render_template(templates.get("state", defaults["state"]), values) or values["status"]
        except (ValueError, KeyError):
            details, state = title, values["status"]
        if design.get("timing") == "hidden":
            start = end = None
        elif design.get("timing") == "elapsed" and not paused and not spoiler:
            start, end = int(data.get("session_start") or now), None
        buttons = [b for b in buttons if design.get("watch_button" if b["label"] == "Watch Anime" else "anilist_button", True)]
        override = (design.get("artwork") or {}).get(str(data.get("anilist_id")), "")
        if not spoiler and config.presence_cover_art and artwork_url(override):
            cover = override
    if policy.level == "strict":
        details, state = title, "Paused" if paused else "Watching"
        cover = start = end = None
        buttons = [b for b in buttons if b["label"] == "Open AniList"]
    return dict(details=details[:128], state=state[:128], large_image=cover or None, large_text=title[:128],
                start=start, end=end, buttons=buttons)
