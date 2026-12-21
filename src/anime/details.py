"""Public anime details. All network work is invoked from a background worker."""
import html
import re
from .anilist import AniListClient
from ..core.media_identity import media_id

QUERY = """
query ($id: Int, $search: String) {
  Media(id: $id, search: $search, type: ANIME) {
    id idMal title { english romaji native } synonyms
    description(asHtml: false) coverImage { extraLarge large } bannerImage
    episodes duration meanScore genres format status seasonYear season
    startDate { year month day } endDate { year month day } tags { name isAdult }
    nextAiringEpisode { episode airingAt }
    airingSchedule(notYetAired: true, perPage: 50) { nodes { episode airingAt } }
    streamingEpisodes { title thumbnail }
    trailer { id site }
    studios(isMain: true) { nodes { name } }
    relations { edges { relationType node {
      id type isAdult title { english romaji native }
      idMal coverImage { extraLarge large } episodes seasonYear startDate { year month day } format bannerImage
    } } }
    recommendations(perPage: 18, sort: RATING_DESC) { nodes { mediaRecommendation {
      id idMal type isAdult title { english romaji native } coverImage { extraLarge large }
      episodes seasonYear startDate { year month day } bannerImage meanScore genres format
    } } }
  }
}
"""


def plain_description(value):
    plain = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", value or "", flags=re.I)))
    return re.sub(r"\n\s*\n+", "\n\n", plain).strip()


def known_episode_count(entry):
    """Use declared totals, or observed progress/airing evidence for ongoing shows."""
    def number(value):
        try:
            return max(0, min(100000, int(value or 0)))
        except (TypeError, ValueError, OverflowError):
            return 0
    total = number(entry.get("episodes")) or number(entry.get("episodes_total"))
    if total:
        return total
    upcoming = number(entry.get("next_episode")) or number(entry.get("next_airing_episode"))
    return max(0, upcoming-1, number(entry.get("episode")), number(entry.get("progress")))


def episode_schedule(entry):
    """Combine library snapshots and catalogue schedules, without guessing a weekly cadence."""
    times = {}
    for row in [*(entry.get("airing_schedule") or []),
                {"episode": entry.get("next_episode") or entry.get("next_airing_episode"),
                 "airingAt": entry.get("airing_at") or entry.get("next_airing_at")}]:
        try:
            number, stamp = int(row["episode"]), int(row["airingAt"])
        except (TypeError, KeyError, ValueError, OverflowError):
            continue
        if 0 < number <= 100000 and 0 < stamp <= 253402214400:
            times[number] = stamp
    return times


def streaming_stills(rows):
    """AniList stream order and coverage vary by provider. Require explicit episode numbers."""
    stills = {}
    for row in rows or []:
        match = re.fullmatch(r"(?:Episode|Ep\.?)\s*#?\s*(\d{1,5})(?:\s*[-–—:：|]\s*(.*))?",
                             (row.get("title") or "").strip(), re.I)
        if match and int(match[1]):
            image = row.get("thumbnail") or ""
            data = stills.setdefault(int(match[1]), {"episode_title": "", "episode_art": ""})
            if match[2] and not data["episode_title"]:
                data["episode_title"] = match[2].strip()
            if image.startswith("https://") and not data["episode_art"]:
                data["episode_art"] = image
    return stills


def release_stills(media):
    """AniList can repeat the original stream list on every sequel."""
    stills = streaming_stills(media.get("streamingEpisodes"))
    if not stills:
        return {}
    prequels = [edge.get("node") or {} for edge in (media.get("relations") or {}).get("edges") or []
                if edge.get("relationType") == "PREQUEL" and (edge.get("node") or {}).get("type") == "ANIME"]
    total = media.get("episodes")
    if not prequels:
        return stills if not total or max(stills) <= total else {}
    # A list starting at 1 is ambiguous even if the two runs have equal
    # lengths. Accept absolute numbering only with a matching TV boundary.
    counts = {node.get("episodes") for node in prequels if node.get("format") in ("TV", "TV_SHORT", "ONA")}
    offset = min(stills) - 1
    if not offset or counts != {offset} or not total or max(stills) > offset + total:
        return {}
    return {number-offset: row for number, row in stills.items()}


