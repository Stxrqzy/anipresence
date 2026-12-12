"""Direct AniList reads for the cloud vault; no shared hosting egress required."""
import requests
from .details import trailer_url

FIELDS = """id type title { english romaji native } coverImage { large } bannerImage episodes genres meanScore format seasonYear
  status studios(isMain:true) { nodes { name } } trailer { id site } nextAiringEpisode { episode airingAt }"""


def query(token, document, variables=None):
    from ..core.privacy import check_outbound
    check_outbound()
    response = requests.post("https://graphql.anilist.co", headers={"Authorization": "Bearer " + token},
                             json={"query": document, "variables": variables or {}}, timeout=25)
    if response.status_code in (401, 403):
        raise ValueError("AniList could not authorize this device. Reconnect AniList in Settings and try again.")
    if response.status_code == 429:
        raise ValueError("AniList rate limit reached. Try again shortly.")
    response.raise_for_status()
    body = response.json()
    if body.get("errors") or not body.get("data"):
        raise ValueError("AniList rejected the request. Reconnect AniList if your authorization has expired.")
    return body["data"]


def viewer(token, account):
    profile = query(token, "query { Viewer { id name } }").get("Viewer") or {}
    if not profile.get("id") or profile.get("name", "").casefold() != account.casefold():
        raise ValueError("The AniList token belongs to another account. Reconnect the selected account.")
    return profile


def library(token, user_id):
    body = query(token, "query ($id:Int) { MediaListCollection(userId:$id,type:ANIME) { lists { entries {"
                 " status progress score(format:POINT_100) media { " + FIELDS + " } } } } }", {"id": user_id})
    entries = {}
    for group in (body.get("MediaListCollection") or {}).get("lists") or []:
        for item in group.get("entries") or []:
            media = item.get("media")
            if not media:
                continue
            if media.get("type", "ANIME") != "ANIME":
                raise ValueError("Expected anime library metadata")
            title = media.get("title") or {}
            airing = media.get("nextAiringEpisode") or {}
            entries[media["id"]] = {
                "anilist_id": media["id"], "media_type": "ANIME",
                "title": title.get("english") or title.get("romaji") or title.get("native") or "Unknown",
                "cover": (media.get("coverImage") or {}).get("large", ""), "banner_url": media.get("bannerImage") or "",
                "episodes": media.get("episodes"), "genres": media.get("genres") or [], "mean_score": media.get("meanScore"),
                "format": media.get("format"), "season_year": media.get("seasonYear"), "media_status": media.get("status"),
                "studios": [s["name"] for s in (media.get("studios") or {}).get("nodes", [])],
                "trailer_url": trailer_url(media.get("trailer")),
                "airing_at": airing.get("airingAt"), "next_episode": airing.get("episode"),
                "status": item.get("status"), "progress": item.get("progress", 0), "score": item.get("score"),
            }
    return list(entries.values())
