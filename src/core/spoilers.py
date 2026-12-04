"""One account-aware spoiler decision for views, previews and public presence."""
from decimal import Decimal, InvalidOperation
from .private_store import account_key

LEVELS = ("off", "standard", "strict")


def level_for(config, account=None):
    account = config.anilist_username if account is None else account
    level = getattr(config, "spoiler_profiles", {}).get(account_key(account))
    return level if level in LEVELS else ("standard" if config.spoiler_protection else "off")


def set_level(cfg, account, level):
    if level not in LEVELS:
        raise ValueError("Unknown spoiler policy")
    cfg.set(spoiler_profiles=dict(cfg.data.spoiler_profiles, **{account_key(account): level}))


def completed(entry, unit=None):
    if (entry.get("list_status") or entry.get("status")) == "COMPLETED":
        return True
    unit = unit if unit is not None else entry.get("episode") or entry.get("chapter")
    if entry.get("chapter_completed") and str(unit) == entry.get("chapter"):
        return True
    try:
        number, progress = Decimal(str(unit)), Decimal(str(entry.get("progress") or 0))
        return number.is_finite() and progress.is_finite() and 0 < number <= progress
    except InvalidOperation:
        return False


class SpoilerPolicy:
    def __init__(self, config, account=None):
        self.config = config
        self.level = level_for(config, account)

    def hides(self, field, entry=None, *, unit=None, revealed=False, annotated=False):
        if revealed or self.level == "off":
            return False
        if field in {"note", "journal", "bookmark"}:
            return annotated or self.level == "strict"
        if field in {"review", "character_description"}:
            return True
        if field == "description":
            return self.level == "strict" or self.config.spoiler_synopsis
        flag = {"episode_title": "spoiler_episode_titles", "episode_art": "spoiler_episode_images",
                 "episode_description": "spoiler_episode_descriptions", "arc_name": "spoiler_arc_names",
                 "arc_art": "spoiler_arc_artwork", "arc_description": "spoiler_arc_descriptions"}.get(field)
        return bool(flag and (self.level == "strict" or
                             getattr(self.config, flag) and not completed(entry or {}, unit)))

    def sanitize(self, entry, *, revealed=False):
        result = dict(entry)
        for field in ("episode_title", "episode_art", "episode_description", "description", "review", "character_description",
                      "arc_name", "arc_art", "arc_description"):
            reference = dict(entry, episode=entry.get("arc_start") or entry.get("episode")) if field.startswith("arc_") else entry
            if self.hides(field, reference, revealed=revealed):
                result.pop(field, None)
        if self.hides("arc_name", dict(entry, episode=entry.get("arc_start") or entry.get("episode")), revealed=revealed):
            for field in ("arc_name", "arc_episode", "arc_total", "arc_progress"):
                result.pop(field, None)
        return result
