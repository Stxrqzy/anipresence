"""Locate an AniList release in TMDB's ordered TV seasons."""
import re
from datetime import date
from typing import NamedTuple

from ..core.media_identity import normalized_title


_SEASON = re.compile(r"\b(?:(?:season|series|s)\s*(\d{1,2})|(\d{1,2})(?:st|nd|rd|th)\s+season)\b", re.I)
_PART = re.compile(r"\b(?:(?:part|cour)\s*(\d{1,2})|(\d{1,2})(?:st|nd|rd|th)\s+(?:part|cour))\b", re.I)
_QUARTERS = {"WINTER": 1, "SPRING": 4, "SUMMER": 7, "FALL": 10}
_SUFFIX = re.compile(r"\s+(?:(?:the\s+)?final\s+season|II|III|IV|V|VI|VII|VIII|IX|[2-9])$", re.I)


def _number(pattern, titles):
    for title in titles:
        match = pattern.search(title)
        if match:
            return int(match[1] or match[2])


def title_hints(titles):
    """Keep the full title for ranking, but search for the parent TV series too."""
    names = [re.sub(r"\s*\((?:19|20)\d{2}\)\s*$", "", t) for t in titles]
    season, part = _number(_SEASON, names), _number(_PART, names)
    bases = []
    for name in names:
        base = _PART.split(_SEASON.split(name, 1)[0], 1)[0].rstrip(" :-–—")
        if base:
            bases.append(base)
    if bases:
        # Reserve one of the bounded search slots for a parent title
        # when the English title includes an arc name or sequel suffix.
        parent = _SUFFIX.sub("", bases[0]).split(":", 1)[0].strip()
        if parent and parent != bases[0]:
            bases.insert(1, parent)
    return season, part, list(dict.fromkeys(filter(None, bases)))


