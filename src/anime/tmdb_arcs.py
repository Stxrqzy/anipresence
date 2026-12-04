"""TMDB Story Arc groups and conservative AniList-entry episode mapping.

Episode IDs are the join key. Season order is only used after validating counts,
numbering, title/year and an unambiguous entry boundary. No season names are arcs.
"""
import re
from datetime import date
from collections import Counter
from ..core.media_identity import media_id, normalized_title
from .tmdb import TMDBClient


def positive(value):
    return type(value) is int and value > 0


def date_text(value):
    if isinstance(value, dict) and all(value.get(k) for k in ("year", "month", "day")):
        return f"{value['year']:04d}-{value['month']:02d}-{value['day']:02d}"
    return value if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else ""


def title_key(value):
    return re.sub(r"[^\w]+", " ", normalized_title(value).replace("×", "x")).strip()


def same_broadcast_day(left, right):
    """Allow a one-day timezone discrepancy only at a validated season endpoint."""
    try:
        return abs((date.fromisoformat(left)-date.fromisoformat(right)).days) <= 1
    except (TypeError, ValueError):
        return False


def episode_index(client, show, entry):
    """Return TMDB ID -> entry episode, plus season artwork and mapping evidence."""
    identity = media_id(entry)
    series = show.get("tmdb_id")
    if not identity or not positive(series) or show.get("tmdb_kind") != "tv":
        return {}, {}, "No confident TV mapping"
    details = client.get(f"/tv/{series}")
    if details.get("id") != series or 16 not in [g.get("id") for g in details.get("genres", [])]:
        return {}, {}, "TV identity or animation classification mismatch"
    names = {title_key(t) for t in [entry.get("title"), entry.get("title_english"),
                                    *(entry.get("aliases") or [])] if t}
    names |= {re.sub(r"\s+(?:19|20)\d{2}$", "", n) for n in names}
    def related(titles):
        return any(q == title_key(t) or (len(title_key(t).split()) >= 2 and q.startswith(title_key(t)+" "))
                   for q in names for t in titles if t)
    if not related([details.get("name"), details.get("original_name")]):
        alternate = client.get(f"/tv/{series}/alternative_titles")
        if not related([row.get("title") for row in alternate.get("results", [])]):
            return {}, {}, "Entry and TMDB titles do not match"
    seasons = sorted((s for s in details.get("seasons", []) if s.get("season_number", 0) > 0),
                     key=lambda s: s["season_number"])
    if not seasons or len(seasons) > 150:
        return {}, {}, "Missing season metadata"
    explicit = show.get("episode_map") if show.get("anilist_id") == identity else None
    if explicit:
        seasons = sorted(details.get("seasons", []), key=lambda s: s["season_number"])
    all_episodes, posters = [], {}
    seen = set()
    for season in seasons:
        number, count = season["season_number"], season.get("episode_count")
        if not count:
            continue
        data = client.get(f"/tv/{series}/season/{number}")
        rows = sorted(data.get("episodes", []), key=lambda e: e.get("episode_number", 0))
        if len(rows) != count or any(not positive(e.get("id")) or e["id"] in seen
                                     or e.get("season_number") != number
                                     or e.get("show_id", series) != series for e in rows):
            return {}, {}, "Incomplete or inconsistent season membership"
        ids = [e["id"] for e in rows]
        if len(ids) != len(set(ids)):
            return {}, {}, "Duplicate TMDB episode IDs"
        numbers = [e.get("episode_number") for e in rows]
        # TMDB uses both season-relative and continuing absolute numbers.
        if not explicit and numbers not in (list(range(1, count+1)),
                                             list(range(len(all_episodes)+1, len(all_episodes)+count+1))):
            return {}, {}, "Ambiguous season numbering"
        seen.update(ids)
        posters[number] = TMDBClient.image(data.get("poster_path") or season.get("poster_path"))
        all_episodes.extend(rows)
    if explicit:
        by_id = {e["id"]: e for e in all_episodes}
        try:
            pairs = [(int(number), tmdb_id) for number, tmdb_id in explicit.items()]
            if (not pairs or any(not positive(n) or not positive(i) or i not in by_id for n, i in pairs)
                    or len({n for n, _ in pairs}) != len(pairs) or len({i for _, i in pairs}) != len(pairs)):
                return {}, {}, "Invalid explicit episode map"
            return {i: dict(by_id[i], anilist_episode=n) for n, i in pairs}, posters, "Explicit TMDB episode IDs"
        except (AttributeError, TypeError, ValueError):
            return {}, {}, "Invalid explicit episode map"
    total = entry.get("episodes") or entry.get("episodes_total")
    total = total if positive(total) else None
    start = date_text(entry.get("start_date"))
    end = date_text(entry.get("end_date"))
    year = str(entry.get("season_year") or start[:4] or "")
    if not year:
        return {}, {}, "AniList start year unavailable"
    candidates = []
    if start and total:
        for index, ep in enumerate(all_episodes):
            if ep.get("air_date") == start and index+total <= len(all_episodes):
                rows = all_episodes[index:index+total]
                endpoint = index+total == len(all_episodes) or (
                    all_episodes[index+total]["season_number"] != rows[-1]["season_number"])
                if (not end or rows[-1].get("air_date") == end or
                        endpoint and same_broadcast_day(rows[-1].get("air_date"), end)):
                    candidates.append(rows)
        evidence = "Exact entry start date and episode count; end date checked (season endpoint ±1 day)"
    else:
        # A partial cour cannot be inferred from its title/year alone.
        for offset, season in enumerate(seasons):
            if not str(season.get("air_date") or "").startswith(year):
                continue
            if show.get("season") and season["season_number"] != show["season"]:
                continue
            rows = []
            for following in seasons[offset:]:
                rows.extend(e for e in all_episodes if e["season_number"] == following["season_number"])
                if total and len(rows) == total:
                    candidates.append(list(rows))
                    break
                if total and len(rows) > total:
                    break
        evidence = "Unique season boundary, start year and exact episode count"
        if not total:
            names = {title_key(t) for t in [entry.get("title"), entry.get("title_english"),
                                           *(entry.get("aliases") or [])] if t}
            original = {title_key(details.get("name")), title_key(details.get("original_name"))}
            # Ignore a trailing release year, but never remove sequel/cour labels.
            names |= {re.sub(r"\s+(?:19|20)\d{2}$", "", n) for n in names}
            if (names & original and str(details.get("first_air_date") or "").startswith(year)
                    and (entry.get("media_status") or entry.get("status")) == "RELEASING"):
                candidates = [all_episodes]
                evidence = "Ongoing main entry: exact title and original start year"
    if len(candidates) != 1 or not candidates[0]:
        return {}, {}, "Entry boundary is ambiguous"
    return {ep["id"]: dict(ep, anilist_episode=i+1) for i, ep in enumerate(candidates[0])}, posters, evidence