def entry_from_media(media):
    if media.get("type", "ANIME") != "ANIME":
        raise ValueError("Expected anime catalogue metadata")
    titles = media.get("title") or {}
    return {"anilist_id": media["id"],
            "mal_id": media.get("idMal"),
            "media_type": "ANIME",
            "popularity": media.get("popularity"), "source": media.get("source"),
            "title": titles.get("english") or titles.get("romaji") or titles.get("native") or "Unknown",
            "title_english": titles.get("english") or "",
            "aliases": [*filter(None, titles.values()), *(media.get("synonyms") or [])],
            "cover": (media.get("coverImage") or {}).get("extraLarge") or (media.get("coverImage") or {}).get("large") or "",
            "banner_url": media.get("bannerImage") or "",
            "start_date": media.get("startDate") or {},
            "episodes": media.get("episodes"), "duration": media.get("duration"), "season_year": media.get("seasonYear"),
            "mean_score": media.get("meanScore"), "genres": media.get("genres") or [], "format": media.get("format"),
            "media_status": media.get("status"), "season": media.get("season"),
            "description": plain_description(media.get("description")),
            "studios": [s["name"] for s in (media.get("studios") or {}).get("nodes") or []],
            "tags": [t["name"] for t in media.get("tags") or [] if not t.get("isAdult") and not t.get("isMediaSpoiler")],
            "trailer_url": trailer_url(media.get("trailer")),
            "airing_at": (media.get("nextAiringEpisode") or {}).get("airingAt"),
            "next_episode": (media.get("nextAiringEpisode") or {}).get("episode")}


def trailer_url(trailer):
    trailer=trailer or {}
    identity=str(trailer.get("id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",identity):return ""
    site=str(trailer.get("site") or "").lower()
    if site=="youtube":return f"https://www.youtube.com/watch?v={identity}"
    if site=="dailymotion":return f"https://www.dailymotion.com/video/{identity}"
    return ""


def load_details(entry, hide_adult=True):
    if entry.get("media_type", "ANIME") != "ANIME":
        raise ValueError("Anime details require an anime entry")
    client = AniListClient()
    try:
        identity = media_id(entry)
        variables = {"id": identity} if identity else {"search": entry.get("title_english") or entry.get("title")}
        media = client._query(QUERY, variables).get("Media")
        if not media:
            raise ValueError("Anime not found")
        result = entry_from_media(media)
        # Keep the anime's release status separate from the user's list status.
        result.update(mal_id=media.get("idMal"),
                      airing_schedule=(media.get("airingSchedule") or {}).get("nodes") or [],
                      streaming_stills=release_stills(media),
                      end_date=media.get("endDate") or {},
                      native_title=(media.get("title") or {}).get("native") or "",
                      romaji_title=(media.get("title") or {}).get("romaji") or "",
                      tags=[t["name"] for t in media.get("tags") or [] if not (hide_adult and t.get("isAdult"))])
        result["related"] = [
            dict(entry_from_media(edge["node"]), relation=edge["relationType"].replace("_", " ").title())
            for edge in (media.get("relations") or {}).get("edges") or []
            if edge["node"].get("type") == "ANIME" and not (hide_adult and edge["node"].get("isAdult"))]
        order={"Prequel":0,"Sequel":1,"Parent":2,"Side Story":3,"Spin Off":4}
        result["related"].sort(key=lambda e:(order.get(e["relation"],5),e.get("season_year") or 9999,e["title"]))
        result["recommendations"] = [
            entry_from_media(node["mediaRecommendation"])
            for node in (media.get("recommendations") or {}).get("nodes") or []
            if node.get("mediaRecommendation") and node["mediaRecommendation"].get("type") == "ANIME"
            and not (hide_adult and node["mediaRecommendation"].get("isAdult"))]
        return result
    finally:
        client._session.close()