def _int(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


class ReleaseInfo(NamedTuple):
    year: int
    month: int
    day: int
    quarter: int
    total: int
    format: str

    def supplement(self, entry):
        """Keep premiere evidence even when a subsequent history row lacks it."""
        current = release_info(entry)
        year = current.year if current.month else self.year or current.year
        season = next((key for key, month in _QUARTERS.items() if month == self.quarter), "")
        return dict(entry, start_date=dict(year=year, month=current.month or self.month, day=current.day or self.day),
                    season=entry.get("season") or season, episodes=current.total or self.total,
                    format=current.format or self.format)


def release_info(entry):
    start = entry.get("start_date") or {}
    if not isinstance(start, dict):
        start = {}
    year = _int(start.get("year") or entry.get("season_year"))
    month, day = _int(start.get("month")), _int(start.get("day"))
    quarter = _QUARTERS.get(entry.get("season"), 0)
    return ReleaseInfo(year, month, day, quarter, _int(entry.get("episodes") or entry.get("episodes_total")),
                       entry.get("format") or "")


def _date(value):
    try:
        return date.fromisoformat(value or "")
    except (TypeError, ValueError):
        return None


def _position(rows, year, month, day, quarter):
    """Prefer the exact premiere (allow for time zones and simultaneous releases)."""
    dates = [_date(row.get("air_date")) for row in rows]
    premiere = _date(f"{year:04}-{month:02}-{day:02}")
    if premiere:
        nearby = [(abs((stamp-premiere).days), i) for i, stamp in enumerate(dates)
                  if stamp and abs((stamp-premiere).days) <= 3]
        return min(nearby)[1] if nearby else None
    # For older snapshots with only a year, require an actual broadcast break.
    starts = [i for i, stamp in enumerate(dates) if stamp and stamp.year == year
              and (not month or stamp.month == month)
              and (month or not quarter or quarter <= stamp.month < quarter+3)
              and (i == 0 or dates[i-1] and (stamp-dates[i-1]).days >= 42)]
    return starts[0] if len(starts) == 1 else None


def _anchor(client, show, entry, season, part, item):
    """Return (season number, zero-based offset), or None if unsafe."""
    seasons = show["seasons"]
    year, month, day, quarter, _, _ = release_info(entry)
    by_number = {s["season_number"]: s for s in seasons}
    split = part and part > 1
    title = normalized_title(entry.get("title_english") or entry.get("title"))
    parent = normalized_title(item.get("name"))
    subtitled = parent and title != parent and title.startswith(parent) and (
        title[len(parent):].startswith((":", " -", " –")) or _SUFFIX.search(title))
    if not seasons:
        return None if split or subtitled and not season else (season, 0)
    first = seasons[0]["season_number"]
    if not year:
        if split or (not season and subtitled):
            return None
        return (season or first, 0) if not season or season in by_number else None

    index = _position(seasons, year, month, day, quarter)
    if index is not None:
        number = seasons[index]["season_number"]
        if (month and day) or (not split and (not season or season == number)):
            return number, 0

    # TMDB may combine multiple broadcast seasons into one, or use a
    # different ordinal. Inspect the last plausible season's episode dates.
    latest = (year, month or (quarter+2 if quarter else 12), day or 31)
    dated = [(stamp, s["season_number"]) for s in seasons
             if (stamp := _date(s.get("air_date"))) and (stamp.year, stamp.month, stamp.day) <= latest]
    target = max(dated)[1] if dated else None
    if season in by_number and not by_number[season].get("air_date") and not split:
        return season, 0
    if not target:
        if not any(s.get("air_date") for s in seasons):
            # Some TV records only date the individual episodes.
            if season in by_number or len(seasons) == 1:
                target = season if season in by_number else first
    if not target:
        return None
    # A year alone cannot distinguish two premieres in that year.
    if not month and not quarter:
        in_year = [n for stamp, n in dated if stamp.year == year]
        if len(in_year) > 1:
            return (season, 0) if season in in_year and not split else None
    data = client.get(f"/tv/{show['tmdb_id']}/season/{target}")
    rows = ordered_episodes(data)
    offset = _position(rows, year, month, day, quarter)
    if offset is None or (not offset and (split or season and season != target) and not month):
        return None
    return target, offset


def ordered_episodes(data):
    return sorted(data.get("episodes") or [], key=lambda row: row.get("episode_number") or 0)


def resolve_release(client, show, entry, season, part, item):
    """Bind episode lookups and artwork to the same release."""
    anchor = _anchor(client, show, entry, season, part, item)
    if anchor is None:
        return {}
    number, offset = anchor
    seasons = show["seasons"]
    first = seasons[0]["season_number"] if seasons else 1
    info = next((s for s in seasons if s["season_number"] == number), {})
    count = info.get("episode_count") or 0
    total = release_info(entry).total
    later = bool(offset or number and number != first or season and season > 1 or part and part > 1)
    shared = bool(offset or total and total < count)
    show.update(season=number if later or season else None, episode_offset=offset, release_count=total)
    if later or shared or len(seasons) > 1 and total and total <= count:
        # The TV images endpoint only knows the franchise. A partial
        # season's poster can also belong to a different cour.
        show["backdrop"] = ""
        show["poster"] = "" if shared else client.image(info.get("poster_path"))
        show["release_art"] = True
        if later:
            show["continuation"] = True
            show["title_english"] = entry.get("title_english") or entry.get("title")
    return show


def episode_position(show, number):
    """Translate a local episode, crossing TMDB seasons only within a known run."""
    season = show.get("season")
    total = show.get("release_count") or 0
    if number <= 0 or total and number > total:
        return None
    number += show.get("episode_offset") or 0
    if season and not total:
        return season, number
    seasons = sorted(show.get("seasons") or [], key=lambda s: s["season_number"])
    if not seasons and season:
        return season, number
    for candidate in seasons:
        current = candidate["season_number"]
        if not current or season and current < season:
            continue
        count = candidate.get("episode_count") or 0
        if number <= count:
            return current, number
        number -= count
    return None