def ranges(numbers):
    result = []
    for number in sorted(set(numbers)):
        if result and result[-1][1]+1 == number:
            result[-1][1] = number
        else:
            result.append([number, number])
    return result


def normalize_collection(raw, series, index, posters, fallback=""):
    """Keep provider order and membership; remove all ambiguous local assignments."""
    if raw.get("type") != 5 or not raw.get("id") or not isinstance(raw.get("groups"), list):
        return None
    groups = raw["groups"]
    if not groups or len(groups) > 1000:
        return None
    if (any(not g.get("id") or not isinstance(g.get("name"), str) or not g["name"].strip()
            or type(g.get("order")) is not int for g in groups)
            or len({g["id"] for g in groups}) != len(groups)
            or len({g["order"] for g in groups}) != len(groups)):
        return None
    occurrences = Counter()
    arcs, bad = [], 0
    for group in sorted(groups, key=lambda g: g["order"]):
        source = group.get("episodes") or []
        if len(source) > 10000:
            return None
        valid = [e for e in source if positive(e.get("id")) and e.get("show_id", series) == series
                 and type(e.get("order")) is int]
        if len(source) != len(valid):
            return None
        if len({e["order"] for e in valid}) != len(valid):
            return None
        ordered = sorted(valid, key=lambda e: e["order"])
        ids = [e["id"] for e in ordered]
        occurrences.update(ids)
        episodes = []
        for position, ep in enumerate(ordered, 1):
            mapped = index.get(ep["id"])
            if not mapped:
                continue
            if (ep.get("season_number"), ep.get("episode_number")) != (
                    mapped["season_number"], mapped["episode_number"]):
                bad += 1
                continue
            episodes.append({"anilist_episode": mapped["anilist_episode"], "tmdb_episode_id": ep["id"],
                "season_number": ep["season_number"], "episode_number": ep["episode_number"],
                "order": ep["order"], "position": position, "title": ep.get("name") or "",
                "thumbnail": TMDBClient.image(ep.get("still_path")), "air_date": ep.get("air_date") or "",
                "description": ep.get("overview") or ""})
        arcs.append({"id": f"tmdb:{raw['id']}:{group['id']}", "subgroup_id": group["id"],
            "name": group["name"], "order": group["order"], "description": group.get("description") or "",
            "source_episode_ids": ids, "source_count": len(set(ids)), "episodes": episodes,
            "source_episodes": [{k: e.get(k) for k in ("id", "season_number", "episode_number", "order",
                                                     "name", "overview", "still_path", "air_date")} for e in ordered]})
    ambiguous = {ep for ep, count in occurrences.items() if count > 1}
    usable = []
    for arc in arcs:
        arc["episodes"] = [e for e in arc["episodes"] if e["tmdb_episode_id"] not in ambiguous]
        if not arc["episodes"]:
            continue
        numbers = [e["anilist_episode"] for e in arc["episodes"]]
        arc.update(episode_numbers=numbers, ranges=ranges(numbers), start=min(numbers), end=max(numbers),
                   count=len(numbers), seasons=sorted({e["season_number"] for e in arc["episodes"]}),
                   complete_mapping=len(numbers) == arc["source_count"])
        # Episode Groups have no documented dedicated-arc image field.
        still = next((e["thumbnail"] for e in arc["episodes"] if e["thumbnail"]), "")
        season_art = next((posters.get(s) for s in arc["seasons"] if posters.get(s)), "")
        arc["artwork"] = {"url": still or season_art or fallback,
                          "kind": "Episode still" if still else "Season poster" if season_art else "Anime artwork",
                          "episode": next((e["anilist_episode"] for e in arc["episodes"] if e["thumbnail"]), None)}
        usable.append(arc)
    if not usable:
        return None
    covered = {n for a in usable for n in a["episode_numbers"]}
    named = sum(bool(e["title"]) + bool(e["air_date"]) + bool(e["thumbnail"])
                for a in usable for e in a["episodes"])
    name = raw.get("name", "").casefold().strip()
    relevance = (3 if name in ("story arc", "story arcs") else
                 2 if re.search(r"\bstory arcs?\b", name) else
                 1 if name in ("arcs", "arc", "saga", "sagas") else 0)
    return {"collection_id": raw["id"], "collection_name": raw.get("name") or "",
            "collection_description": raw.get("description") or "", "arcs": usable,
            "ambiguous_episodes": sorted(index[e]["anilist_episode"] for e in ambiguous if e in index),
            "quality": [len(covered), -len(ambiguous)-bad, relevance,
                        -len(set(occurrences)-set(index)), named],
            "mapped_total": len(index), "covered_episodes": len(covered)}


class TMDBArcProvider:
    name = "tmdb"

    def fetch(self, client, show, entry):
        if show.get("tmdb_kind") != "tv" or not positive(show.get("tmdb_id")):
            return None
        series = show["tmdb_id"]
        listing = client.episode_groups(series)
        if listing.get("id") != series:
            return None
        collections = [g for g in listing.get("results", []) if g.get("type") == 5]
        if not collections or len(collections) > 50:
            return None
        index, posters, evidence = episode_index(client, show, entry)
        if not index:
            return None
        choices = []
        for group in collections:
            raw = client.episode_group(group.get("id"))
            if raw.get("id") != group.get("id"):
                continue
            candidate = normalize_collection(raw, series, index, posters,
                                             show.get("backdrop") or entry.get("banner_url") or
                                             show.get("poster") or entry.get("anilist_cover") or entry.get("cover") or "")
            if candidate:
                choices.append(candidate)
        if not choices:
            return None
        choices.sort(key=lambda c: (c["quality"], c["collection_id"]), reverse=True)
        best = choices[0]
        # Equal evidence with incompatible membership is not a confident choice.
        membership = lambda c: [(a["name"], a["episode_numbers"]) for a in c["arcs"]]
        if any(c["quality"] == best["quality"] and membership(c) != membership(best) for c in choices[1:]):
            return None
        return dict(best, schema=2, provider=self.name, anilist_id=media_id(entry), tmdb_id=series,
                    mapping_evidence=evidence, source=f"https://www.themoviedb.org/tv/{series}/episode_group/{best['collection_id']}",
                    stale=client.stale)
